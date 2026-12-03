import { mkdtempSync, readFileSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, it, vi } from 'vitest'
import { createExperimentCostLedger, executeMeteredRequest, priceUsage } from './index.js'

const tariff = { tariffId: 'fixture-account', input: 2_000_000, cachedInput: 500_000, output: 8_000_000 }
const usage = { inputTokens: 100, cachedInputTokens: 80, outputTokens: 10, reasoningTokens: 6 }
const attempt = { id: 'first', kind: 'agent' as const, maxInputTokens: 100, maxOutputTokens: 10, tariff }

it('charges reasoning as part of total output and rejects invalid token partitions', () => {
  expect(priceUsage(tariff, usage)).toBe(160)
  expect(priceUsage(tariff, { inputTokens: 1, cachedInputTokens: 1, outputTokens: 0 })).toBe(1)
  expect(() => priceUsage(tariff, { ...usage, cachedInputTokens: 101 })).toThrow(/Cached input/)
  expect(() => priceUsage(tariff, { ...usage, reasoningTokens: 11 })).toThrow(/Reasoning tokens/)
})

it('reserves before dispatch, keeps estimates pending, and reconciles timeouts separately', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-meter-'))
  const file = path.join(dir, 'costs.jsonl')
  const ledger = createExperimentCostLedger(file, { cnyMicros: 300, humanSeconds: 0 })
  try {
    const send = vi.fn(async () => ({ value: 'reply', usage, providerRequestId: 'receipt-1' }))
    expect(await executeMeteredRequest(ledger, attempt, send)).toMatchObject({
      status: 'completed', value: 'reply', estimatedCnyMicros: 160, exceedsTokenCeiling: false,
    })
    expect(send).toHaveBeenCalledWith({ maxInputTokens: 100, maxOutputTokens: 10 })
    expect(ledger.summary().cnyMicros).toEqual({ limit: 300, spent: 0, pending: 280 })
    expect(await executeMeteredRequest(ledger, { ...attempt, id: 'retry' }, send)).toEqual({
      status: 'budget_exhausted',
    })
    expect(send).toHaveBeenCalledTimes(1)
    ledger.settleAttempt('first', 120, 'receipt-1')
    await expect(executeMeteredRequest(
      ledger, { ...attempt, id: 'retry', retryOf: 'first', maxInputTokens: 50 },
      async () => { throw new Error('provider timeout') },
    )).rejects.toThrow(/provider timeout/)
    expect(ledger.summary().cnyMicros).toEqual({ limit: 300, spent: 120, pending: 180 })
    ledger.settleAttempt('retry', 0)
    expect(ledger.summary().unsettledAttemptIds).toEqual([])
    const journal = readFileSync(file, 'utf8').trimEnd().split('\n').map((line) => JSON.parse(line))
    expect(journal).toContainEqual({ type: 'reserved', id: 'retry', kind: 'agent', retryOf: 'first', upperBound: 180 })
    expect(journal).toContainEqual({
      type: 'usage', id: 'first', usage: {
        tariffId: 'fixture-account', maxInputTokens: 100, maxOutputTokens: 10,
        estimatedCnyMicros: 160, usage, providerRequestId: 'receipt-1', exceedsTokenCeiling: false,
      },
    })
  } finally {
    ledger.close()
    rmSync(file)
    rmdirSync(dir)
  }
})

it('keeps an actual bill when usage is absent and halts admissions after an overrun', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-meter-'))
  const file = path.join(dir, 'costs.jsonl')
  const ledger = createExperimentCostLedger(file, { cnyMicros: 300, humanSeconds: 0 })
  try {
    await executeMeteredRequest(ledger, attempt, async () => ({
      value: 'reply', billedCnyMicros: 310, providerRequestId: 'invoice-1',
    }))
    expect(ledger.summary()).toMatchObject({
      cnyMicros: { spent: 310, pending: 0 }, exceededReservation: true,
    })
    const send = vi.fn()
    await expect(executeMeteredRequest(ledger, { ...attempt, id: 'another' }, send)).resolves.toEqual({
      status: 'budget_exhausted',
    })
    expect(send).not.toHaveBeenCalled()
  } finally {
    ledger.close()
    rmSync(file)
    rmdirSync(dir)
  }
})
