import { mkdtempSync, readFileSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, it } from 'vitest'
import { compareReviewRerunRound, compareReviewRerunSearch, runReviewRerunRound, type ReviewableEpisode } from './index.js'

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

it('runs only each arm’s survivors in later rounds and preserves their reserved capacity', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-review-search-'))
  const files = ['extra_rerun', 'random_review', 'targeted_review'].map((name) => path.join(dir, `${name}.jsonl`))
  const first = [
    cell('z1', 'z', true), cell('z2', 'z', true),
    cell('b1', 'b', true), cell('b2', 'b', false),
    cell('a1', 'a', false, 'ambiguous answer'), cell('a2', 'a', false),
  ]
  const activeByArm: Record<string, readonly string[]> = {}
  try {
    const result = await compareReviewRerunSearch({
      journalDirectory: dir,
      limits: { cnyMicros: 110, humanSeconds: 0 },
      sharedCosts: [{ id: 'shared-agent', kind: 'agent', actual: 60 }],
      shared: { initial: first, reviewSources: first.map(({ id }) => id), rerunSources: ['z1', 'z1'] },
      rounds: [
        { keep: 2, seed: 5, targetedFallback: 'rerun', ceiling: { cnyMicros: 80, humanSeconds: 0 }, observationsPerConfig: 2 },
        { keep: 1, seed: 6, targetedFallback: 'stop', ceiling: { cnyMicros: 110, humanSeconds: 0 }, observationsPerConfig: 1 },
      ],
      async prepareRound(method, round, active, ledger) {
        expect(round).toBe(2)
        activeByArm[method] = [...active]
        for (const id of active) {
          const admission = ledger.reserve({ id: `mandatory-${id}`, kind: 'agent', upperBound: 10 })
          if (!admission) return { status: 'budget_exhausted' }
          admission.settle(10)
        }
        return {
          status: 'ready',
          input: {
            initial: active.map((id) => cell(`round-2-${id}`, id, id !== 'b')),
            reviewSources: [], rerunSources: [],
          },
        }
      },
      async dispatch(_method, round, action, ledger) {
        const admission = ledger.reserve({
          id: `round-${round}-${action.ordinal}`,
          kind: action.kind === 'review' ? 'machine_review' : 'agent', upperBound: 20,
        })
        if (!admission) return { status: 'budget_exhausted' }
        admission.settle(20)
        return action.kind === 'review'
          ? { status: 'reviewed', success: ['a1', 'b1', 'z1', 'z2'].includes(action.sourceId) }
          : { status: 'reran', episode: cell(`rerun-${action.ordinal}`, action.configId, true) }
      },
    })
    expect(activeByArm.extra_rerun).toEqual(['z', 'b'])
    expect(activeByArm.targeted_review).toEqual(['z', 'a'])
    expect(result.find(({ method }) => method === 'targeted_review')?.selectedConfigId).toBe('a')
    expect(result.every(({ rounds, stopped }) => rounds.length === 2 && stopped === null)).toBe(true)
    expect(result.map(({ costs }) => costs.cnyMicros.spent)).toEqual([100, 100, 100])
    expect(readFileSync(files[0], 'utf8')).toContain('"reason":"round_limit"')
  } finally {
    for (const file of files) rmSync(file, { force: true })
    rmdirSync(dir)
  }
})


it.each([
  { review: 1, rerun: 8, observed: 10, expectedKind: 'rerun', reason: 'development_prefers_rerun' },
  { review: 8, rerun: 1, observed: 10, expectedKind: 'review', reason: 'development_prefers_review' },
  { review: 1, rerun: 2, observed: 2, expectedKind: 'review', reason: 'insufficient_development_observations' },
  { review: 3, rerun: 4, observed: 10, expectedKind: 'review', reason: 'development_rate_gap_below_threshold' },
])('records the targeted action selected from frozen development evidence ($reason)', async ({
  review, rerun, observed, expectedKind, reason,
}) => {
  const result = await runReviewRerunRound({
    method: 'targeted_review', initial, keep: 1, seed: 5,
    reviewSources: ['a1'], rerunSources: ['z1'], targetedFallback: 'stop',
    developmentRule: {
      review: { changedRetention: review, observed },
      rerun: { changedRetention: rerun, observed },
      minimumObservations: 4, minimumRateGap: 0.2, inconclusive: 'review',
    },
    async dispatch() { return { status: 'budget_exhausted' } },
  })
  expect(result.targetedDecision).toEqual({ prefer: expectedKind, reason })
  expect(result.actions.map(({ action }) => action.kind)).toEqual([expectedKind])
  expect(result.stop).toBe('budget_exhausted')
})

it('rejects invalid development evidence before any dispatch', async () => {
  let called = false
  await expect(runReviewRerunRound({
    method: 'targeted_review', initial, keep: 1, seed: 5,
    reviewSources: ['a1'], rerunSources: ['z1'], targetedFallback: 'stop',
    developmentRule: {
      review: { changedRetention: 9, observed: 8 },
      rerun: { changedRetention: 3, observed: 8 },
      minimumObservations: 4, minimumRateGap: 0.2, inconclusive: 'review',
    },
    async dispatch() {
      called = true
      return { status: 'budget_exhausted' }
    },
  })).rejects.toThrow('Invalid development retention counts')
  expect(called).toBe(false)
})


it('enforces one shared Luna cap across all three methods even at zero API cost', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-luna-round-'))
  const methods = ['extra_rerun', 'random_review', 'targeted_review']
  try {
    const arms = await compareReviewRerunRound({
      journalDirectory: dir,
      limits: { cnyMicros: 0, humanSeconds: 0, lunaCalls: 2 },
      sharedCosts: [{ id: 'shared-user', kind: 'luna_user_simulator', actual: 1 }],
      initial, keep: 1, seed: 5, reviewSources: ['a1', 'z1'],
      rerunSources: ['z1', 'z1'], targetedFallback: 'rerun',
      async dispatch(_method, action, ledger) {
        const reservation = ledger.reserve({
          id: `extra-${action.ordinal}`, upperBound: 1,
          kind: action.kind === 'review' ? 'luna_review' : 'luna_user_simulator',
        })
        if (!reservation) return { status: 'budget_exhausted' }
        reservation.settle(1)
        return action.kind === 'review'
          ? { status: 'reviewed', success: true }
          : { status: 'reran', episode: cell('rerun', action.configId, true) }
      },
    })
    expect(arms.map(arm => arm.method)).toEqual(methods)
    for (const arm of arms) {
      expect(arm.costs.lunaCalls).toEqual({ limit: 2, spent: 2, pending: 0 })
      expect(arm.actions.filter(({ result }) => result.status !== 'budget_exhausted')).toHaveLength(1)
    }
  } finally {
    for (const method of methods) rmSync(path.join(dir, `${method}.jsonl`), { force: true })
    rmdirSync(dir)
  }
})
