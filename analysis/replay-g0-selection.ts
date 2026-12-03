import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { configId, enumerateConfigs } from '@meta-tuning/action-space'
import { canonicalYesNo, normalizeAnswer } from '../packages/runner/src/answer-normalize.ts'
import type { SearchEpisodeRecord } from '../packages/search/src/artifacts.ts'
import { computeG0Report } from '../packages/search/src/g0-report.ts'
import { findPivotalReviews, successiveHalving } from '../packages/search/src/halving.ts'
import { manifestHash } from '../scripts/manifest-hash.ts'
import { stratifyTasks } from '../scripts/stratify-tasks.ts'

const run = new URL('../experiments/2026-11-10-m1-g0-full/', import.meta.url)
const manifest = new URL('../tasks/g0/tasks.manifest.json', import.meta.url)
const snapshot = JSON.parse(readFileSync(new URL('config.snapshot.json', run), 'utf8')) as {
  bases: { id: string }[]; configs: string[]; tasks: string[]; seeds: number[]; manifestHash: string
}
const tasks = (JSON.parse(readFileSync(manifest, 'utf8')) as { tasks: { id: string; category: string }[] }).tasks
if (manifestHash(fileURLToPath(manifest)) !== snapshot.manifestHash) throw new Error('G0 manifest differs from archived snapshot')

function readEpisodes(file: string): SearchEpisodeRecord[] {
  return readFileSync(new URL(file, run), 'utf8').trimEnd().split(/\r?\n/).map((line) => JSON.parse(line))
}

function key(base: string, cid: string, task: string, seed: number): string {
  return `${base}/${cid}/${task}/${seed}`
}

function rowKey(row: SearchEpisodeRecord): string {
  return key(row.base, row.config_id, row.task_id, row.seed)
}

type Classification = 'pass' | 'format_error' | 'task_failure' | 'sandbox_error' | 'insufficient_evidence'

function classify(row: SearchEpisodeRecord): Classification {
  if (row.success === true) return 'pass'
  const reason = row.failure_reason ?? ''
  if (reason.startsWith('vm error: ReferenceError: module is not defined')) return 'sandbox_error'
  if (row.task_id === 'g0-reas-02' && reason.startsWith('expected yes, got ')) {
    let answer: unknown
    try {
      answer = JSON.parse(reason.slice('expected yes, got '.length))
    } catch {
      return 'insufficient_evidence'
    }
    if (typeof answer !== 'string') return 'insufficient_evidence'
    if (answer.trim() === '') return 'task_failure'
    const tokens = normalizeAnswer(answer)
    const positive = /\b(?:yes|true)\b/i.test(tokens)
    const negative = /\b(?:no|false)\b/i.test(tokens)
    if (positive && !negative && canonicalYesNo(answer) === 'yes') return 'format_error'
    if (!positive && negative && canonicalYesNo(answer) === 'no') return 'task_failure'
    return 'insufficient_evidence'
  }
  if (reason === 'expected 37.0 or 37, got ""' || /^(?:max_steps\b|(?:file|answer) missing\b|solution\.js missing\b)/.test(reason)) {
    return 'task_failure'
  }
  return 'insufficient_evidence'
}

const original = readEpisodes('episodes.jsonl')
const repairs = readEpisodes('repair-episodes.jsonl')
const cells = new Map(original.map((row) => [rowKey(row), row]))
const baseIds = snapshot.bases.map((base) => base.id)
const expected = baseIds.flatMap((base) => snapshot.configs.flatMap((cid) =>
  snapshot.tasks.flatMap((task) => snapshot.seeds.map((seed) => key(base, cid, task, seed)))))
if (original.length !== expected.length || expected.some((id) => !cells.has(id))) {
  throw new Error('Original archive does not match the frozen base × config × task × seed grid')
}
for (const repair of repairs) {
  const id = rowKey(repair)
  if (cells.get(id)?.success !== 'infra_error' || typeof repair.success !== 'boolean') {
    throw new Error(`Unexpected infrastructure repair: ${id}`)
  }
  cells.set(id, repair)
}
const rows = [...cells.values()]
if (rows.some((row) => typeof row.success !== 'boolean')) throw new Error('Unresolved infrastructure errors in archive')
const classified = rows.map((row) => ({ row, label: classify(row) }))
const corrections = new Set(classified.filter(({ label }) => label === 'format_error').map(({ row }) => rowKey(row)))

function summarizeSeedPairs() {
  if (snapshot.seeds.length !== 2 || new Set(snapshot.seeds).size !== 2) {
    throw new Error('Seed-pair audit requires exactly two distinct archive seeds')
  }
  const repaired = new Set(repairs.map(rowKey))
  const byId = new Map(classified.map(({ row, label }) => [rowKey(row), { row, label }]))
  const pairs = baseIds.flatMap((base) => snapshot.configs.flatMap((cid) => snapshot.tasks.map((task) => {
    const outcomes = snapshot.seeds.map((seed) => {
      const id = key(base, cid, task, seed)
      const cell = byId.get(id)
      if (!cell) throw new Error(`Missing seed-pair coordinate: ${id}`)
      return {
        label: cell.label, original: cell.row.success === true,
        rescored: cell.row.success === true || corrections.has(id), repaired: repaired.has(id),
      }
    })
    const [left, right] = outcomes
    return {
      base,
      originalDisagreement: left.original !== right.original,
      rescoredDisagreement: left.rescored !== right.rescored,
      formatCorrections: outcomes.filter(({ label }) => label === 'format_error').length,
      sandbox: outcomes.some(({ label }) => label === 'sandbox_error'),
      insufficient: outcomes.some(({ label }) => label === 'insufficient_evidence'),
      repaired: outcomes.some((outcome) => outcome.repaired),
    }
  })))

  function summarize(group: typeof pairs) {
    const usable = group.filter((pair) => !pair.sandbox && !pair.insufficient)
    const unrepaired = usable.filter((pair) => !pair.repaired)
    return {
      total: group.length,
      originalDisagreements: group.filter((pair) => pair.originalDisagreement).length,
      afterFormatReviewDisagreements: group.filter((pair) => pair.rescoredDisagreement).length,
      withFormatCorrection: group.filter((pair) => pair.formatCorrections > 0).length,
      bothFormatCorrected: group.filter((pair) => pair.formatCorrections === 2).length,
      disagreementsResolvedByReview: group.filter((pair) => pair.originalDisagreement && !pair.rescoredDisagreement).length,
      disagreementsRevealedByReview: group.filter((pair) => !pair.originalDisagreement && pair.rescoredDisagreement).length,
      withSandboxFailure: group.filter((pair) => pair.sandbox).length,
      withInsufficientEvidence: group.filter((pair) => pair.insufficient).length,
      withInfrastructureRepair: group.filter((pair) => pair.repaired).length,
      withoutSandboxOrUnknown: {
        total: usable.length, disagreements: usable.filter((pair) => pair.rescoredDisagreement).length,
      },
      withoutSandboxUnknownOrRepair: {
        total: unrepaired.length, disagreements: unrepaired.filter((pair) => pair.rescoredDisagreement).length,
      },
    }
  }

  return {
    seeds: snapshot.seeds,
    overall: summarize(pairs),
    byBase: Object.fromEntries(baseIds.map((base) => [base, summarize(pairs.filter((pair) => pair.base === base))])),
  }
}

function gate(rescore: boolean) {
  const report = computeG0Report({
    records: rows.map((row) => rescore && corrections.has(rowKey(row)) ? { ...row, success: true } : row),
    baseIds, cids: snapshot.configs, mode: 'full-replay', infraFailures: [],
  })
  const { delta, C1, C2, perModelBest, cGlobal, matrix } = report
  return { delta, C1, C2, perModelBest, cGlobal, matrix }
}

// Two tool caps × three prompt styles. Each round uses fresh archive cells.
const configs = enumerateConfigs({ parallel_tool_calls: true, reasoning_effort: false })
  .filter((config) => config.max_parallel_tool_calls !== 2)
const ordered = stratifyTasks(tasks)
const rounds = [
  { keep: 3, tasks: ordered.slice(0, 6), seeds: [0] },
  { keep: 2, tasks: ordered.slice(6), seeds: [0] },
  { keep: 1, tasks: ordered, seeds: [1] },
]

function replayCell(base: string, cid: string, task: string, seed: number) {
  const id = key(base, cid, task, seed)
  const row = cells.get(id)
  if (!row) throw new Error(`Missing replay cell: ${id}`)
  return {
    id, configId: cid, row,
    metrics: {
      success: row.success === true,
      tool_accuracy: row.tool_calls === 0 ? 1 : 1 - row.tool_errors / row.tool_calls,
      steps: row.steps,
      cost: row.prompt_tokens + row.completion_tokens,
    },
  }
}

function replay(baseId: string, corrected: ReadonlySet<string>) {
  return successiveHalving({ baseId, configs, rounds, capAtKeep: true, async runEpisode(config, taskId, seed) {
    const { id, metrics } = replayCell(baseId, configId(config), taskId, seed)
    return corrected.has(id) ? { ...metrics, success: true } : metrics
  } })
}

function flagLegacyDispute(row: SearchEpisodeRecord): string | undefined {
  if (row.task_id !== 'g0-reas-02' || row.success !== false) return
  const reason = row.failure_reason?.match(/^expected yes, got (.+)$/)?.[1]
  if (!reason) return
  try {
    const answer: unknown = JSON.parse(reason)
    if (typeof answer === 'string' && answer.trim() !== '') return 'nonempty answer rejected by exact match'
  } catch {
    return
  }
}

function changedRounds(before: Awaited<ReturnType<typeof replay>>, after: Awaited<ReturnType<typeof replay>>) {
  return before.roundLog.flatMap(({ kept }, index) => {
    const revised = after.roundLog[index].kept
    const dropped = kept.filter((cid) => !revised.includes(cid))
    const added = revised.filter((cid) => !kept.includes(cid))
    return dropped.length || added.length ? [{ round: index + 1, dropped, added }] : []
  })
}

const selection = []
for (const base of baseIds) {
  const originalSelection = await replay(base, new Set())
  const rescoredSelection = await replay(base, corrections)
  const individuallyDecisive = []
  for (const id of corrections) {
    if (!id.startsWith(`${base}/`)) continue
    const counterfactual = await replay(base, new Set([id]))
    const changes = changedRounds(originalSelection, counterfactual)
    if (changes.length) individuallyDecisive.push({ episode: id, winner: counterfactual.best_config_id, changes })
  }
  const pivotalReviewQueue = originalSelection.roundLog.map(({ round, evaluated }) => {
    const { tasks, seeds, keep } = rounds[round]
    const episodes = evaluated.flatMap((cid) => tasks.flatMap((task) => seeds.map((seed) => {
      const { row, ...episode } = replayCell(base, cid, task.id, seed)
      return { ...episode, dispute: flagLegacyDispute(row) }
    })))
    return { round: round + 1, episodes: findPivotalReviews(episodes, keep) }
  })
  selection.push({ base, original: originalSelection, rescored: rescoredSelection,
    changes: changedRounds(originalSelection, rescoredSelection), individuallyDecisive, pivotalReviewQueue })
}

const counts = Object.fromEntries((['pass', 'format_error', 'task_failure', 'sandbox_error', 'insufficient_evidence'] as const)
  .map((label) => [label, classified.filter((item) => item.label === label).length]))
console.log(JSON.stringify({
  archive: 'experiments/2026-11-10-m1-g0-full',
  manifestHash: snapshot.manifestHash,
  counts, infrastructureRepairs: repairs.length, fullTraces: rows.filter((row) => row.trace_path).length,
  gate: { original: gate(false), rescored: gate(true) },
  seedPairDisagreement: summarizeSeedPairs(),
  rounds: rounds.map(({ keep, tasks, seeds }) => ({ keep, tasks: tasks.map((task) => task.id), seeds })),
  selection,
  failureEvidence: classified.filter(({ label }) => label !== 'pass').map(({ row, label }) =>
    ({
      episode: rowKey(row), label, reason: row.failure_reason, originalSuccess: false,
      reviewedSuccess: label === 'format_error' ? true : label === 'task_failure' ? false : null,
    })),
}, null, 2))
