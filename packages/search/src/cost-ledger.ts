import { appendFileSync, closeSync, fsyncSync, openSync } from 'node:fs'

export type CostKind = 'agent' | 'user_simulator' | 'initial_judge' | 'machine_review' | 'human_review'

export interface CostAttempt {
  id: string
  kind: CostKind
  /** Millionths of a yuan for API calls, seconds for human review. */
  upperBound: number
  retryOf?: string
}

interface CostLimits {
  cnyMicros: number
  humanSeconds: number
}

interface Balance {
  spent: number
  pending: number
}

function checkAmount(amount: number, field: string): void {
  if (!Number.isSafeInteger(amount) || amount < 0) {
    throw new Error(`${field} must be a nonnegative safe integer`)
  }
}

/** One exclusive journal per method and base. An unmatched reservation stays charged
 * against the limit until it can be reconciled from provider usage. */
export function createExperimentCostLedger(filename: string, limits: CostLimits) {
  checkAmount(limits.cnyMicros, 'cnyMicros')
  checkAmount(limits.humanSeconds, 'humanSeconds')
  const caps = { ...limits }
  const balances = {
    cnyMicros: { spent: 0, pending: 0 },
    humanSeconds: { spent: 0, pending: 0 },
  } satisfies Record<keyof CostLimits, Balance>
  const attempts = new Map<string, {
    kind: CostKind; unit: keyof CostLimits; upperBound: number; settled: boolean
  }>()
  const fd = openSync(filename, 'wx')
  let closed = false
  let integrityError = false
  let exceededReservation = false

  function append(event: object): void {
    if (closed || integrityError) throw new Error('Cost journal is unavailable')
    try {
      appendFileSync(fd, JSON.stringify(event) + '\n', 'utf8')
      fsyncSync(fd)
    } catch (error) {
      integrityError = true
      throw error
    }
  }

  try {
    append({ type: 'limits', ...caps })
  } catch (error) {
    closeSync(fd)
    throw error
  }

  function settleAttempt(id: string, actual: number, providerRequestId?: string): void {
    checkAmount(actual, 'actual')
    const entry = attempts.get(id)
    if (!entry) throw new Error(`Attempt was not reserved: ${id}`)
    if (entry.settled) throw new Error(`Attempt already settled: ${id}`)
    const balance = balances[entry.unit]
    const total = balance.spent + actual
    checkAmount(total, 'total spent')
    const overrun = actual > entry.upperBound
    append({ type: 'settled', id, actual, providerRequestId, exceededReservation: overrun })
    entry.settled = true
    balance.pending -= entry.upperBound
    balance.spent = total
    exceededReservation ||= overrun
  }

  return {
    /** Call before dispatching each attempt. A denied reservation authorizes no work. */
    reserve(attempt: CostAttempt, roundCeiling?: CostLimits): { settle(actual: number, providerRequestId?: string): void } | null {
      const { id, kind, upperBound, retryOf } = attempt
      checkAmount(upperBound, 'upperBound')
      if (!id.trim() || attempts.has(id)) throw new Error(`Invalid or duplicate attempt ID: ${id}`)
      if (retryOf !== undefined && attempts.get(retryOf)?.kind !== kind) {
        throw new Error(`Retry must reference a reserved attempt of the same kind: ${retryOf}`)
      }
      const unit = kind === 'human_review' ? 'humanSeconds' : 'cnyMicros'
      const balance = balances[unit]
      const ceiling = roundCeiling?.[unit] ?? caps[unit]
      checkAmount(ceiling, 'round ceiling')
      const reason = exceededReservation ? 'reservation_exceeded'
        : upperBound > caps[unit] - balance.spent - balance.pending ? 'limit'
        : upperBound > ceiling - balance.spent - balance.pending ? 'round_limit' : null
      if (reason !== null) {
        append({ type: 'denied', ...attempt, reason })
        return null
      }
      append({ type: 'reserved', ...attempt })
      attempts.set(id, { kind, unit, upperBound, settled: false })
      balance.pending += upperBound

      return {
        /** Settle only from observed usage, including explicit zero if known. */
        settle: (actual, providerRequestId) => settleAttempt(id, actual, providerRequestId),
      }
    },
    settleAttempt,
    recordUsage(id: string, usage: object) {
      const entry = attempts.get(id)
      if (!entry || entry.settled || entry.unit !== 'cnyMicros') {
        throw new Error(`Attempt is not pending API usage: ${id}`)
      }
      append({ type: 'usage', id, usage })
    },
    summary() {
      return {
        cnyMicros: { limit: caps.cnyMicros, ...balances.cnyMicros },
        humanSeconds: { limit: caps.humanSeconds, ...balances.humanSeconds },
        unsettledAttemptIds: [...attempts].filter(([, value]) => !value.settled).map(([id]) => id),
        exceededReservation,
      }
    },
    close() {
      if (closed) return
      closeSync(fd)
      closed = true
    },
  }
}
