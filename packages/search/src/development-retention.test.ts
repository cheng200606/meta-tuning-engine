import { expect, it } from 'vitest'
import { measureDevelopmentRetention } from './index.js'

const episode = (id: string, configId: string, success: boolean, taskId = '107') => ({
  id, configId, taskId, protocolId: 'fixed-calibration',
  metrics: { success, tool_accuracy: 1, steps: 1, cost: 1 },
})
const initial = [episode('z1', 'z', true), episode('z2', 'z', false), episode('a1', 'a', false)]

it('measures corrections and extra trajectories against the same fixed elimination boundary', () => {
  const spec = {
    initial, keep: 1,
    contrasts: [
      { id: 'review', sourceId: 'a1', kind: 'review', result: { status: 'reviewed', success: true } },
      { id: 'rerun', sourceId: 'a1', kind: 'rerun', result: { status: 'reran', episode: episode('a-new', 'a', true) } },
      { id: 'agreement', sourceId: 'z1', kind: 'review', result: { status: 'reviewed', success: true } },
      { id: 'missing', sourceId: 'z1', kind: 'rerun', result: { status: 'unavailable', reason: 'sandbox_error' } },
    ],
  } as const
  const measured = measureDevelopmentRetention(spec)
  expect(measured.baseline).toEqual(['z'])
  expect(measured.review).toEqual({ changedRetention: 1, observed: 2, unavailable: 0 })
  expect(measured.rerun).toEqual({ changedRetention: 1, observed: 1, unavailable: 1 })
  expect(measured.audit).toMatchObject([
    { added: ['a'], dropped: ['z'] },
    { added: ['a'], dropped: ['z'] },
    { added: [], dropped: [] },
    { status: 'unavailable', reason: 'sandbox_error' },
  ])
  expect(initial[2].metrics.success).toBe(false)
})

it('rejects a reused trajectory or a rerun under different conditions', () => {
  for (const changed of [episode('a1', 'a', true), episode('a-new', 'a', true, '109'),
    { ...episode('a-new', 'a', true), protocolId: 'different' }]) {
    expect(() => measureDevelopmentRetention({
      initial, keep: 1,
      contrasts: [{ id: 'rerun', sourceId: 'a1', kind: 'rerun', result: { status: 'reran', episode: changed } }],
    })).toThrow(/fresh episode/)
  }
})
