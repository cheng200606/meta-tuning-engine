import type { CostAttempt, createExperimentCostLedger } from './cost-ledger.js'

const TOKENS_PER_MILLION = 1_000_000n

/** Account rates converted to millionths of a yuan per million tokens. */
export interface TokenTariff {
  tariffId: string
  input: number
  cachedInput: number
  output: number
}

export interface MeteredUsage {
  inputTokens: number
  cachedInputTokens: number
  /** Total billable output, including reasoning tokens where applicable. */
  outputTokens: number
  reasoningTokens?: number
}

interface MeteredAttempt extends Omit<CostAttempt, 'kind' | 'upperBound'> {
  kind: Exclude<CostAttempt['kind'], 'human_review'>
  maxInputTokens: number
  maxOutputTokens: number
  tariff: TokenTariff
}

function integer(value: number, label: string): bigint {
  if (!Number.isSafeInteger(value) || value < 0) throw new Error(`Invalid ${label}`)
  return BigInt(value)
}

export function priceUsage(tariff: TokenTariff, usage: MeteredUsage): number {
  const input = integer(usage.inputTokens, 'input token count')
  const cached = integer(usage.cachedInputTokens, 'cached input token count')
  const output = integer(usage.outputTokens, 'output token count')
  if (cached > input) throw new Error('Cached input tokens exceed input tokens')
  if (usage.reasoningTokens !== undefined && integer(usage.reasoningTokens, 'reasoning token count') > output) {
    throw new Error('Reasoning tokens exceed billable output tokens')
  }
  const numerator = (input - cached) * integer(tariff.input, 'input tariff')
    + cached * integer(tariff.cachedInput, 'cached input tariff')
    + output * integer(tariff.output, 'output tariff')
  const micros = Number((numerator + TOKENS_PER_MILLION - 1n) / TOKENS_PER_MILLION)
  if (!Number.isSafeInteger(micros)) throw new Error('Request price exceeds safe monetary range')
  return micros
}

interface ProviderResponse<T> {
  value: T
  providerRequestId?: string
  usage?: MeteredUsage
  /** Include only when exact billed or account-reconciled. */
  billedCnyMicros?: number
}

/** The injected sender must enforce the token ceilings and issue one physical request. */
export async function executeMeteredRequest<T>(
  ledger: ReturnType<typeof createExperimentCostLedger>,
  attempt: MeteredAttempt,
  send: (limits: { maxInputTokens: number; maxOutputTokens: number }) => Promise<ProviderResponse<T>>,
) {
  const { tariff, maxInputTokens, maxOutputTokens, id, kind, retryOf } = attempt
  if (!tariff.tariffId.trim()) throw new Error('An account tariff identity is required')
  integer(tariff.input, 'input tariff')
  integer(tariff.cachedInput, 'cached input tariff')
  const upperBound = priceUsage(
    { ...tariff, input: Math.max(tariff.input, tariff.cachedInput) },
    { inputTokens: maxInputTokens, cachedInputTokens: 0, outputTokens: maxOutputTokens },
  )
  const reservation = ledger.reserve({ id, kind, retryOf, upperBound })
  if (!reservation) return { status: 'budget_exhausted' } as const

  const response = await send({ maxInputTokens, maxOutputTokens })
  let estimatedCnyMicros: number | undefined
  let usageError: string | undefined
  if (response.usage) {
    try {
      estimatedCnyMicros = priceUsage(tariff, response.usage)
    } catch (error) {
      usageError = error instanceof Error ? error.message : 'Invalid provider usage'
    }
  }
  const exceedsTokenCeiling = response.usage !== undefined
    && (response.usage.inputTokens > maxInputTokens || response.usage.outputTokens > maxOutputTokens)
  ledger.recordUsage(id, {
    tariffId: tariff.tariffId, maxInputTokens, maxOutputTokens, usage: response.usage,
    providerRequestId: response.providerRequestId, estimatedCnyMicros, usageError, exceedsTokenCeiling,
  })
  if (response.billedCnyMicros !== undefined) {
    reservation.settle(response.billedCnyMicros, response.providerRequestId)
  }
  return {
    status: 'completed', value: response.value, estimatedCnyMicros, usageError, exceedsTokenCeiling,
    billedCnyMicros: response.billedCnyMicros,
  } as const
}
