import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { parseEnv } from 'node:util'
import { priceUsage } from '../packages/search/src/metered-request.ts'

interface CostInput {
  role: string
  model: string
  attempts: number
  input_token_ceiling: number
  output_token_ceiling: number
  input_cny_micros_per_million: number
  output_cny_micros_per_million: number
  rate_basis: string
}

interface Pilot {
  status: string
  tau2_commit: string
  development_task_ids: string[]
  language_task_ids: string[]
  seed_pair: number[]
  max_agent_attempts_per_episode: number
  max_user_attempts_per_episode: number
  budget_cap_cny_micros: number
  luna: { model: string; mode: string; roles: string[] }
  cost_inputs: CostInput[]
}

const splitSource = readFileSync(new URL('../configs/retail-calibration-split.json', import.meta.url), 'utf8').replace(/\r\n/g, '\n')
const planSource = readFileSync(new URL('../configs/retail-calibration-pilot.json', import.meta.url), 'utf8').replace(/\r\n/g, '\n')
const split = JSON.parse(splitSource) as {
  tau2_commit: string; development: Array<{ task_id: string }>
}
const plan = JSON.parse(planSource) as Pilot
const dev = new Set(split.development.map(({ task_id }) => task_id))
if (plan.status !== 'draft' || plan.tau2_commit !== split.tau2_commit
    || plan.development_task_ids.some((id) => !dev.has(id))) {
  throw new Error('Candidate quote requires a draft referencing only the pinned development tasks')
}
if (plan.seed_pair.length !== 2 || new Set(plan.seed_pair).size !== 2
    || plan.seed_pair.some((seed) => !Number.isSafeInteger(seed))
    || !Number.isSafeInteger(plan.budget_cap_cny_micros) || plan.budget_cap_cny_micros <= 0) {
  throw new Error('Candidate quote requires a seed pair and a positive integer monetary cap')
}
const trialsPerBase = plan.development_task_ids.length * plan.seed_pair.length
const roleAttempts = new Map([
  ['deepseek_agent', trialsPerBase * plan.max_agent_attempts_per_episode],
  ['qwen_agent', trialsPerBase * plan.max_agent_attempts_per_episode],
])
const lunaAttempts = {
  user_simulator: 2 * trialsPerBase * plan.max_user_attempts_per_episode,
  language_judge: 2 * plan.language_task_ids.length * plan.seed_pair.length,
}
if (plan.luna.model !== 'gpt-6-luna' || plan.luna.mode !== 'fresh_codex_subagent_per_inference'
    || plan.luna.roles.length !== 2 || !Object.keys(lunaAttempts).every((role) => plan.luna.roles.includes(role))
    || Object.values(lunaAttempts).some((count) => !Number.isSafeInteger(count) || count <= 0)) {
  throw new Error('Invalid Luna subagent plan')
}
if (trialsPerBase === 0 || new Set(plan.development_task_ids).size !== plan.development_task_ids.length
    || new Set(plan.language_task_ids).size !== plan.language_task_ids.length
    || plan.language_task_ids.some((id) => !plan.development_task_ids.includes(id))
    || plan.cost_inputs.length !== roleAttempts.size
    || new Set(plan.cost_inputs.map(({ role }) => role)).size !== roleAttempts.size) {
  throw new Error('Invalid or duplicate planned coordinates and roles')
}
const breakdown = plan.cost_inputs.map((item) => {
  if (!Number.isSafeInteger(item.attempts) || item.attempts < 0 || roleAttempts.get(item.role) !== item.attempts) {
    throw new Error(`Attempt count does not follow the candidate plan: ${item.role}`)
  }
  const max = priceUsage({
    tariffId: item.rate_basis, input: item.input_cny_micros_per_million,
    cachedInput: item.input_cny_micros_per_million, output: item.output_cny_micros_per_million,
  }, {
    inputTokens: item.input_token_ceiling, cachedInputTokens: 0, outputTokens: item.output_token_ceiling,
  })
  const maxRoleCost = max * item.attempts
  if (!Number.isSafeInteger(maxRoleCost)) throw new Error('Unsafe total role cost')
  return { ...item, per_attempt_cny_micros: max, role_cny_micros: maxRoleCost }
})
const total = breakdown.reduce((sum, item) => sum + item.role_cny_micros, 0)
if (!Number.isSafeInteger(total)) throw new Error('Unsafe candidate quote total')

function preflight(checkout: string) {
  const envPath = new URL('../.env', import.meta.url)
  const fileEnv = existsSync(envPath) ? parseEnv(readFileSync(envPath, 'utf8').replace(/^\uFEFF/, '')) : {}
  const credentials = Object.fromEntries(
    ['DEEPSEEK_API_KEY', 'SILICONFLOW_API_KEY'].map((name) => [
      name, Boolean((process.env[name] ?? fileEnv[name])?.trim()),
    ]),
  )
  const checkoutCommit = execFileSync('git', ['-C', checkout, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim()
  const checkoutStatus = execFileSync('git', ['-C', checkout, 'status', '--porcelain', '--', 'src', 'data'],
    { encoding: 'utf8' }).trim()
  const hash = (source: string) => createHash('sha256').update(source).digest('hex')
  const worklist = ['deepseek_agent', 'qwen_agent'].flatMap((role) =>
    plan.development_task_ids.flatMap((task) => plan.seed_pair.map((seed) => ({
      role, task_id: task, seed,
      language_judge_if_db_passes: plan.language_task_ids.includes(task),
    }))))
  return {
    checkout_commit: checkoutCommit,
    checkout_matches_pinned_code_and_data: checkoutCommit === plan.tau2_commit && checkoutStatus === '',
    credential_present_locally: credentials,
    plan_sha256_lf: hash(planSource),
    split_sha256_lf: hash(splitSource),
    worklist,
    launch_ready: false,
    requires: [
      'Verified real-model access and hard input/output token bounds',
      'Verified DeepSeek and Qwen account tariffs',
      'Luna prompt, logging and abstention rehearsal',
    ],
  }
}

const args = process.argv.slice(2)
if (args.length !== 0 && (args[0] !== '--preflight' || args.length !== 2)) {
  throw new Error('Usage: quote-retail-pilot.ts [--preflight <pinned tau2 checkout>]')
}
console.log(JSON.stringify({
  status: 'scenario_only',
  account_verified: false,
  development_task_ids: plan.development_task_ids,
  seed_pair: plan.seed_pair,
  trajectories: 2 * trialsPerBase,
  breakdown,
  budget_cap_cny_micros: plan.budget_cap_cny_micros,
  scenario_cost_cny_micros: total,
  unallocated_cny_micros: plan.budget_cap_cny_micros - total,
  luna: { ...plan.luna, max_invocations: lunaAttempts, included_in_provider_quote: false },
  ...(args.length === 2 ? { local_preflight: preflight(args[1]) } : {}),
}, null, 2))
