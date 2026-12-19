/** Fixed-panel acquisition. No data-dependent selection, candidate search or remote actions. */
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
import type { EpisodeRecord } from '../../packages/runner/src/index.js'
import { execute, type Problem } from './environment.js'

type Manifest = {
  version: string; seed: number; judge: string; models: Record<string, string>
  styles: Record<string, string>; prefix: string; rubric: string; tasks: Problem[]
}
type Coord = { task: Problem; base: string; style: string; trial: number; key: string }
type Output = {
  text: string; model: string; prompt: number; completion: number; ms: number; finish: string
  idHash: string; time: string; requestHash: string; responseHash: string; cached: number | null
}
type Result = EpisodeRecord & {
  uid: string; proxy: boolean | null; trial: number; judge_tokens: number; agent: Output | null
  judge: Output | null; issues: string[]; replacements: number; marker: string
}
const hash = (s: string) => createHash('sha256').update(s).digest('hex')
const body = (path: string) => readFileSync(path,'utf8').replace(/\r\n/g,'\n')
const source = 'docs/next/tasks.json'
const expected = '49cf5aabbbce687784d1b1afb98aca72673b20a881639379d3554dec0cb7edd9'
const taskText = body(source).trim()
if (hash(taskText) !== expected) throw new Error('Task manifest mismatch')
const data: Manifest = JSON.parse(taskText)
const parts = ['smoke','cal','comparison','evaluation']
const stage = process.argv[2]
const live = process.argv[3] === '--acquire'
if (!parts.includes(stage) || (!live && process.argv[3] !== '--check')) throw new Error('Use a named split and --check or --acquire')
const destination = 'experiments/2026-12-19-r2-' + stage
const snapshot = destination + '/config.snapshot.json'
const store = destination + '/traces'
const report = destination + '/report.json'
const episodes = destination + '/episodes.jsonl'
const journal = store + '/meter.jsonl'
const secret = process.env.SILICONFLOW_API_KEY
const api = 'https://api.siliconflow.cn/v1/chat/completions'
const git = (...args: string[]) => execFileSync('git', args, { encoding:'utf8' }).trim()
const sourceFiles = [source, 'analysis/next/collect.ts', 'analysis/next/tasks.py', 'analysis/next/environment.ts','docs/next/replication-plan.md']
const code = Object.fromEntries(sourceFiles.map(p => [p,hash(body(p))]))
const choices = Object.keys(data.styles)
const order = Array.from(new Set(data.tasks.filter(t => t.split === stage).map(t => t.block))).sort((a,b) => a-b)
const queue: Coord[] = []
for (const block of order) {
  const unit: Coord[] = []
  for (const task of data.tasks.filter(t => t.split === stage && t.block === block)) {
    for (const base in data.models) for (const style of choices) for (const trial of stage === 'evaluation' ? [0] : [0,1]) {
      const key = [task.id,base,style,trial].join('__')
      unit.push({task, base, style, trial, key})
    }
  }
  const priority = (c: Coord) => hash(data.seed + '|' + c.key)
  queue.push(...unit.sort((a,b) => priority(a) < priority(b) ? -1 : 1))
}
const ids = new Set(queue.map(x => x.key))
if (!ids.size || ids.size !== queue.length) throw new Error('Repeated coordinates')
const settings = {
  version:data.version, phase:stage, seed:data.seed, commit:git('rev-parse','HEAD'), code,
  dsh_commit:null, model:data.models, judge:data.judge, styles:data.styles, provider:api,
  n_planned:queue.length, sequence:hash(JSON.stringify([...ids])), task_sha256:expected,
  max_steps:1, agent:{temperature:0.7,max_tokens:256}, judge_parameters:{temperature:0,max_tokens:8},
  enable_thinking:false, timeout_ms:60000, retry_attempts:2, replacements:1,
  seed_role:'order and task generation only, not provider RNG', cost:'observed tokens and latency only; CNY unknown'
}
function atomic(path: string, value: unknown) {
  writeFileSync(path+'.tmp', JSON.stringify(value,null,2)+'\n')
  renameSync(path+'.tmp',path)
}
const now = () => new Date().toISOString()
if (!live) {
  for (const t of data.tasks) {
    if (!execute(t,JSON.stringify(t.witness)).success) throw new Error('Invalid witness: '+t.id)
  }
  console.log(JSON.stringify({mode:'offline',stage,n:queue.length,first:queue[0].key,sequence:settings.sequence}))
  process.exit(0)
}
if (!secret || !secret.trim()) throw new Error('Provider credential missing')
if (git('status','--porcelain','--',...sourceFiles)) throw new Error('Commit the capture sources first')
mkdirSync(store,{recursive:true})
if (!existsSync(snapshot)) {
  writeFileSync(snapshot, JSON.stringify(settings,null,2)+'\n',{flag:'wx'})
}
const locked = JSON.parse(body(snapshot))
if (JSON.stringify(locked) !== JSON.stringify({...settings,commit:locked.commit})) throw new Error('Frozen inputs differ')
const result = new Map<string,Result>()
if (existsSync(episodes)) {
  for (const line of body(episodes).split('\n').filter(Boolean)) {
    const row: Result = JSON.parse(line)
    if (!ids.has(row.uid) || result.has(row.uid)) throw new Error('Unexpected coordinate')
    result.set(row.uid,row)
  }
}
const attempts = new Map<string,number>()
const prior = new Map<string,Output>()
let tokenIn = 0, tokenOut = 0, ok = 0, errors = 0, issued = 0
function readEvent(r: any) {
  if (r.kind === 'request') {
    issued++
    if (!ids.has(r.key) || (attempts.get(r.action) ?? 0)+1 !== r.index) throw new Error('Corrupt request journal')
    attempts.set(r.action,r.index)
  }
  if (r.kind === 'response') {
    ok++
    tokenIn += r.output.prompt
    tokenOut += r.output.completion
    if (r.valid) prior.set(r.action,r.output)
  }
  if (r.kind === 'error' || (r.kind==='response' && !r.valid)) errors++
}
function record(r: object) {
  appendFileSync(journal, JSON.stringify(r)+'\n')
  readEvent(r)
}
if (existsSync(journal)) {
  for (const line of body(journal).split('\n').filter(Boolean)) readEvent(JSON.parse(line))
}
const parse = (s: string) => /^[YN]$/.test(s.trim().toUpperCase()) ? s.trim().toUpperCase()==='Y' : null
let stop = '', cooldown = 0, consecutiveErrors = 0
const modelTimer = new Map<string,number>()
const submit = async (c: Coord, phase: 'agent' | 'judge', plan?: Output): Promise<Output | null> => {
  const action = c.key+'/'+phase
  const agent = phase === 'agent'
  const model = agent ? data.models[c.base] : data.judge
  const payload = JSON.stringify({model, messages:[
    {role:'system',content:agent ? data.prefix + data.styles[c.style] : data.rubric},
    {role:'user',content:agent ? c.task.instruction : JSON.stringify({task:c.task.instruction,submission:plan!.text})}
  ], stream:false,enable_thinking:false,...(agent ? settings.agent : settings.judge_parameters)})
  const requestHash = hash(payload)
  const existing = prior.get(action)
  if (existing) {
    if (existing.requestHash !== requestHash) throw new Error('Resume payload differs')
    return existing
  }
  while ((attempts.get(action) ?? 0) < 4 && !stop) {
    const index = (attempts.get(action) ?? 0)+1
    if (index > 1) await wait([0,0,1500,5000,15000][index])
    while (!stop) {
      const delay = Math.max(cooldown,modelTimer.get(model) ?? 0)-Date.now()
      if (delay<=0) break
      await wait(delay)
    }
    if (stop) break
    modelTimer.set(model,Date.now()+440)
    const time = now()
    const start = Date.now()
    const meta = {action,index,key:c.key,model,requestHash}
    record({kind:'request',...meta,time,phase,replacement:index===4})
    let status=0, providerId:string|null=null, response:any=null, issue=''
    let responseHash = ''
    try {
      const reply = await fetch(api,{method:'POST',body:payload, redirect:'error',
        headers:{'Content-Type':'application/json',Authorization:'Bearer '+secret},signal:AbortSignal.timeout(settings.timeout_ms)})
      status=reply.status
      providerId = reply.headers.get('x-siliconcloud-trace-id') ?? reply.headers.get('x-request-id')
      const wire=await reply.text()
      responseHash=hash(wire)
      if (!reply.ok) {
        issue = 'HTTP_'+status
        if (status===429) cooldown=Math.max(cooldown,Date.now()+Math.max(20000,(Number(reply.headers.get('retry-after'))||0)*1000))
        if (status!==429 && status!==408 && status<500) stop=issue
      }
      else {
        response=JSON.parse(wire)
      }
    }
    catch (err) {
      issue = (err as Error).name === 'TimeoutError' ? 'timeout' : 'transport'
    }
    const ms = Date.now()-start
    const text = response?.choices?.[0]?.message?.content
    const usage = response?.usage
    if (!issue && (typeof text !== 'string' || !Number.isSafeInteger(usage?.prompt_tokens) ||
        !Number.isSafeInteger(usage?.completion_tokens) || typeof response?.model!=='string')) issue='missing_envelope'
    if (issue) {
      record({kind:'error',...meta,providerId,status,issue,ms,time:now(),responseHash})
      if (++consecutiveErrors>=10) stop='repeated_infra_'+issue
      continue
    }
    consecutiveErrors=0
    const valid = agent || parse(text)!==null
    const id=providerId ?? response.id ?? null
    const output: Output = {
      model:response.model,text,ms,time,requestHash,responseHash,
      prompt:usage.prompt_tokens, completion:usage.completion_tokens,
      cached:usage.prompt_cache_hit_tokens ?? usage.prompt_tokens_details?.cached_tokens ?? null,
      finish:response.choices[0].finish_reason, idHash:id ? hash(id) : '',
    }
    record({kind:'response',...meta,providerId:id,responseId:response.id,valid,output,usage,time:now()})
    if (valid) return output
  }
  return null
}
function summarize(state:string) {
  const arr = [...result.values()]
  const count = (match:(r:Result)=>boolean) => arr.filter(match).length
  const data = {state,commit:locked.commit,seed:locked.seed,phase:stage,as_of:now(),planned:queue.length,
    saved:arr.length,infra:count(r=>r.success==='infra_error'),
    missing_judge:count(r=>r.proxy===null && !!r.agent && stage!=='evaluation'),
    invalid_attempts:errors, launched:issued,responses:ok,input_tokens:tokenIn,output_tokens:tokenOut,
    provider_versions:[...new Set(arr.flatMap(r=>[r.agent?.model,r.judge?.model]).filter(Boolean))],
    actual_cny:null, stop:stop||null}
  atomic(report,data)
  console.log(JSON.stringify(data))
}
const remaining = queue.filter(c=>!result.has(c.key))
let next = 0
async function worker() {
  while (!stop && next<remaining.length) {
    const c = remaining[next++]
    const agent = await submit(c,'agent')
    if (stop && !agent) return
    const judge = agent && stage!=='evaluation' ? await submit(c,'judge',agent) : null
    if (stop && !judge && stage!=='evaluation') return
    const out = agent ? execute(c.task,agent.text) : null
    const issues = []
    if (!agent) issues.push('agent_infra')
    else if (!judge && stage!=='evaluation') issues.push('judge_unavailable')
    if (agent?.finish==='length') issues.push('agent_truncation')
    if (judge?.finish==='length') issues.push('judge_truncation')
    const row: Result = {
      uid:c.key,task_id:c.task.id,base:c.base,config_id:c.style,trial:c.trial,seed:data.seed,
      success:out?.success ?? 'infra_error',steps:agent?1:0,tool_calls:out?.actions ?? 0,
      tool_errors:out && !out.success && out.reason!=='target'?1:0,
      prompt_tokens:agent?.prompt ?? 0,completion_tokens:agent?.completion ?? 0,latency_ms:agent?.ms ?? 0,
      failure_reason:out ? out.reason : 'agent_infra',trace_path:'traces/meter.jsonl',final_answer:agent?.text??null,
      proxy:judge ? parse(judge.text) : null,judge_tokens:(judge?.prompt ?? 0)+(judge?.completion ?? 0),
      agent, judge,issues,replacements:['agent','judge'].filter(role=>attempts.get(c.key+'/'+role)===4).length,
      marker:'fixed_panel',
    }
    appendFileSync(episodes,JSON.stringify(row)+'\n')
    result.set(c.key,row)
    if (result.size % 96 === 0) summarize('collecting')
  }
}
const lock=store+'/active.json'
writeFileSync(lock,JSON.stringify({pid:process.pid,time:now()}),{flag:'wx'})
const {unlinkSync} = await import('node:fs')
try {
  record({kind:'start',time:now(),commit:settings.commit,process:process.pid,resuming:result.size})
  summarize('collecting')
  const exits=await Promise.allSettled(Array.from({length:6},()=>worker().catch(e=>{stop='integrity_error';throw e})))
  const done = result.size === queue.length && !stop
  summarize(done?'finished':'paused')
  if (exits.some(r=>r.status==='rejected')) throw new Error('Acquisition journal failed. Check state before restarting.')
  if (!done) process.exitCode=2
}
finally {
  unlinkSync(lock)
}
