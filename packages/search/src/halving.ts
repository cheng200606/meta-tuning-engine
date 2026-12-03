// M3 核心搜索算法（P1）：successive halving + 等预算随机对照。
// 规格：开发实验方案.md §6.2/§6.3 —— 轮次淘汰、得分差 < 裕量不淘汰（并列保留）、
// 奖励 = 0.6·success + 0.2·tool_accuracy − 0.1·norm_steps − 0.1·norm_cost（cohort 内 min-max）。
// 搜索器与执行环境解耦：注入 EpisodeRunner（真实 runner / mock / 回放均可）。
import { configId, type AgentConfig } from '@meta-tuning/action-space'
import { DEFAULT_WEIGHTS, minMaxNormalizer, reward, type MetricMeans, type RewardWeights } from './index.js'

/** 单集指标（runner 的 EpisodeRecord 可直接映射到此）。 */
export interface EpisodeMetrics {
  success: boolean
  tool_accuracy: number
  steps: number
  /** 归一前成本（如 tokens 或元；同 cohort 内 min-max）。 */
  cost: number
}

/** 单集执行器：搜索器不关心底层实现。 */
export type EpisodeRunner = (config: AgentConfig, taskId: string, seed: number) => Promise<EpisodeMetrics>

export interface SearchTask {
  id: string
}

/** 一轮：在当前幸存者上用 tasks×seeds 评估，轮末按分保留 keep 个。 */
export interface HalvingRound {
  keep: number
  tasks: SearchTask[]
  seeds: number[]
}

export interface HalvingSpec {
  baseId: string
  configs: AgentConfig[]
  rounds: HalvingRound[]
  /** 淘汰裕量（方案 §6.2：5pp）。与第 keep 名的得分差 < margin 者并列保留。 */
  margin?: number
  /** Keep rounds within a fixed episode plan, including when scores tie. */
  capAtKeep?: boolean
  weights?: RewardWeights
  runEpisode: EpisodeRunner
}

export interface RoundLogEntry {
  round: number
  evaluated: string[]
  scores: Record<string, number>
  kept: string[]
  episodes: number
}

export interface HalvingOutcome {
  base_id: string
  best: AgentConfig
  best_config_id: string
  /** 每个配置「最后一次被评估轮次」的 cohort 内得分；跨轮归一化基准不同，不可直接横向比较。 */
  scores: Record<string, number>
  /** scores 各项的来源轮次（配合 roundLog[r].scores 可精确复算，避免跨轮误读）。 */
  score_round: Record<string, number>
  survivors: string[]
  roundLog: RoundLogEntry[]
  episodes: number
}

const mean = (xs: number[]): number => (xs.length === 0 ? 0 : xs.reduce((s, x) => s + x, 0) / xs.length)

/** 对一组已评估 episode 聚合出 cohort 内归一化的奖励分。 */
function cohortScore(episodes: Map<string, EpisodeMetrics[]>, weights: RewardWeights): Record<string, number> {
  const all = [...episodes.values()].flat()
  const normSteps = minMaxNormalizer(all.map((e) => e.steps))
  const normCost = minMaxNormalizer(all.map((e) => e.cost))
  const scores: Record<string, number> = {}
  for (const [cid, eps] of episodes) {
    // 未被采样的配置没有观测值，不能按 0 分参与择优（否则零观测反而可能胜过负分配置）。
    if (eps.length === 0) continue
    const m: MetricMeans = {
      success_rate: mean(eps.map((e) => (e.success ? 1 : 0))),
      tool_accuracy: mean(eps.map((e) => e.tool_accuracy)),
      norm_steps: mean(eps.map((e) => normSteps(e.steps))),
      norm_cost: mean(eps.map((e) => normCost(e.cost))),
    }
    scores[cid] = reward(m, weights)
  }
  return scores
}

/** 幸存者选择：按分取前 keep，分差 < margin 的并列一并保留。 */
function selectSurvivors(scores: Record<string, number>, keep: number, margin: number, capAtKeep: boolean): string[] {
  const ranked = Object.entries(scores).sort(([cidA, a], [cidB, b]) => b - a || cidA.localeCompare(cidB))
  if (capAtKeep) return ranked.slice(0, keep).map(([cid]) => cid)
  const kept: string[] = []
  const cutoffIndex = Math.min(keep, ranked.length) - 1
  const cutoff = ranked[cutoffIndex]?.[1] ?? -Infinity
  for (const [cid, score] of ranked) {
    if (kept.length < keep || score >= cutoff - margin) kept.push(cid)
  }
  return kept
}

export interface ReviewableEpisode {
  id: string
  configId: string
  metrics: EpisodeMetrics
  /** Evidence available before independent review. Omit when there is no concrete dispute. */
  dispute?: string
}

export function rankFixedCohort(
  episodes: readonly ReviewableEpisode[],
  keep: number,
  weights: RewardWeights = DEFAULT_WEIGHTS,
) {
  if (!Number.isInteger(keep) || keep < 1) throw new Error('keep must be a positive integer')
  const cohort = new Map<string, EpisodeMetrics[]>()
  for (const { configId, metrics } of episodes) {
    const group = cohort.get(configId) ?? []
    group.push(metrics)
    cohort.set(configId, group)
  }
  const scores = cohortScore(cohort, weights)
  return { scores, kept: selectSurvivors(scores, keep, 0, true) }
}

/** Compare one hypothetical success flip at a time against the actual fixed-cutoff rule. */
export function findPivotalReviews(
  episodes: readonly ReviewableEpisode[],
  keep: number,
  weights: RewardWeights = DEFAULT_WEIGHTS,
) {
  if (!Number.isInteger(keep) || keep < 1) throw new Error('keep must be a positive integer')
  const cohort = new Map<string, EpisodeMetrics[]>()
  const disputed: Array<{ episode: ReviewableEpisode; index: number }> = []
  const ids = new Set<string>()
  for (const episode of episodes) {
    if (ids.has(episode.id)) throw new Error(`Duplicate episode ID: ${episode.id}`)
    ids.add(episode.id)
    const group = cohort.get(episode.configId) ?? []
    if (episode.dispute?.trim()) disputed.push({ episode, index: group.length })
    group.push(episode.metrics)
    cohort.set(episode.configId, group)
  }

  const scores = cohortScore(cohort, weights)
  const kept = selectSurvivors(scores, keep, 0, true)
  if (kept.length === cohort.size) return []
  const cutoff = scores[kept[kept.length - 1]]
  return disputed.flatMap(({ episode, index }) => {
    const modified = new Map(cohort)
    const group = [...cohort.get(episode.configId)!]
    group[index] = { ...episode.metrics, success: !episode.metrics.success }
    modified.set(episode.configId, group)
    const rescored = selectSurvivors(cohortScore(modified, weights), keep, 0, true)
    const added = rescored.filter((cid) => !kept.includes(cid))
    if (added.length === 0) return []
    return [{
      episodeId: episode.id,
      configId: episode.configId,
      distanceToCutoff: Math.abs(scores[episode.configId] - cutoff),
      added,
      dropped: kept.filter((cid) => !rescored.includes(cid)),
    }]
  }).sort((left, right) =>
    left.distanceToCutoff - right.distanceToCutoff || left.episodeId.localeCompare(right.episodeId),
  )
}

/** 末轮冠军：确定性平局打破（分数降序，同分取字典序较小者）。 */
function champion(scores: Record<string, number>): string {
  return [...Object.entries(scores)].sort(([cidA, scoreA], [cidB, scoreB]) => scoreB - scoreA || cidA.localeCompare(cidB))[0][0]
}

export async function successiveHalving(spec: HalvingSpec): Promise<HalvingOutcome> {
  const margin = spec.margin ?? 0.05
  const weights = spec.weights ?? DEFAULT_WEIGHTS
  if (spec.configs.length === 0) throw new Error('configs empty')
  if (spec.rounds.length === 0) throw new Error('rounds empty')
  const byId = new Map(spec.configs.map((c) => [configId(c), c] as const))
  let survivors = [...byId.keys()]
  const roundLog: RoundLogEntry[] = []
  let episodes = 0
  const totalScores: Record<string, number> = {}
  const scoreRound: Record<string, number> = {}

  for (let r = 0; r < spec.rounds.length; r++) {
    const round = spec.rounds[r]
    if (round.keep <= 0) throw new Error(`round ${r}: keep must be positive`)
    const evaluated = new Map<string, EpisodeMetrics[]>()
    for (const cid of survivors) {
      const config = byId.get(cid)
      if (config === undefined) throw new Error(`survivor ${cid} not in configs`)
      const eps: EpisodeMetrics[] = []
      for (const task of round.tasks) {
        for (const seed of round.seeds) {
          eps.push(await spec.runEpisode(config, task.id, seed))
          episodes += 1
        }
      }
      evaluated.set(cid, eps)
    }
    const scores = cohortScore(evaluated, weights)
    for (const [cid, s] of Object.entries(scores)) { totalScores[cid] = s; scoreRound[cid] = r }
    // 末轮仅在多轮赛制下取唯一冠军（确定性平局打破）；单轮搜索按 keep+margin 正常保留。
    const isFinal = r === spec.rounds.length - 1
    const kept = isFinal && spec.rounds.length > 1
      ? [champion(scores)] // 末轮冠军：确定性平局打破（分数字典序）
      : selectSurvivors(scores, round.keep, margin, spec.capAtKeep ?? false)
    survivors = survivors.filter((cid) => kept.includes(cid))
    roundLog.push({ round: r, evaluated: [...evaluated.keys()], scores, kept: survivors, episodes: round.tasks.length * round.seeds.length * evaluated.size })
  }

  const bestCid = [...survivors].sort((a, b) => (totalScores[b] ?? 0) - (totalScores[a] ?? 0) || a.localeCompare(b))[0]
  return {
    base_id: spec.baseId,
    best: byId.get(bestCid) as AgentConfig,
    best_config_id: bestCid,
    scores: totalScores,
    score_round: scoreRound,
    survivors,
    roundLog,
    episodes,
  }
}

/** 可注入种子的确定性 PRNG（mulberry32），随机对照与测试共用。 */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export interface RandomOutcome {
  base_id: string
  best: AgentConfig
  best_config_id: string
  /** 仅含实际被采样配置的得分；未被采样者不参与择优。 */
  scores: Record<string, number>
  /** 本轮预算内一次都没被采样到的配置（透明留痕，供审计报告）。 */
  unevaluated: string[]
  episodes: number
  /** 每配置实际获得的 episode 数（等预算下的采样记账）。 */
  samples: Record<string, number>
}

/**
 * 等预算随机对照（方案 §6.4 基线 4）：用与 halving 相同的总 episode 预算，
 * 均匀随机采样配置跑完预算，按同一奖励函数择优。
 */
export async function equalBudgetRandom(spec: Omit<HalvingSpec, 'rounds' | 'margin'> & {
  budget: number
  tasks: SearchTask[]
  seeds: number[]
  rng?: () => number
}): Promise<RandomOutcome> {
  const weights = spec.weights ?? { success: 0.6, toolAccuracy: 0.2, steps: 0.1, cost: 0.1 }
  if (spec.configs.length === 0) throw new Error('configs empty')
  const rng = spec.rng ?? mulberry32(0)
  const byId = new Map(spec.configs.map((c) => [configId(c), c] as const))
  const cids = [...byId.keys()]
  const episodes = new Map<string, EpisodeMetrics[]>()
  const samples: Record<string, number> = {}
  for (const cid of cids) { episodes.set(cid, []); samples[cid] = 0 }
  for (let i = 0; i < spec.budget; i++) {
    const cid = cids[Math.floor(rng() * cids.length) % cids.length]
    const task = spec.tasks[Math.floor(rng() * spec.tasks.length) % spec.tasks.length]
    const seed = spec.seeds[Math.floor(rng() * spec.seeds.length) % spec.seeds.length]
    episodes.get(cid)!.push(await spec.runEpisode(byId.get(cid) as AgentConfig, task.id, seed))
    samples[cid] += 1
  }
  // 只让「有观测值」的配置参与评分：未采样配置若按 0 分计入，
  // 在全体观测为负分时会凭空成为冠军，使等预算对照失真。
  const evaluated = new Map([...episodes].filter(([, eps]) => eps.length > 0))
  const scores = cohortScore(evaluated, weights)
  const sampledCids = [...evaluated.keys()]
  // 零预算的退化情形：无观测可比，按字典序取首个并显式标注 unevaluated。
  const bestCid = sampledCids.length === 0
    ? [...cids].sort((a, b) => a.localeCompare(b))[0]
    : [...sampledCids].sort((a, b) => (scores[b] ?? 0) - (scores[a] ?? 0) || a.localeCompare(b))[0]
  return {
    base_id: spec.baseId,
    best: byId.get(bestCid) as AgentConfig,
    best_config_id: bestCid,
    scores,
    unevaluated: cids.filter((cid) => !evaluated.has(cid)),
    episodes: spec.budget,
    samples,
  }
}
