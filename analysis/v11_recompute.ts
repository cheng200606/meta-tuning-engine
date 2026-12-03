// 独立核验 G0 v1.1 全量归档，按冻结协议 §5 重算判据。
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { isDeepStrictEqual } from 'node:util'

const BASES = ['deepseek-v3', 'qwen3-8b', 'glm-4.5-air']
const CONFIGS = [
  'concise-p1-roff', 'concise-p2-roff', 'concise-p3-roff',
  'step_by_step-p1-roff', 'step_by_step-p2-roff', 'step_by_step-p3-roff',
  'constrained-p1-roff', 'constrained-p2-roff', 'constrained-p3-roff',
]
const SEEDS = [0, 1]
const MANIFEST_HASH = '43059cb4d2e5be37dd83553bd9ecbddd0bc4dd3a0ec43944c21cc89b6fea1004'
const ORIGINAL_RUN_COMMIT = '175150c8a8133c0dc8e42606eef007dffc8935ec'
const DEFAULT_ARCHIVE = fileURLToPath(new URL('../experiments/2026-11-19-m1-g0-full/', import.meta.url))

type JsonObject = Record<string, unknown>

interface InfraFailure {
  base: string
  config: string
  task: string
  seed: number
  reason: string
}

function parseObject(source: string, location: string): JsonObject {
  let value: unknown
  try {
    value = JSON.parse(source)
  } catch {
    throw new Error(`${location}: invalid JSON`)
  }
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new Error(`${location}: expected a JSON object`)
  }
  return value as JsonObject
}

function checkEqual(actual: unknown, expected: unknown, field: string): void {
  if (!isDeepStrictEqual(actual, expected)) {
    throw new Error(`${field}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`)
  }
}

function nonnegativeInteger(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) {
    throw new Error(`${field}: expected a nonnegative integer`)
  }
  return value
}

function frozenChoice<T extends string | number>(value: unknown, choices: readonly T[], field: string): T {
  const known = choices.find((choice) => choice === value)
  if (known === undefined) {
    throw new Error(`${field}: unexpected frozen coordinate ${JSON.stringify(value)}`)
  }
  return known
}

function readTaskIds(): string[] {
  const filename = fileURLToPath(new URL('../tasks/g0/tasks.manifest.json', import.meta.url))
  const source = readFileSync(filename)
  checkEqual(createHash('sha256').update(source).digest('hex'), MANIFEST_HASH, 'tasks.manifest.json SHA-256')
  const manifest = JSON.parse(source.toString('utf8')) as { tasks: { id: string }[] }
  return manifest.tasks.map((task) => task.id)
}

function verifySnapshot(dir: string, tasks: string[]): string | undefined {
  const filename = path.join(dir, 'config.snapshot.json')
  const snapshot = parseObject(readFileSync(filename, 'utf8'), filename)
  const label = 'config.snapshot.json'
  const historicalMislabel = snapshot.protocol === 'g0-protocol.md v1.0' && snapshot.commit === ORIGINAL_RUN_COMMIT
  if (!historicalMislabel) checkEqual(snapshot.protocol, 'g0-protocol.md v1.1', `${label}.protocol`)
  if (typeof snapshot.commit !== 'string' || !/^[a-f0-9]{40}$/.test(snapshot.commit)) {
    throw new Error(`${label}.commit: expected a Git commit SHA`)
  }
  checkEqual(snapshot.mode, 'full', `${label}.mode`)
  checkEqual(snapshot.manifestHash, MANIFEST_HASH, `${label}.manifestHash`)
  const bases: unknown[] = Array.isArray(snapshot.bases) ? snapshot.bases : []
  checkEqual(bases.map((base) => (base as JsonObject | null)?.id), BASES, `${label}.bases[].id`)
  checkEqual(snapshot.configs, CONFIGS, `${label}.configs`)
  checkEqual(snapshot.tasks, tasks, `${label}.tasks`)
  checkEqual(snapshot.seeds, SEEDS, `${label}.seeds`)
  checkEqual(snapshot.temperature, 0, `${label}.temperature`)
  checkEqual(snapshot.maxSteps, 10, `${label}.maxSteps`)
  checkEqual(snapshot.concurrency, 2, `${label}.concurrency`)
  if (historicalMislabel) {
    return `config.snapshot.json 的原始 protocol 标签为 v1.0。提交 ${ORIGINAL_RUN_COMMIT.slice(0, 7)} 对应 v1.1 重跑归档，按 v1.1 核验。`
  }
}

function coordinate(base: string, config: string, task: string, seed: number): string {
  return `${base}/${config}/${task}/${seed}`
}

export function verifyV11Archive(dir: string) {
  const tasks = readTaskIds()
  const warning = verifySnapshot(dir, tasks)
  const episodeFile = path.join(dir, 'episodes.jsonl')
  const lines = readFileSync(episodeFile, 'utf8').split(/\r?\n/)
  if (lines.at(-1) === '') lines.pop()

  const seen = new Map<string, number>()
  const cells = new Map<string, { n: number; successes: number; steps: number }>()
  const infraFailures: InfraFailure[] = []
  let tokens = 0
  for (const [index, line] of lines.entries()) {
    const lineNumber = index + 1
    const location = `episodes.jsonl:${lineNumber}`
    const row = parseObject(line, location)
    const base = frozenChoice(row.base, BASES, `${location}.base`)
    const config = frozenChoice(row.config_id, CONFIGS, `${location}.config_id`)
    const task = frozenChoice(row.task_id, tasks, `${location}.task_id`)
    const seed = frozenChoice(row.seed, SEEDS, `${location}.seed`)
    const key = coordinate(base, config, task, seed)
    const firstLine = seen.get(key)
    if (firstLine !== undefined) throw new Error(`${location}: duplicate coordinate ${key} (first seen at line ${firstLine})`)
    seen.set(key, lineNumber)

    const steps = nonnegativeInteger(row.steps, `${location}.steps`)
    tokens += nonnegativeInteger(row.prompt_tokens, `${location}.prompt_tokens`)
    tokens += nonnegativeInteger(row.completion_tokens, `${location}.completion_tokens`)
    if (row.success === 'infra_error') {
      if (typeof row.failure_reason !== 'string' || row.failure_reason.trim() === '') {
        throw new Error(`${location}.failure_reason: missing infra_error reason`)
      }
      infraFailures.push({ base, config, task, seed, reason: row.failure_reason })
      continue
    }
    if (typeof row.success !== 'boolean') throw new Error(`${location}.success: expected boolean or infra_error`)
    const cellKey = `${base}/${config}`
    const cell = cells.get(cellKey) ?? { n: 0, successes: 0, steps: 0 }
    cell.n++
    if (row.success) cell.successes++
    cell.steps += steps
    cells.set(cellKey, cell)
  }

  const expectedCount = BASES.length * CONFIGS.length * tasks.length * SEEDS.length
  if (seen.size !== expectedCount) {
    for (const base of BASES)
      for (const config of CONFIGS)
        for (const task of tasks)
          for (const seed of SEEDS) {
            const key = coordinate(base, config, task, seed)
            if (!seen.has(key)) throw new Error(`episodes.jsonl: missing coordinate ${key} (${seen.size}/${expectedCount} rows)`)
          }
  }

  function rate(base: string, config: string) {
    const cell = cells.get(`${base}/${config}`)
    if (!cell) throw new Error(`episodes.jsonl: no valid observations for ${base}/${config}`)
    return { r: cell.successes / cell.n, steps: cell.steps / cell.n, n: cell.n }
  }

  const matrix = Object.fromEntries(BASES.map((base) => [
    base, Object.fromEntries(CONFIGS.map((config) => [config, rate(base, config).r])),
  ]))
  const denominators = Object.fromEntries(BASES.map((base) => [
    base, Object.fromEntries(CONFIGS.map((config) => [config, rate(base, config).n])),
  ]))
  const gaps = Object.fromEntries(BASES.map((base) => {
    const rates = Object.values(matrix[base])
    return [base, Math.max(...rates) - Math.min(...rates)]
  }))
  const perModelBest = Object.fromEntries(BASES.map((base) => [
    base, [...CONFIGS].sort((x, y) =>
      matrix[base][y] - matrix[base][x] || rate(base, x).steps - rate(base, y).steps || x.localeCompare(y),
    )[0],
  ]))
  const globalMean = (config: string) => BASES.reduce((sum, base) => sum + matrix[base][config], 0) / BASES.length
  const globalSteps = (config: string) => BASES.reduce((sum, base) => sum + rate(base, config).steps, 0) / BASES.length
  const cGlobal = [...CONFIGS].sort((x, y) =>
    globalMean(y) - globalMean(x) || globalSteps(x) - globalSteps(y) || x.localeCompare(y),
  )[0]
  const delta = BASES.reduce((sum, base) => sum + matrix[base][perModelBest[base]], 0) / BASES.length - globalMean(cGlobal)
  const c1Bases = Object.values(gaps).filter((gap) => gap >= 0.10).length
  const C1 = c1Bases >= 2
  const C2 = delta >= 0.03
  const decision = C1 && C2 ? 'PASS -> M2' : C1 ? 'DOWNGRADE (C1 only)' : 'STOP'

  const reportFile = path.join(dir, 'report.json')
  const report = parseObject(readFileSync(reportFile, 'utf8'), reportFile)
  const expected = { mode: 'full', episodes: seen.size, gaps, perModelBest, cGlobal, delta, C1, C2, decision, tokens }
  for (const [field, value] of Object.entries(expected)) {
    checkEqual(report[field], value, `report.json.${field}`)
  }
  if (typeof report.date !== 'string' || !Number.isFinite(Date.parse(report.date))) {
    throw new Error('report.json.date: expected a valid timestamp')
  }
  checkEqual(Object.keys((report.matrix as JsonObject | null) ?? {}).sort(), [...BASES].sort(), 'report.json.matrix bases')
  const reportMatrix = report.matrix as Record<string, JsonObject | null>
  for (const base of BASES) {
    checkEqual(Object.keys(reportMatrix[base] ?? {}).sort(), [...CONFIGS].sort(), `report.json.matrix.${base} configs`)
    for (const config of CONFIGS) {
      checkEqual(reportMatrix[base]?.[config], matrix[base][config], `report.json.matrix.${base}.${config}`)
    }
  }
  // 工作者完成顺序不属于判据，按坐标对齐归档中的 infra_error。
  if (!Array.isArray(report.infraFailures)) throw new Error('report.json.infraFailures: expected an array')
  const reportedInfra: InfraFailure[] = report.infraFailures
  checkEqual(reportedInfra.length, infraFailures.length, 'report.json.infraFailures count')
  for (const row of infraFailures) {
    const key = coordinate(row.base, row.config, row.task, row.seed)
    const reported = reportedInfra.find((item) =>
      item?.base === row.base && item?.config === row.config && item?.task === row.task && item?.seed === row.seed,
    )
    checkEqual(reported, row, `report.json.infraFailures.${key}`)
  }

  return {
    warning, rows: seen.size, valid: seen.size - infraFailures.length, infraFailures,
    matrix, denominators, gaps, perModelBest, cGlobal, delta, c1Bases, C1, C2, decision, tokens,
  }
}

function main(): void {
  const dir = process.argv[2] ?? DEFAULT_ARCHIVE
  try {
    const result = verifyV11Archive(dir)
    if (result.warning) console.warn(result.warning)
    console.log(`归档核验通过（${path.resolve(dir)}）`)
    console.log(`episode 记录 ${result.rows}，有效 ${result.valid}，infra_error ${result.infraFailures.length}，tokens ${result.tokens}`)
    for (const base of BASES) {
      const shortCells = Object.entries(result.denominators[base]).filter(([, n]) => n !== 24)
      const note = shortCells.map(([config, n]) => `${config} n=${n}`).join(', ')
      console.log(`${base} gap=${result.gaps[base].toFixed(4)}，最优 ${result.perModelBest[base]}${note ? `（${note}）` : ''}`)
    }
    console.log(`C1=${result.C1}（${result.c1Bases}/${BASES.length} 基座达标），C2=${result.C2}，c_global=${result.cGlobal}，delta=${result.delta.toFixed(4)}，decision=${result.decision}`)
  } catch (error) {
    console.error(`G0 v1.1 归档核验失败：${error instanceof Error ? error.message : String(error)}`)
    process.exitCode = 1
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main()
