import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { expect, it } from 'vitest'
import { validateArtifacts } from './artifacts.js'

it('reports a fixed episode plan for both methods and balances the early task categories', () => {
  for (const method of ['halving', 'random']) {
    const result = spawnSync(process.execPath, [
      '--import', 'tsx/esm', 'scripts/run-search.ts', '--dry-run', '--method', method,
    ], { encoding: 'utf8' })

    expect(result.status, result.stderr).toBe(0)
    expect(result.stdout).toContain('计划 episode：648（')
    expect(result.stdout).toContain(
      'round 0: keep=9 tasks=6 seeds=[0] [g0-tool-01, g0-reas-01, g0-code-01, g0-tool-02, g0-reas-02, g0-code-02]',
    )
  }
})

it('writes a self-test to a new directory and preserves it when the path is reused', () => {
  const parentDir = path.resolve('analysis/out')
  mkdirSync(parentDir, { recursive: true })
  const testDir = mkdtempSync(path.join(parentDir, 'run-search-test-'))
  const outDir = path.join(testDir, 'nested', 'self-test')
  const runSelfTest = () => spawnSync(process.execPath, [
    '--import', 'tsx/esm', 'scripts/run-search.ts', '--self-test', '--out', outDir,
  ], { encoding: 'utf8' })

  try {
    const first = runSelfTest()
    expect(first.status, first.stderr).toBe(0)
    expect(first.stdout).toContain(`[self-test] out=${outDir}`)
    for (const method of ['halving', 'random']) {
      const result = validateArtifacts(path.join(outDir, method))
      expect(result.problems).toEqual([])
      expect(result.episodes).toBe(4)
    }

    const markerPath = path.join(outDir, 'keep.txt')
    const reportPath = path.join(outDir, 'halving', 'report.json')
    const reportBefore = readFileSync(reportPath, 'utf8')
    writeFileSync(markerPath, 'existing data')

    const second = runSelfTest()
    expect(second.status).toBe(1)
    expect(second.stderr).toContain('产物路径已存在')
    expect(readFileSync(markerPath, 'utf8')).toBe('existing data')
    expect(readFileSync(reportPath, 'utf8')).toBe(reportBefore)
  } finally {
    rmSync(testDir, { recursive: true, force: true })
  }
})
