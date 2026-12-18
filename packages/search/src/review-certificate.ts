import { rankFixedCohort, type ReviewableEpisode } from './halving.js'
import { DEFAULT_WEIGHTS, type RewardWeights } from './index.js'

/**
 * Exact set stability under arbitrary Boolean completions of unresolved disputes.
 * Recompute after each verdict, clearing only the resolved episode's dispute.
 * Scores and order inside the retained set are not certified.
 */
export function certifyRetention(
  episodes: readonly ReviewableEpisode[],
  keep: number,
  weights: RewardWeights = DEFAULT_WEIGHTS,
) {
  if (weights.success < 0 || !Object.values(weights).every(Number.isFinite)) throw Error('Invalid weights')
  const ids = new Set<string>()
  for (const e of episodes) {
    const { success, steps, cost, tool_accuracy } = e.metrics
    if (!e.id || !e.configId || ids.has(e.id)) throw Error('Missing or duplicate identifier')
    if (typeof success !== 'boolean' || ![steps, cost, tool_accuracy].every(Number.isFinite)) throw Error('Invalid metrics')
    ids.add(e.id)
  }
  const candidates = new Set(episodes.map(e => e.configId))
  if (keep > candidates.size) throw Error('Too few candidates')
  const rank = (rows: readonly ReviewableEpisode[]) => {
    const { kept, scores } = rankFixedCohort(rows, keep, weights)
    if (Object.keys(scores).length !== candidates.size) throw Error('Incomplete candidate scores')
    if (!Object.values(scores).every(Number.isFinite)) throw Error('Nonfinite score')
    return kept
  }
  const kept = rank(episodes)
  const worst = episodes.map(e => e.dispute?.trim()
    ? { ...e, metrics: { ...e.metrics, success: !kept.includes(e.configId) } } : e)
  const alternative = rank(worst)
  const entrants = alternative.filter(c => !kept.includes(c))
  if (!entrants.length) return { stable: true as const, kept }
  const displaced = kept.filter(c => !alternative.includes(c)).reverse()
  for (const cid of [...entrants, ...displaced]) {
    const next = episodes.filter((e, i) => e.configId === cid && e.metrics.success !== worst[i].metrics.success)
      .sort((a, b) => a.id.localeCompare(b.id))[0]
    if (next) return { stable: false as const, kept, alternative, next: next.id }
  }
  throw Error('No unresolved witness')
}
