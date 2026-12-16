import { createInterface } from 'node:readline'
import { createExperimentCostLedger } from '../packages/search/src/cost-ledger.ts'
import { executeMeteredChat } from '../packages/search/src/metered-chat.ts'

const bases = {
  deepseek: {
    model: 'deepseek-flash', key: process.env.DEEPSEEK_API_KEY, provider: 'deepseek',
    baseUrl: 'https://api.deepseek.com/v1', maxInputTokens: 1_048_576,
    tariff: { tariffId: 'deepseek-flash-public-peak-2026-12-03', input: 2_000_000, cachedInput: 40_000, output: 8_000_000 },
    parameters: { temperature: 0, thinking: { type: 'disabled' } },
  },
  qwen: {
    model: 'Qwen/Qwen3-8B', key: process.env.SILICONFLOW_API_KEY, provider: 'siliconflow',
    baseUrl: 'https://api.siliconflow.cn/v1', maxInputTokens: 131_072,
    tariff: { tariffId: 'siliconflow-qwen3-8b-public-zero', input: 0, cachedInput: 0, output: 0 },
    parameters: { temperature: 0, enable_thinking: false },
  },
} as const

async function verifyQwenPricing(key: string) {
  const { model, baseUrl } = bases.qwen
  const signal = AbortSignal.timeout(15_000)
  const [pricing, models] = await Promise.all([
    fetch('https://www.siliconflow.cn/pricing', { signal }),
    fetch(baseUrl + '/models', { headers: { Authorization: 'Bearer ' + key }, signal }),
  ])
  if (!pricing.ok || !models.ok || new URL(pricing.url).hostname !== 'www.siliconflow.cn'
      || new URL(models.url).hostname !== 'api.siliconflow.cn') throw new Error('Qwen verification unavailable')
  const catalog = await models.json() as { data: Array<{ id: string }> }
  if (!catalog.data.some(entry => entry.id === model)) throw new Error('Qwen model unavailable in this account')
  const markup = (await pricing.text()).replaceAll('\\"', '"')
  const components = [...markup.matchAll(/\{"playgroundName":"Qwen\/Qwen3-8B","componentCode":"(input-tokens|output-tokens)","componentZhCnName":"[^"]*","coordinateDesc":"","realTimePriceCnyUnit":"([^"]+)","unitZhCnName":"K tokens"\}/g)]
  if (components.length !== 2 || new Set(components.map(component => component[1])).size !== 2
      || components.some(component => !/^0(?:\.0+)?$/.test(component[2]))) {
    throw new Error('Qwen input/output prices are not both verified zero')
  }
}

const baseName = process.argv[5] ?? 'deepseek'
if (baseName !== 'deepseek' && baseName !== 'qwen') throw new Error('Unknown Retail model provider')
const { model, key, provider, baseUrl, maxInputTokens, tariff, parameters } = bases[baseName]
if (!key?.trim() || process.argv[2] !== '--execute' || !process.argv[3]) {
  throw new Error('An explicit calibration run and matching local credential are required')
}
const mode = process.argv[6]
const diagnosticAutoTools = mode === '--diagnose-auto-tools' && baseName === 'qwen'
const meterLuna = mode === '--meter-luna'
if (mode !== undefined && !diagnosticAutoTools && !meterLuna) {
  throw new Error('Unknown Retail diagnostic mode')
}
const lunaCalls = Number(process.argv[7] ?? '7')
if (meterLuna && lunaCalls !== 7 && lunaCalls !== 13 && lunaCalls !== 19) throw new Error('Invalid Luna calibration quota')
if (baseName === 'qwen') await verifyQwenPricing(key)
const maxOutputTokens = 512
const maxAttempts = Number(process.argv[4] ?? '6')
if (!Number.isSafeInteger(maxAttempts) || maxAttempts < 1 || maxAttempts > 32) {
  throw new Error('Invalid development attempt limit')
}
const perRequestMicros = Math.ceil((tariff.input * maxInputTokens + tariff.output * maxOutputTokens) / 1_000_000)
const ledger = createExperimentCostLedger(process.argv[3], {
  cnyMicros: perRequestMicros * maxAttempts, humanSeconds: 0, ...(meterLuna ? { lunaCalls } : {}),
})
const lunaPending = new Set<string>()
const lines = createInterface({ input: process.stdin })
let attempts = 0
try {
  for await (const line of lines) {
    const request = JSON.parse(line)
    if (meterLuna && request.operation === 'reserve_luna') {
      const { id, kind } = request
      if (kind !== 'luna_user_simulator' && kind !== 'luna_initial_judge') {
        console.log(JSON.stringify({ id, status: 'out_of_scope' }))
        continue
      }
      const reserved = ledger.reserve({ id, kind, upperBound: 1, retryOf: request.retryOf ?? undefined })
      if (reserved) lunaPending.add(id)
      console.log(JSON.stringify({ id, status: reserved ? 'completed' : 'budget_exhausted' }))
      continue
    }
    if (meterLuna && request.operation === 'settle_luna') {
      const { id, agentId } = request
      if (!lunaPending.has(id) || typeof agentId !== 'string' || !agentId.trim()) {
        console.log(JSON.stringify({ id, status: 'out_of_scope' }))
        continue
      }
      ledger.settleAttempt(id, 1, agentId)
      lunaPending.delete(id)
      console.log(JSON.stringify({ id, status: 'completed' }))
      continue
    }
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
        provider, model, baseUrl, apiKey: key,
        noCacheBilling: baseName === 'qwen',
        timeoutMs: 45_000, messages: request.messages, tools: request.tools,
        parameters: diagnosticAutoTools ? { ...parameters, tool_choice: 'auto' } : parameters,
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
