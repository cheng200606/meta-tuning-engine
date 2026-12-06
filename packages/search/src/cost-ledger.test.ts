import { mkdtempSync, readFileSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { afterEach, expect, it } from 'vitest'
import { createExperimentCostLedger } from './index.js'

const cleanup: Array<() => void> = []
afterEach(() => {
  for (const remove of cleanup.splice(0)) remove()
})

function fixture(lunaCalls?: number) {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-cost-'))
  const file = path.join(dir, 'costs.jsonl')
  const limits = { cnyMicros: 100, humanSeconds: 60, ...(lunaCalls === undefined ? {} : { lunaCalls }) }
  const ledger = createExperimentCostLedger(file, limits)
  cleanup.push(() => {
    ledger.close()
    rmSync(file)
    rmdirSync(dir)
  })
  return { file, limits, ledger }
}

it('counts simulator, review and retries against one money cap while keeping human time separate', () => {
  const { file, ledger } = fixture()
  const timedOut = ledger.reserve({ id: 'user-1', kind: 'user_simulator', upperBound: 55 })
  expect(timedOut).not.toBeNull()
  expect(ledger.reserve({ id: 'user-2', kind: 'user_simulator', upperBound: 50, retryOf: 'user-1' })).toBeNull()
  const retry = ledger.reserve({ id: 'user-2', kind: 'user_simulator', upperBound: 45, retryOf: 'user-1' })
  expect(retry).not.toBeNull()
  retry!.settle(25, 'provider-request-2')
  const review = ledger.reserve({ id: 'review-1', kind: 'machine_review', upperBound: 20 })
  expect(review).not.toBeNull()
  expect(ledger.reserve({ id: 'agent-1', kind: 'agent', upperBound: 1 })).toBeNull()
  const human = ledger.reserve({ id: 'human-1', kind: 'human_review', upperBound: 60 })
  expect(human).not.toBeNull()
  expect(ledger.reserve({ id: 'human-2', kind: 'human_review', upperBound: 1 })).toBeNull()
  human!.settle(38)

  expect(ledger.summary()).toEqual({
    cnyMicros: { limit: 100, spent: 25, pending: 75 },
    humanSeconds: { limit: 60, spent: 38, pending: 0 },
    unsettledAttemptIds: ['user-1', 'review-1'],
    exceededReservation: false,
  })
  expect(readFileSync(file, 'utf8').trimEnd().split('\n').map((line) => JSON.parse(line))).toEqual([
    { type: 'limits', cnyMicros: 100, humanSeconds: 60 },
    { type: 'reserved', id: 'user-1', kind: 'user_simulator', upperBound: 55 },
    { type: 'denied', id: 'user-2', kind: 'user_simulator', upperBound: 50, retryOf: 'user-1', reason: 'limit' },
    { type: 'reserved', id: 'user-2', kind: 'user_simulator', upperBound: 45, retryOf: 'user-1' },
    { type: 'settled', id: 'user-2', actual: 25, providerRequestId: 'provider-request-2', exceededReservation: false },
    { type: 'reserved', id: 'review-1', kind: 'machine_review', upperBound: 20 },
    { type: 'denied', id: 'agent-1', kind: 'agent', upperBound: 1, reason: 'limit' },
    { type: 'reserved', id: 'human-1', kind: 'human_review', upperBound: 60 },
    { type: 'denied', id: 'human-2', kind: 'human_review', upperBound: 1, reason: 'limit' },
    { type: 'settled', id: 'human-1', actual: 38, exceededReservation: false },
  ])
})

it('records a provider overrun and stops new reservations while outstanding calls can settle', () => {
  const { ledger, file, limits } = fixture()
  const agent = ledger.reserve({ id: 'agent-1', kind: 'agent', upperBound: 60 })
  const judge = ledger.reserve({ id: 'judge-1', kind: 'initial_judge', upperBound: 40 })
  expect(() => createExperimentCostLedger(file, limits)).toThrow(/EEXIST/)
  expect(() => ledger.reserve({ id: 'agent-1', kind: 'agent', upperBound: 1 })).toThrow(/duplicate/)
  agent!.settle(71)
  expect(ledger.reserve({ id: 'agent-2', kind: 'agent', upperBound: 0 })).toBeNull()
  judge!.settle(33)
  expect(() => judge!.settle(33)).toThrow(/already settled/)
  ledger.close()
  expect(() => ledger.reserve({ id: 'agent-3', kind: 'agent', upperBound: 5 })).toThrow(/unavailable/)
  expect(ledger.summary()).toMatchObject({
    cnyMicros: { limit: 100, spent: 104, pending: 0 },
    exceededReservation: true,
  })
})


it('shares the Luna limit across simulation and judging while holding unconfirmed calls', () => {
  const { file, ledger } = fixture(2)
  const round = { cnyMicros: 100, humanSeconds: 60, lunaCalls: 1 }
  const original = ledger.reserve({ id: 'sim-1', kind: 'luna_user_simulator', upperBound: 1 }, round)
  expect(original).not.toBeNull()
  expect(ledger.reserve({ id: 'judge', kind: 'luna_initial_judge', upperBound: 1 }, round)).toBeNull()
  const retry = ledger.reserve({ id: 'sim-2', kind: 'luna_user_simulator', upperBound: 1, retryOf: 'sim-1' })
  retry!.settle(1, 'second-agent-id')
  expect(ledger.reserve({ id: 'review', kind: 'luna_review', upperBound: 1 })).toBeNull()
  expect(ledger.reserve({ id: 'api', kind: 'agent', upperBound: 100 })).not.toBeNull()
  expect(ledger.summary().lunaCalls).toEqual({ limit: 2, spent: 1, pending: 1 })
  expect(readFileSync(file, 'utf8')).toContain('"reason":"round_limit"')
  expect(readFileSync(file, 'utf8')).toContain('"providerRequestId":"second-agent-id"')
})

it('rejects Luna without an allocation or with a reservation other than one call', () => {
  const { ledger } = fixture()
  expect(ledger.reserve({ id: 'review', kind: 'luna_review', upperBound: 1 })).toBeNull()
  expect(() => ledger.reserve({ id: 'review', kind: 'luna_review', upperBound: 0 })).toThrow(/one Luna/)
})
