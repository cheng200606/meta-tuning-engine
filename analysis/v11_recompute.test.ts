import { spawnSync } from 'node:child_process'
import { copyFileSync, mkdtempSync, readFileSync, rmSync, rmdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, test } from 'vitest'
import { manifestHash } from '../scripts/manifest-hash.ts'
import { verifyV11Archive } from './v11_recompute.js'

const archive = fileURLToPath(new URL('../experiments/2026-11-19-m1-g0-full/', import.meta.url))
const repo = fileURLToPath(new URL('../', import.meta.url))
const cli = path.join(repo, 'analysis/v11_recompute.ts')
const artifactFiles = ['config.snapshot.json', 'episodes.jsonl', 'report.json']
const scratchDirs: string[] = []

function copyArchive(): string {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-g0-v11-'))
  scratchDirs.push(dir)
  for (const file of artifactFiles) {
    copyFileSync(path.join(archive, file), path.join(dir, file))
  }
  return dir
}

function editEpisodes(dir: string, mutate: (rows: string[]) => void): void {
  const file = path.join(dir, 'episodes.jsonl')
  const rows = readFileSync(file, 'utf8').trimEnd().split(/\r?\n/)
  mutate(rows)
  writeFileSync(file, rows.join('\n') + '\n')
}

afterEach(() => {
  for (const dir of scratchDirs.splice(0)) {
    for (const file of artifactFiles) rmSync(path.join(dir, file), { force: true })
    rmdirSync(dir)
  }
})

describe('G0 v1.1 archive verifier', () => {
  test('accepts CRLF checkout bytes while detecting a manifest content edit', () => {
    const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-manifest-'))
    const copy = path.join(dir, 'tasks.manifest.json')
    const source = readFileSync(path.join(repo, 'tasks/g0/tasks.manifest.json'), 'utf8').replace(/\r\n/g, '\n')
    const frozen = '43059cb4d2e5be37dd83553bd9ecbddd0bc4dd3a0ec43944c21cc89b6fea1004'
    try {
      writeFileSync(copy, source.replace(/\n/g, '\r\n'))
      expect(manifestHash(copy)).toBe(frozen)
      writeFileSync(copy, source.replace('g0-tool-01', 'g0-tool-99'))
      expect(manifestHash(copy)).not.toBe(frozen)
    } finally {
      rmSync(copy, { force: true })
      rmdirSync(dir)
    }
  })

  test('recomputes the archived decision and reconciles the two infra_error coordinates', () => {
    const result = verifyV11Archive(path.resolve(archive))
    expect(result.warning).toContain('v1.0')
    expect(result).toMatchObject({
      rows: 648, valid: 646, c1Bases: 2, C1: true, C2: false,
      tokens: 3_757_473, cGlobal: 'step_by_step-p2-roff', decision: 'DOWNGRADE (C1 only)',
    })
    expect(result.delta).toBeCloseTo(0.01388888888888884)
    expect(result.infraFailures).toHaveLength(2)
    expect(Object.values(result.denominators).flatMap((cells) => Object.values(cells)).filter((n) => n === 23)).toHaveLength(2)
    expect(result.denominators['qwen3-8b']).toMatchObject({
      'constrained-p1-roff': 23, 'constrained-p3-roff': 23,
    })
  })

  test('differentiates a missing frozen coordinate from a recorded infra_error', () => {
    const dir = copyArchive()
    editEpisodes(dir, (rows) => { rows.pop() })
    expect(() => verifyV11Archive(dir)).toThrow(/episodes\.jsonl: missing coordinate .* \(647\/648 rows\)/)
  })

  test('rejects duplicated coordinates even if the row count stays correct', () => {
    const dir = copyArchive()
    editEpisodes(dir, (rows) => { rows[rows.length - 1] = rows[0] })
    expect(() => verifyV11Archive(dir)).toThrow(/episodes\.jsonl:648: duplicate coordinate .*first seen at line 1/)
  })

  test('rejects an unknown frozen coordinate even if the row count stays correct', () => {
    const dir = copyArchive()
    editEpisodes(dir, (rows) => {
      rows[0] = JSON.stringify({ ...JSON.parse(rows[0]), seed: 9 })
    })
    expect(() => verifyV11Archive(dir)).toThrow(/episodes\.jsonl:1.seed: unexpected frozen coordinate 9/)
  })

  test('rejects a corrupted or missing report instead of silently finishing', () => {
    const dir = copyArchive()
    const report = path.join(dir, 'report.json')
    writeFileSync(report, '{')
    expect(() => verifyV11Archive(dir)).toThrow(/report\.json: invalid JSON/)
    rmSync(report)
    expect(() => verifyV11Archive(dir)).toThrow(/report\.json/)
  })

  test.each([
    ['episodes', 647],
    ['tokens', 3757474],
    ['gaps', {}],
    ['perModelBest', {}],
    ['cGlobal', 'step_by_step-p1-roff'],
    ['delta', 0.03],
    ['C1', false],
    ['C2', true],
    ['decision', 'PASS -> M2'],
    ['infraFailures', []],
  ])('reports the modified report field %s', (field, changed) => {
    const dir = copyArchive()
    const file = path.join(dir, 'report.json')
    const report = JSON.parse(readFileSync(file, 'utf8'))
    report[field] = changed
    writeFileSync(file, JSON.stringify(report))
    expect(() => verifyV11Archive(dir)).toThrow(`report.json.${field}`)
  })

  test('exits nonzero and locates a modified matrix cell through the CLI', () => {
    const dir = copyArchive()
    const file = path.join(dir, 'report.json')
    const report = JSON.parse(readFileSync(file, 'utf8'))
    report.matrix['deepseek-v3']['concise-p1-roff'] = 0
    writeFileSync(file, JSON.stringify(report))
    const result = spawnSync(process.execPath, ['--import', 'tsx/esm', cli, dir], { cwd: repo, encoding: 'utf8' })
    expect(result.error).toBeUndefined()
    expect(result.status).toBe(1)
    expect(result.stderr).toContain('report.json.matrix.deepseek-v3.concise-p1-roff')
  })

  test('does not accept a v1.0 label from an unknown commit', () => {
    const dir = copyArchive()
    const file = path.join(dir, 'config.snapshot.json')
    const snapshot = JSON.parse(readFileSync(file, 'utf8'))
    snapshot.commit = 'a'.repeat(40)
    writeFileSync(file, JSON.stringify(snapshot))
    expect(() => verifyV11Archive(dir)).toThrow(/config\.snapshot\.json\.protocol/)
  })
})
