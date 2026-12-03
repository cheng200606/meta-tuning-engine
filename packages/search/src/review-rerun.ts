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
  weights?: RewardWeights
  /** The dispatcher journals shared costs before starting and reserves each billable attempt itself. */
  dispatch(action: Action): Promise<ActionResult>
}

/** Select one fixed-capacity round using a caller-owned journal and provider adapter. */
export async function runReviewRerunRound(spec: ReviewRerunRoundSpec) {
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
  let stop: 'options_exhausted' | 'budget_exhausted' = 'options_exhausted'

  while (true) {
    let id: string | undefined
    if (spec.method === 'random_review' && remainingReviews.size > 0) {
      const pool = [...remainingReviews].sort()
      id = pool[Math.floor(rng() * pool.length)]
    } else if (spec.method === 'targeted_review') {
      id = findPivotalReviews([...evidence.values()], spec.keep, spec.weights)
        .find((candidate) => remainingReviews.has(candidate.episodeId))?.episodeId
    }
    const kind = id === undefined ? 'rerun' : 'review'
    if (id === undefined && (spec.method === 'extra_rerun'
        || (spec.method === 'targeted_review' && spec.targetedFallback === 'rerun'))) {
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
  }
}
import path from 'node:path'
import { createExperimentCostLedger, type CostAttempt } from './cost-ledger.js'

type Ledger = ReturnType<typeof createExperimentCostLedger>
type ComparisonSpec = Omit<ReviewRerunRoundSpec, 'method' | 'dispatch'> & {
  journalDirectory: string
  limits: Parameters<typeof createExperimentCostLedger>[1]
  /** Each settled initial expense is charged once to every arm's budget. */
  sharedCosts: ReadonlyArray<Omit<CostAttempt, 'upperBound'> & { actual: number }>
  dispatch(method: ReviewRerunMethod, action: Action, ledger: Ledger): Promise<ActionResult>
}

export async function compareReviewRerunRound(spec: ComparisonSpec) {
  const methods = ['extra_rerun', 'random_review', 'targeted_review'] as const
  const results = []
  for (const method of methods) {
    const ledger = createExperimentCostLedger(path.join(spec.journalDirectory, `${method}.jsonl`), spec.limits)
    try {
      for (const { actual, ...attempt } of spec.sharedCosts) {
        const reservation = ledger.reserve({ ...attempt, upperBound: actual })
        if (!reservation) throw new Error('Shared initial costs exceed the arm limit')
        reservation.settle(actual)
      }
      const result = await runReviewRerunRound({
        ...spec, method, dispatch: (action) => spec.dispatch(method, action, ledger),
      })
      results.push({ ...result, costs: ledger.summary() })
    } finally {
      ledger.close()
    }
  }
  return results
}
