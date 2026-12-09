import { rankFixedCohort, type ReviewableEpisode } from './halving.js'
import type { RewardWeights } from './index.js'

type DevelopmentEpisode = ReviewableEpisode & {
  taskId: string
  protocolId: string
}

type Unavailable = { status: 'unavailable'; reason: 'insufficient_evidence' | 'sandbox_error' | 'infra_error' }
type DevelopmentContrast = { id: string; sourceId: string } & (
  | { kind: 'review'; result: Unavailable | { status: 'reviewed'; success: boolean } }
  | { kind: 'rerun'; result: Unavailable | { status: 'reran'; episode: DevelopmentEpisode } }
)

interface DevelopmentRetentionSpec {
  initial: readonly DevelopmentEpisode[]
  contrasts: readonly DevelopmentContrast[]
  keep: number
  weights?: RewardWeights
}

/** Replay each observed calibration contrast separately against the same frozen cohort. */
export function measureDevelopmentRetention({ initial, contrasts, keep, weights }: DevelopmentRetentionSpec) {
  const sources = new Map(initial.map(episode => [episode.id, episode]))
  if (sources.size !== initial.length) throw new Error('Duplicate development episode IDs')
  const baseline = rankFixedCohort(initial, keep, weights).kept
  if (baseline.length !== keep || new Set(initial.map(episode => episode.configId)).size <= keep) {
    throw new Error('Development replay requires a cohort with an elimination boundary')
  }
  const before = new Set(baseline)
  const attemptIds = new Set<string>()
  const reviewedSources = new Set<string>()
  const trajectoryIds = new Set(sources.keys())
  const counts = {
    review: { changedRetention: 0, observed: 0, unavailable: 0 },
    rerun: { changedRetention: 0, observed: 0, unavailable: 0 },
  }
  const audit = contrasts.map(contrast => {
    const { id, sourceId, kind, result } = contrast
    if (!id.trim() || attemptIds.has(id)) throw new Error('Invalid or duplicate development attempt ID')
    attemptIds.add(id)
    const source = sources.get(sourceId)
    if (!source) throw new Error(`Unknown development source: ${sourceId}`)
    const totals = counts[kind]
    if (result.status === 'unavailable') {
      totals.unavailable++
      return { id, kind, sourceId, status: result.status, reason: result.reason } as const
    }

    let evidence: readonly DevelopmentEpisode[]
    if (result.status === 'reviewed') {
      if (reviewedSources.has(sourceId)) throw new Error('Expected one finalized review per trajectory')
      reviewedSources.add(sourceId)
      evidence = initial.map(episode => episode.id === sourceId
        ? { ...source, metrics: { ...source.metrics, success: result.success } }
        : episode)
    } else {
      const { episode } = result
      if (trajectoryIds.has(episode.id) || episode.configId !== source.configId
          || episode.taskId !== source.taskId || episode.protocolId !== source.protocolId) {
        throw new Error('Rerun must use a fresh episode and match source task, configuration and protocol')
      }
      trajectoryIds.add(episode.id)
      evidence = [...initial, episode]
    }

    const kept = rankFixedCohort(evidence, keep, weights).kept
    const added = kept.filter(config => !before.has(config))
    const dropped = baseline.filter(config => !kept.includes(config))
    totals.observed++
    if (added.length) totals.changedRetention++
    return { id, kind, sourceId, status: result.status, added, dropped } as const
  })
  return { baseline, ...counts, audit }
}
