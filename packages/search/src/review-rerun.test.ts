import { mkdtempSync, readFileSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, it } from 'vitest'
import { compareReviewRerunRound, runReviewRerunRound, type ReviewableEpisode } from './index.js'

const cell = (id: string, configId: string, success: boolean, dispute?: string): ReviewableEpisode => ({
  id, configId, dispute, metrics: { success, tool_accuracy: 1, steps: 1, cost: 1 },
})
const initial = [
  cell('z1', 'z', true), cell('z2', 'z', false),
  cell('a1', 'a', false, 'ambiguous answer'), cell('a2', 'a', false),
]

it('shares settled initial costs, then compares all three strategies at one spending cap', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-review-round-'))
  const dispatched: string[] = []
  const files = ['extra_rerun', 'random_review', 'targeted_review'].map((name) => path.join(dir, `${name}.jsonl`))
  try {
    const result = await compareReviewRerunRound({
      journalDirectory: dir,
      limits: { cnyMicros: 100, humanSeconds: 60 },
      sharedCosts: [{ id: 'shared-agent', kind: 'agent', actual: 60 }],
      initial, keep: 1, seed: 5, reviewSources: initial.map(({ id }) => id),
      rerunSources: ['z1', 'z1'], targetedFallback: 'rerun',
      async dispatch(method, action, ledger) {
        const quote = action.kind === 'review' ? 20 : 30
        const reservation = ledger.reserve({
          id: `action-${action.ordinal}`,
          kind: action.kind === 'review' ? 'machine_review' : 'agent',
          upperBound: quote,
        })
        if (!reservation) return { status: 'budget_exhausted' }
        dispatched.push(`${method}:${action.sourceId}`)
        reservation.settle(quote)
        if (action.kind === 'review') {
          return { status: 'reviewed', success: ['a1', 'z1'].includes(action.sourceId) }
        }
        return { status: 'reran', episode: cell(`new-${action.ordinal}`, action.configId, true) }
      },
    })
    const [rerun, random, targeted] = result
    expect(result.map(({ initial: scores }) => scores.kept)).toEqual([['z'], ['z'], ['z']])
    expect(result.map(({ costs }) => costs.cnyMicros)).toEqual([
      { limit: 100, spent: 90, pending: 0 },
      { limit: 100, spent: 100, pending: 0 },
      { limit: 100, spent: 80, pending: 0 },
    ])
    expect(result.every(({ stop }) => stop === 'budget_exhausted')).toBe(true)
    expect(rerun.actions.map(({ action }) => action.kind)).toEqual(['rerun', 'rerun'])
    expect(new Set(random.actions.map(({ action }) => action.sourceId)).size).toBe(3)
    expect(targeted.actions[0].action).toMatchObject({ sourceId: 'a1', kind: 'review' })
    expect(targeted.final.kept).toEqual(['a'])
    expect(dispatched).toHaveLength(4)
    expect(dispatched).not.toContain('targeted_review:z1')
    expect(initial.find(({ id }) => id === 'a1')?.metrics.success).toBe(false)
    for (const file of files) {
      const rows = readFileSync(file, 'utf8').trimEnd().split('\n').map((line) => JSON.parse(line))
      expect(rows.slice(1, 3)).toMatchObject([
        { type: 'reserved', id: 'shared-agent', upperBound: 60 },
        { type: 'settled', id: 'shared-agent', actual: 60 },
      ])
      expect(rows.at(-1)).toMatchObject({ type: 'denied', reason: 'limit' })
    }
  } finally {
    for (const file of files) rmSync(file, { force: true })
    rmdirSync(dir)
  }
})

it('records an unavailable review and stops without silently changing the label', async () => {
  const result = await runReviewRerunRound({
    method: 'targeted_review', initial, keep: 1, seed: 5,
    reviewSources: ['a1'], rerunSources: ['z1'], targetedFallback: 'stop',
    async dispatch() { return { status: 'unavailable', reason: 'insufficient_evidence' } },
  })
  expect(result.actions).toMatchObject([{
    action: { sourceId: 'a1' }, result: { status: 'unavailable', reason: 'insufficient_evidence' },
  }])
  expect(result.final).toEqual(result.initial)
  expect(result.stop).toBe('options_exhausted')
})
