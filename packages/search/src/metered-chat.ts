import type { createExperimentCostLedger } from './cost-ledger.js'
import { executeMeteredRequest, type MeteredUsage } from './metered-request.js'

type ChatProvider = 'openai' | 'deepseek' | 'siliconflow'
type JsonRecord = Record<string, unknown>
type Attempt = Parameters<typeof executeMeteredRequest>[1]

interface ChatRequest {
  provider: ChatProvider
  baseUrl: string
  apiKey: string
  model: string
  messages: readonly JsonRecord[]
  tools?: readonly JsonRecord[]
  parameters?: JsonRecord
  timeoutMs: number
  /** Supply only when the chosen model/account has no cache billing. */
  noCacheBilling?: boolean
  /** Frozen provider-specific upper bound, including wire-message and tool overhead. */
  boundInputTokens(payload: Readonly<JsonRecord>): number
}

function record(value: unknown): JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value) ? value as JsonRecord : {}
}

function tokenCount(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined
}

function readUsage(value: unknown, noCacheBilling: boolean): MeteredUsage | undefined {
  const usage = record(value)
  const input = tokenCount(usage.prompt_tokens)
  const output = tokenCount(usage.completion_tokens)
  const cachedNative = tokenCount(usage.prompt_cache_hit_tokens)
  const cachedDetailed = tokenCount(record(usage.prompt_tokens_details).cached_tokens)
  const cached = cachedNative ?? cachedDetailed ?? (noCacheBilling ? 0 : undefined)
  if (input === undefined || output === undefined || cached === undefined
      || (cachedNative !== undefined && cachedDetailed !== undefined && cachedNative !== cachedDetailed)) {
    return undefined
  }
  return {
    inputTokens: input, cachedInputTokens: cached, outputTokens: output,
    reasoningTokens: tokenCount(record(usage.completion_tokens_details).reasoning_tokens),
  }
}

export class ChatRequestError extends Error {
  constructor(readonly status: number, readonly requestId?: string) {
    super(`Chat provider returned HTTP ${status}`)
  }
}

/** No implicit retries. Callers must record each retry with a new attempt ID. */
export function executeMeteredChat(
  ledger: ReturnType<typeof createExperimentCostLedger>,
  attempt: Attempt,
  request: ChatRequest,
  fetchImpl: typeof fetch = fetch,
) {
  const { model, messages, tools, parameters = {}, provider, timeoutMs } = request
  const base = new URL(request.baseUrl)
  if (base.username || base.password || base.search || base.hash) throw new Error('Invalid chat base URL')
  const loopback = ['127.0.0.1', '[::1]', 'localhost'].includes(base.hostname)
  if (base.protocol !== 'https:' && !(base.protocol === 'http:' && loopback)) {
    throw new Error('Chat provider requires HTTPS')
  }
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs <= 0 || timeoutMs > 2_147_483_647) {
    throw new Error('A valid request timeout is required')
  }
  if (!model.trim() || !request.apiKey.trim() || !messages.length || attempt.maxOutputTokens < 1) {
    throw new Error('A model, credential, messages and positive output ceiling are required')
  }
  for (const key of ['model', 'messages', 'tools', 'stream', 'n', 'max_tokens', 'max_completion_tokens']) {
    if (Object.hasOwn(parameters, key)) throw new Error(`The transport controls ${key}`)
  }
  if (provider === 'siliconflow' && (parameters.enable_thinking !== false || Object.hasOwn(parameters, 'thinking_budget'))) {
    throw new Error('SiliconFlow requires a non-thinking model mode for this billable output ceiling')
  }
  if (provider === 'siliconflow' && Object.hasOwn(parameters, 'reasoning_effort')) {
    throw new Error('SiliconFlow reasoning effort is incompatible with this request ceiling')
  }
  if (tools?.some((tool) => tool.type !== 'function')) {
    throw new Error('Only local function definitions belong in this token-metered chat')
  }

  const limitField = provider === 'openai' ? 'max_completion_tokens' : 'max_tokens'
  const payload: JsonRecord = { ...parameters, model, messages, stream: false, [limitField]: attempt.maxOutputTokens }
  if (tools?.length) payload.tools = tools
  const bound = request.boundInputTokens(payload)
  if (!Number.isSafeInteger(bound) || bound < 1 || bound > attempt.maxInputTokens) {
    throw new Error('Input token bound is unknown or exceeds the frozen request ceiling')
  }
  const body = JSON.stringify(payload)
  const endpoint = new URL(base)
  endpoint.pathname = `${base.pathname.replace(/\/+$/, '')}/chat/completions`
  return executeMeteredRequest(ledger, attempt, async () => {
    const reply = await fetchImpl(endpoint, {
      method: 'POST', body, redirect: 'error', signal: AbortSignal.timeout(timeoutMs),
      headers: { authorization: `Bearer ${request.apiKey}`, 'content-type': 'application/json' },
    })
    const headerId = reply.headers.get('x-request-id') ?? reply.headers.get('x-siliconcloud-trace-id') ?? undefined
    if (!reply.ok) {
      ledger.recordUsage(attempt.id, { httpStatus: reply.status, providerRequestId: headerId })
      await reply.body?.cancel().catch(() => {})
      throw new ChatRequestError(reply.status, headerId)
    }
    const response = record(await reply.json())
    return {
      value: response,
      providerRequestId: headerId ?? (typeof response.id === 'string' ? response.id : undefined),
      usage: readUsage(response.usage, request.noCacheBilling === true),
    }
  })
}
