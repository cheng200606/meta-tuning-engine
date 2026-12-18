// Descriptive sensitivity on the retired v1.0 archive only.
import { certifyRetention } from '../packages/search/src/review-certificate.ts'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import type { RewardWeights } from '../packages/search/src/index.ts'
import { findPivotalReviews, rankFixedCohort, type ReviewableEpisode } from '../packages/search/src/halving.ts'
import type { SearchEpisodeRecord } from '../packages/search/src/artifacts.ts'

const archived = 'experiments/2026-11-10-m1-g0-full/'
const audit = JSON.parse(execFileSync(process.execPath, ['--import', 'tsx/esm', 'analysis/replay-g0-selection.ts'],
  { encoding: 'utf8', maxBuffer: 10_000_000 }))
const rows = new Map<string, SearchEpisodeRecord>()
for (const file of ['episodes.jsonl', 'repair-episodes.jsonl']) {
  for (const line of readFileSync(archived + file, 'utf8').trim().split(/\r?\n/)) {
    const row = JSON.parse(line)
    rows.set([row.base, row.config_id, row.task_id, row.seed].join('/'), row)
  }
}
const fixes = new Set<string>(audit.failureEvidence.filter((e: any) => e.label === 'format_error').map((e: any) => e.episode))
const tasks: string[] = audit.rounds[2].tasks
function halves(group: string[]) {
  return group.flatMap((a, i) => group.slice(i + 1).map(b => [a, b]))
}
const pairs = ['tool', 'reas', 'code'].map(category => halves(tasks.filter(t => t.includes('-' + category + '-'))))
const schedules = pairs[0].flatMap(a => pairs[1].flatMap(b => pairs[2].map(c => tasks.filter(t => [...a, ...b, ...c].includes(t)))))
if (schedules.length !== 216 || fixes.size !== 18) throw Error('Unexpected archive')

function cell(base: string, cid: string, task: string, seed: number): ReviewableEpisode {
  const id = [base, cid, task, seed].join('/')
  const row = rows.get(id)!
  if (typeof row.success !== 'boolean') throw Error(id)
  const answer = task === 'g0-reas-02' && !row.success && row.failure_reason?.match(/^expected yes, got (.+)$/)?.[1]
  return {
    id, configId: cid, dispute: answer && String(JSON.parse(answer)).trim() ? 'nonempty' : undefined,
    metrics: {
      success: row.success, tool_accuracy: row.tool_calls ? 1 - row.tool_errors / row.tool_calls : 1,
      cost: row.prompt_tokens + row.completion_tokens, steps: row.steps,
    },
  }
}

// Evaluate every possible review order using subsets, without sampling or leaking answers into the rule.
function certificateBenchmarks(rows: ReviewableEpisode[], keep: number, weights?: RewardWeights) {
  const memo = new Map<string, { random: number, minimum: number }>()
  function visit(pending: ReviewableEpisode[]): { random: number, minimum: number } {
    const open = pending.filter(e => e.dispute)
    const key = open.map(e => e.id).join('|')
    const known = memo.get(key)
    if (known) return known
    let result = { random: 0, minimum: 0 }
    if (!certifyRetention(pending, keep, weights).stable) {
      const children = open.map(item => visit(pending.map(e => e !== item ? e : {
        ...e, dispute: undefined, metrics: { ...e.metrics, success: fixes.has(e.id) },
      })))
      result = { random: 1 + children.reduce((sum, c) => sum + c.random, 0) / children.length,
        minimum: 1 + Math.min(...children.map(c => c.minimum)) }
    }
    memo.set(key, result)
    return result
  }
  return visit(rows)
}

type Path = { groups: string[], reviews: number, mass: number }
type Rule = 'none' | 'all' | 'pivotal' | 'random' | 'first' | 'certified' | 'batch'
function simulate(base: string, configs: string[], half: string[], seed: number, rule: Rule, binary: boolean, bounds?: { random: number, minimum: number }) {
  const weights = binary ? { success: 1, toolAccuracy: 0, steps: 0, cost: 0 } : undefined
  let states: Path[] = [{ groups: [], reviews: 0, mass: 1 }]
  for (const [i, part] of [half, tasks.filter(t => !half.includes(t)), tasks].entries()) {
    const keep = [3, 2, 1][i]
    states = states.flatMap(state => {
      const pool = state.groups.at(-1)?.split(',') ?? configs
      const episodes = pool.flatMap(cid => part.map(task => cell(base, cid, task, i === 2 ? 1 - seed : seed)))
      if (bounds) {
        const result = certificateBenchmarks(episodes, keep, weights)
        bounds.random += result.random
        bounds.minimum += result.minimum
      }
      const disputes = episodes.filter(e => e.dispute).map(e => e.id).sort()

      const pivot = findPivotalReviews(episodes, keep, weights)[0]?.episodeId
      let actions: string[][] = [[]]
      if (rule === 'all') actions = [disputes]
      if (rule === 'pivotal' && pivot) actions = [[pivot]]
      if (rule === 'random' && pivot) actions = disputes.map(id => [id])
      if (rule === 'first') actions = [disputes.slice(0, 1)]
      if (rule === 'batch' && pivot) actions = [disputes]
      if (rule === 'certified') {
        let pending = episodes
        const reviewed: string[] = []
        for (;;) {
          const decision = certifyRetention(pending, keep, weights)
          if (decision.stable) break
          reviewed.push(decision.next)
          pending = pending.map(e => e.id !== decision.next ? e : {
            ...e, dispute: undefined, metrics: { ...e.metrics, success: fixes.has(e.id) },
          })
        }
        actions = [reviewed]
      }
      return actions.map(ids => {
        const updated = episodes.map(e => ids.includes(e.id) && fixes.has(e.id)
          ? { ...e, metrics: { ...e.metrics, success: true } } : e)
        const group = rankFixedCohort(updated, keep, weights).kept.sort().join(',')
        return { groups: [...state.groups, group], reviews: state.reviews + ids.length, mass: state.mass / actions.length }
      })
    })
  }
  return states
}

const results = []
for (const { base, original, rescored } of audit.selection) {
  const configs = original.roundLog[0].evaluated
  for (const binary of [false, true]) {
    for (const seed of [0, 1]) {
      const bounds = { random: 0, minimum: 0 }
      const stats = Object.fromEntries((['none', 'pivotal', 'random', 'first', 'all', 'certified', 'batch'] as Rule[]).map(rule =>
        [rule, { pathMismatch: 0, winnerMismatch: 0, reviews: 0, changed: 0, introduced: 0, repaired: 0 }]))
      for (const half of schedules) {
        const run = (rule: Rule) => simulate(base, configs, half, seed, rule, binary)
        const target = simulate(base, configs, half, seed, 'all', binary, bounds)[0].groups
        const initial = run('none')[0].groups
        if (!binary && !seed && half.join() === audit.rounds[0].tasks.join()) {
          for (const [groups, check] of [[target, rescored], [initial, original]]) {
            if (groups.join('|') !== check.roundLog.map((r: {kept: string[]}) => r.kept.sort().join(',')).join('|')) {
              throw Error('Replay differs from reference')
            }
          }
        }
        for (const [rule, s] of Object.entries(stats)) {
          for (const { groups, reviews, mass } of run(rule as Rule)) {
            const mismatch = groups[2] !== target[2]
            if (groups.join('|') !== target.join('|')) s.pathMismatch += mass
            if (mismatch) s.winnerMismatch += mass
            if (groups[2] !== initial[2]) s.changed += mass
            if (initial[2] === target[2] && mismatch) s.introduced += mass
            if (initial[2] !== target[2] && !mismatch) s.repaired += mass
            s.reviews += reviews * mass
          }
        }
      }
      if (stats.certified.reviews < bounds.minimum || stats.certified.pathMismatch || stats.certified.reviews > stats.all.reviews) throw Error('Invalid certificate')
      results.push({ base, binary, seed, schedules: schedules.length, bounds, stats })
    }
  }
}
console.log(JSON.stringify({ counts: audit.counts, repairs: audit.infrastructureRepairs, results }, null, 2))
