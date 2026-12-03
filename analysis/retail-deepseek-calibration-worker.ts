import { createInterface } from 'node:readline'
import { createExperimentCostLedger } from '../packages/search/src/cost-ledger.ts'
import { executeMeteredChat } from '../packages/search/src/metered-chat.ts'

const model = 'deepseek-flash'
const key = process.env.DEEPSEEK_API_KEY
if (!key?.trim() || process.argv[2] !== '--execute' || !process.argv[3]) {
  throw new Error('An explicit calibration run and local DeepSeek credential are required')
}
const tariff = { tariffId: 'deepseek-flash-public-peak-2026-12-03', input: 2_000_000, cachedInput: 40_000, output: 8_000_000 }
// Use the entire published 1M context (rounded up to binary 1 Mi tokens).
const maxInputTokens = 1_048_576
const maxOutputTokens = 512
const maxAttempts = Number(process.argv[4] ?? '6')
if (!Number.isSafeInteger(maxAttempts) || maxAttempts < 1 || maxAttempts > 16) {
  throw new Error('Invalid development attempt limit')
}
const perRequestMicros = 2 * maxInputTokens + 8 * maxOutputTokens
const ledger = createExperimentCostLedger(process.argv[3], { cnyMicros: perRequestMicros * maxAttempts, humanSeconds: 0 })
const lines = createInterface({ input: process.stdin })
let attempts = 0
try {
  for await (const line of lines) {
    const request = JSON.parse(line)
    if (request.model !== model || request.kind !== 'agent' || attempts >= maxAttempts) {
      const status = attempts >= maxAttempts ? 'agent_attempt_limit' : 'out_of_scope'
      console.log(JSON.stringify({ id: request.id, status }))
      continue
    }
    attempts++
    try {
      const result = await executeMeteredChat(ledger, {
        id: request.id, kind: 'agent', maxInputTokens, maxOutputTokens, tariff,
      }, {
        provider: 'deepseek', model, baseUrl: 'https://api.deepseek.com/v1', apiKey: key,
        timeoutMs: 45_000, messages: request.messages, tools: request.tools,
        parameters: { temperature: 0, thinking: { type: 'disabled' } },
        boundInputTokens: () => maxInputTokens,
      })
      console.log(JSON.stringify({ id: request.id, ...result }))
      if (result.status === 'completed' && (result.exceedsTokenCeiling || result.usageError)) break
    } catch {
      console.log(JSON.stringify({ id: request.id, status: 'infra_error' }))
      break
    }
  }
} finally {
  ledger.close()
}
