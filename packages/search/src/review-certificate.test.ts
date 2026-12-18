import { expect, it } from 'vitest'
import { findPivotalReviews, rankFixedCohort, type ReviewableEpisode } from './halving.js'
import { certifyRetention } from './review-certificate.js'

function cohort(bits: number, uncertain: number): ReviewableEpisode[] {
  return Array.from({ length: 6 }, (_, i) => ({
    id: String(i), configId: 'abc'[Math.floor(i / 2)],
    metrics: { success: Boolean(bits & (1 << i)), cost: 1, steps: 1, tool_accuracy: 1 },
    dispute: uncertain & (1 << i) ? 'pending' : undefined,
  }))
}

it('detects a joint change invisible to all individual flips', () => {
  const rows = cohort(1, 12)
  expect(findPivotalReviews(rows, 1)).toEqual([])
  expect(certifyRetention(rows, 1)).toMatchObject({ stable: false, kept: ['a'], alternative: ['b'] })
})

it('agrees with exhaustive two-sided completions including score ties', () => {
  for (const keep of [1, 2]) {
    const sets = Array.from({ length: 64 }, (_, bits) => rankFixedCohort(cohort(bits, 0), keep).kept.sort().join())
    for (let bits = 0; bits < 64; bits++) {
      for (let mask = 0; mask < 64; mask++) {
        const rows = cohort(bits, mask)
        const decision = certifyRetention(rows, keep)
        const stable = sets.every((set, value) => ((value ^ bits) & ~mask) !== 0 || set === sets[bits])
        expect(decision.stable).toBe(stable)
        if (!decision.stable) expect(rows[Number(decision.next)].dispute).toBeTruthy()
      }
    }
  }
})

it('rejects malformed, ambiguous or nonmonotone inputs', () => {
  const rows = cohort(0, 63)
  expect(() => certifyRetention([], 1)).toThrow()
  expect(() => certifyRetention([...rows, rows[0]], 1)).toThrow()
  expect(() => certifyRetention([{ ...rows[0], configId: '__proto__' }], 1)).toThrow('Incomplete candidate')
  expect(() => certifyRetention(rows, 1, { success: -1, toolAccuracy: 0, cost: 0, steps: 0 })).toThrow()
  rows[1].metrics.cost = NaN
  expect(() => certifyRetention(rows, 1)).toThrow()
})
