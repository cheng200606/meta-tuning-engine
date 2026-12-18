import path from 'node:path'
import { certifyRetention } from './review-certificate.js'
import { COST_UNITS, costUnit, createExperimentCostLedger, type CostAttempt } from './cost-ledger.js'
import {
  findPivotalReviews, mulberry32, rankFixedCohort, type ReviewableEpisode,
} from './halving.js'
import type { RewardWeights } from './index.js'

export type ReviewRerunMethod = 'extra_rerun' | 'random_review' | 'targeted_review'
type Action = { kind: 'review' | 'rerun'; sourceId: string; configId: string; ordinal: number }
type ActionResult =
  | { status: 'budget_exhausted' }
  | { status: 'unavailable'; reason: 'insufficient_evidence' | 'sandbox_error' | 'infra_error' }
  | { status: 'reviewed'; success: boolean }
  | { status: 'reran'; episode: ReviewableEpisode }

type PivotalFrequency = { changedRetention: number; observed: number }
type DevelopmentRule = {
  review: PivotalFrequency
  rerun: PivotalFrequency
  minimumObservations: number
  minimumRateGap: number
  inconclusive: 'review' | 'rerun'
}

function decideTargetedAction(rule: DevelopmentRule | undefined) {
  if (!rule) return { prefer: 'review', reason: 'pivotal_review_default' } as const
  const { review, rerun, minimumObservations, minimumRateGap, inconclusive } = rule
  if (!Number.isSafeInteger(minimumObservations) || minimumObservations < 1
      || !Number.isFinite(minimumRateGap) || minimumRateGap <= 0 || minimumRateGap > 1) {
    throw new Error('Invalid development thresholds')
  }
  for (const evidence of [review, rerun]) {
    if (!Number.isSafeInteger(evidence.observed) || !Number.isSafeInteger(evidence.changedRetention)
        || evidence.changedRetention < 0 || evidence.observed < evidence.changedRetention) {
      throw new Error('Invalid development retention counts')
    }
  }
  if (Math.min(review.observed, rerun.observed) < minimumObservations) {
    return { prefer: inconclusive, reason: 'insufficient_development_observations' } as const
  }
  const gap = rerun.changedRetention / rerun.observed - review.changedRetention / review.observed
  if (Math.abs(gap) < minimumRateGap) {
    return { prefer: inconclusive, reason: 'development_rate_gap_below_threshold' } as const
  }
  return gap > 0
    ? { prefer: 'rerun', reason: 'development_prefers_rerun' } as const
    : { prefer: 'review', reason: 'development_prefers_review' } as const
}

interface ReviewRerunRoundSpec {
  method: ReviewRerunMethod
  initial: readonly ReviewableEpisode[]
  /** Eligible review sources have saved evidence. Use the same set for both review methods. */
  reviewSources: readonly string[]
  /** Development-frozen rerun order. Repeated source IDs request independent trials. */
  rerunSources: readonly string[]
  keep: number
  seed: number
  targetedFallback: 'rerun' | 'stop'
  /** Freeze counts, thresholds and default using development evidence before search. */
  developmentRule?: DevelopmentRule
  /** Both review arms must establish stable membership over exactly reviewSources. */
  reviewStopping?: 'certificate'
  weights?: RewardWeights
  /** The dispatcher journals shared costs before starting and reserves each billable attempt itself. */
  dispatch(action: Action): Promise<ActionResult>
}

function validateStopping(spec: Pick<ReviewRerunRoundSpec, 'reviewStopping' | 'targetedFallback' | 'developmentRule'>) {
  if (spec.reviewStopping !== undefined && spec.reviewStopping !== 'certificate') {
    throw new Error('Unexpected review stopping rule')
  }
  if (spec.reviewStopping === 'certificate' && (spec.targetedFallback !== 'stop' || spec.developmentRule)) {
    throw new Error('Certificate mode requires fixed evidence, no rerun fallback or adaptive switching')
  }
}

/** Select one fixed-capacity round using a caller-owned journal and provider adapter. */
export async function runReviewRerunRound(spec: ReviewRerunRoundSpec) {
  validateStopping(spec)
  const certificate = spec.reviewStopping === 'certificate' && spec.method !== 'extra_rerun'
  const targeted = certificate ? { prefer: 'review', reason: 'retention_certificate' } as const
    : decideTargetedAction(spec.developmentRule)
  const original = new Map(spec.initial.map((episode) => [episode.id, episode]))
  if (original.size !== spec.initial.length) throw new Error('Duplicate initial episode IDs')
  const initial = rankFixedCohort(spec.initial, spec.keep, spec.weights)
  if (initial.kept.length === 0) throw new Error('A selection round requires observations')
  for (const id of [...spec.reviewSources, ...spec.rerunSources]) {
    if (!original.has(id)) throw new Error(`Unknown initial episode ID: ${id}`)
  }
  const evidence = new Map(original)
  const remainingReviews = new Set(spec.reviewSources)
  const rng = mulberry32(spec.seed)
  const actions: Array<{ action: Action; result: ActionResult }> = []
  let rerunIndex = 0
  let stop: 'options_exhausted' | 'budget_exhausted' | 'stable' | 'unavailable' = 'options_exhausted'

  while (true) {
    let id: string | undefined
    if (certificate) {
      const scope = [...evidence.values()].map(e => ({
        ...e, dispute: remainingReviews.has(e.id) ? 'pending' : undefined,
      }))
      const decision = certifyRetention(scope, spec.keep, spec.weights)
      if (decision.stable) {
        stop = 'stable'
        break
      }
      if (spec.method === 'targeted_review') id = decision.next
    }
    if (spec.method === 'random_review' && remainingReviews.size > 0) {
      const pool = [...remainingReviews].sort()
      id = pool[Math.floor(rng() * pool.length)]
    } else if (!certificate && spec.method === 'targeted_review' && targeted.prefer === 'review') {
      id = findPivotalReviews([...evidence.values()], spec.keep, spec.weights)
        .find((candidate) => remainingReviews.has(candidate.episodeId))?.episodeId
    }
    const kind = id === undefined ? 'rerun' : 'review'
    if (id === undefined && (spec.method === 'extra_rerun'
        || (spec.method === 'targeted_review' && (targeted.prefer === 'rerun' || spec.targetedFallback === 'rerun')))) {
      id = spec.rerunSources[rerunIndex++]
    }
    if (id === undefined) break

    const source = evidence.get(id)!
    const action: Action = { kind, sourceId: id, configId: source.configId, ordinal: actions.length }
    const result = await spec.dispatch(action)
    actions.push({ action, result })
    if (result.status === 'budget_exhausted') {
      stop = 'budget_exhausted'
      break
    }
    if (certificate && result.status === 'unavailable') {
      stop = 'unavailable'
      break
    }
    if (kind === 'review') remainingReviews.delete(id)
    if (result.status === 'reviewed' && kind === 'review') {
      evidence.set(id, { ...source, metrics: { ...source.metrics, success: result.success } })
    } else if (result.status === 'reran' && kind === 'rerun') {
      if (result.episode.configId !== source.configId || evidence.has(result.episode.id)) {
        throw new Error('A rerun must provide a fresh episode for the same configuration')
      }
      evidence.set(result.episode.id, result.episode)
    } else if (result.status !== 'unavailable') {
      throw new Error(`Unexpected ${result.status} result for ${kind}`)
    }
  }

  return {
    method: spec.method, initial, final: rankFixedCohort([...evidence.values()], spec.keep, spec.weights),
    actions, stop,
    ...(certificate ? { certificate: {
      stable: stop === 'stable', scope: [...new Set(spec.reviewSources)], unresolved: [...remainingReviews],
    } } : {}),
    ...(spec.method === 'targeted_review' ? { targetedDecision: targeted } : {}),
  }
}
type Ledger = ReturnType<typeof createExperimentCostLedger>
type CommonComparison = {
  journalDirectory: string
  limits: Parameters<typeof createExperimentCostLedger>[1]
  /** Each settled initial expense is charged once to every arm's budget. */
  sharedCosts: ReadonlyArray<Omit<CostAttempt, 'upperBound'> & { actual: number }>
}
type ComparisonSpec = Omit<ReviewRerunRoundSpec, 'method' | 'dispatch'> & CommonComparison & {
  dispatch(method: ReviewRerunMethod, action: Action, ledger: Ledger): Promise<ActionResult>
}

async function runComparisonArms<T>(
  spec: CommonComparison,
  runArm: (method: ReviewRerunMethod, ledger: Ledger) => Promise<T>,
) {
  const methods = ['extra_rerun', 'random_review', 'targeted_review'] as const
  if (spec.sharedCosts.some(attempt => costUnit(attempt.kind) === 'lunaCalls' && attempt.actual !== 1)) {
    throw new Error('A shared Luna charge must represent one dispatched invocation')
  }
  const results = []
  for (const method of methods) {
    const ledger = createExperimentCostLedger(path.join(spec.journalDirectory, `${method}.jsonl`), spec.limits)
    try {
      for (const { actual, ...attempt } of spec.sharedCosts) {
        const reservation = ledger.reserve({ ...attempt, upperBound: actual })
        if (!reservation) throw new Error('Shared initial costs exceed the arm limit')
        reservation.settle(actual)
      }
      results.push({ method, ...await runArm(method, ledger), costs: ledger.summary() })
    } finally {
      ledger.close()
    }
  }
  return results
}

/** A certificate compares query orders on a single fixed table. Never expose one arm's unseen labels to another. */
function fixedReviewChecks(stopping: ReviewRerunRoundSpec['reviewStopping']) {
  const inputs = new Map<number, string>()
  const answers = new Map<string, boolean>()
  return {
    input(method: ReviewRerunMethod, round: number, data: RoundInputs) {
      if (stopping !== 'certificate' || method === 'extra_rerun') return
      const values = data.initial.map(({ id, configId, metrics: m }) =>
        JSON.stringify([id, configId, m.success, m.tool_accuracy, m.steps, m.cost])).sort()
      const signature = JSON.stringify([values, [...new Set(data.reviewSources)].sort()])
      if (inputs.has(round) && inputs.get(round) !== signature) throw new Error('Different review inputs across arms')
      inputs.set(round, signature)
    },
    result(round: number, action: Action, result: ActionResult) {
      if (stopping === 'certificate' && action.kind === 'review' && result.status === 'reviewed') {
        const key = JSON.stringify([round, action.sourceId])
        if (answers.has(key) && answers.get(key) !== result.success) {
          throw new Error('Conflicting reference verdicts across arms')
        }
        answers.set(key, result.success)
      }
      return result
    },
  }
}

export function compareReviewRerunRound(spec: ComparisonSpec) {
  validateStopping(spec)
  decideTargetedAction(spec.developmentRule)
  const checks = fixedReviewChecks(spec.reviewStopping)
  return runComparisonArms(spec, (method, ledger) => {
    checks.input(method, 1, spec)
    return runReviewRerunRound({
      ...spec, method, dispatch: async (action) => checks.result(1, action, await spec.dispatch(method, action, ledger)),
    })
  })
}

type RoundInputs = Pick<ReviewRerunRoundSpec, 'initial' | 'reviewSources' | 'rerunSources'>
type SearchRound = Pick<ReviewRerunRoundSpec, 'keep' | 'seed' | 'targetedFallback' | 'developmentRule'> & {
  /** Cumulative across rounds, including settled and reserved charges. */
  ceiling: CommonComparison['limits']
  observationsPerConfig: number
}
type MultiRoundSpec = CommonComparison & {
  reviewStopping?: 'certificate'
  shared: RoundInputs
  rounds: readonly SearchRound[]
  weights?: RewardWeights
  prepareRound(
    method: ReviewRerunMethod, round: number, active: readonly string[], ledger: Ledger,
  ): Promise<{ status: 'ready'; input: RoundInputs } | { status: 'budget_exhausted' | 'unavailable' }>
  dispatch(method: ReviewRerunMethod, round: number, action: Action, ledger: Ledger): Promise<ActionResult>
}

export function compareReviewRerunSearch(spec: MultiRoundSpec) {
  const originalConfigs = [...new Set(spec.shared.initial.map(({ configId }) => configId))]
  let previousKeep = originalConfigs.length + 1
  let previousCeiling: CommonComparison['limits'] = { cnyMicros: 0, humanSeconds: 0 }
  for (const round of spec.rounds) {
    validateStopping({ ...round, reviewStopping: spec.reviewStopping })
    decideTargetedAction(round.developmentRule)
    if (!Number.isSafeInteger(round.keep) || round.keep < 1 || round.keep >= previousKeep
        || !Number.isSafeInteger(round.observationsPerConfig) || round.observationsPerConfig < 1) {
      throw new Error('Rounds must contract the candidate set using balanced observations')
    }
    for (const unit of COST_UNITS) {
      const limit = spec.limits[unit] ?? 0
      const ceiling = round.ceiling[unit] ?? limit
      if (!Number.isSafeInteger(ceiling) || ceiling < (previousCeiling[unit] ?? 0) || ceiling > limit) {
        throw new Error('Round ceilings must be cumulative and within the common arm limits')
      }
    }
    previousKeep = round.keep
    previousCeiling = { ...round.ceiling, lunaCalls: round.ceiling.lunaCalls ?? spec.limits.lunaCalls }
  }
  if (spec.rounds.at(-1)?.keep !== 1) throw new Error('The last round must select one configuration')
  for (const unit of COST_UNITS) {
    const common = spec.sharedCosts.filter((charge) => costUnit(charge.kind) === unit)
      .reduce((sum, charge) => sum + charge.actual, 0)
    if (common > (spec.rounds[0].ceiling[unit] ?? spec.limits[unit] ?? 0)) {
      throw new Error('First-round ceiling excludes shared initial costs')
    }
  }

  const checks = fixedReviewChecks(spec.reviewStopping)
  return runComparisonArms(spec, async (method, ledger) => {
    let active = originalConfigs
    let stopped: { round: number; reason: string } | null = null
    const rounds = []
    for (const [index, round] of spec.rounds.entries()) {
      const roundLedger = { ...ledger, reserve: (attempt: CostAttempt) => ledger.reserve(attempt, round.ceiling) }
      const prepared = index === 0 ? { status: 'ready' as const, input: spec.shared }
        : await spec.prepareRound(method, index + 1, active, roundLedger)
      if (prepared.status !== 'ready') {
        stopped = { round: index + 1, reason: prepared.status }
        break
      }
      const counts = new Map(active.map((id) => [id, 0]))
      for (const { configId } of prepared.input.initial) {
        const count = counts.get(configId)
        if (count === undefined) throw new Error('An eliminated configuration entered a later round')
        counts.set(configId, count + 1)
      }
      if ([...counts.values()].some((count) => count !== round.observationsPerConfig)) {
        throw new Error('Round input does not match the frozen observations per configuration')
      }
      checks.input(method, index + 1, prepared.input)
      const result = await runReviewRerunRound({
        ...prepared.input, ...round, method, weights: spec.weights, reviewStopping: spec.reviewStopping,
        dispatch: async (action) => checks.result(index + 1, action,
          await spec.dispatch(method, index + 1, action, roundLedger)),
      })
      // Only membership is certified. Provisional rank order must not influence the next round.
      active = spec.reviewStopping === 'certificate' ? [...result.final.kept].sort() : result.final.kept
      rounds.push({ round: index + 1, ...result, cumulativeCosts: ledger.summary() })
      if (result.certificate && !result.certificate.stable) {
        stopped = { round: index + 1, reason: result.stop }
        break
      }
      if (ledger.summary().exceededReservation) {
        stopped = { round: index + 1, reason: 'reservation_exceeded' }
        break
      }
    }
    return { rounds, stopped, selectedConfigId: stopped === null ? active[0] : null }
  })
}
