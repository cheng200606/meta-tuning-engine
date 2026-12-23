/** R3 paired, fixed-panel acquisition. R2 capture source is kept immutable. No data-dependent selection, candidate search or remote actions. */
import { execFileSync } from 'node:child_process'
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { setTimeout as wait } from 'node:timers/promises'
import type { EpisodeRecord } from '../../packages/runner/src/index.js'
import { execute } from './environment.js'
import { hash, makePayload, makeQueue, params, Pacer, verifySketch, type Coord, type Manifest } from './paired-design.js'

type Output = {
  text: string; model: string; prompt: number; completion: number; ms: number; finish: string
  idHash: string; time: string; requestHash: string; responseHash: string; cached: number | null
}
type Result = EpisodeRecord & {
  uid: string; arm: string; proxy: boolean | null; trial: number; judge_tokens: number; agent: Output | null
  judge: Output | null; issues: string[]; replacements: number; marker: string
}
const body = (path: string) => readFileSync(path,'utf8').replace(/\r\n/g,'\n')
const source = 'docs/next/paired-tasks.json'
const expected = 'bfdcc30b695057848a4a9388b9ee08c2251d1cbc9e1416b25f9d3808f70c4b11'
const taskText = body(source).trim()
if (hash(taskText) !== expected) throw new Error('Task manifest mismatch')
const data: Manifest = JSON.parse(taskText)
const parts = ['smoke','cal','comparison','evaluation']
const stage = process.argv[2]
const live = process.argv[3] === '--acquire'
if (!parts.includes(stage) || (!live && process.argv[3] !== '--check')) throw new Error('Use a named split and --check or --acquire')
const destination = 'experiments/2026-12-23-r3-' + stage
const snapshot = destination + '/config.snapshot.json'
const store = destination + '/traces'
const report = destination + '/report.json'
const episodes = destination + '/episodes.jsonl'
const journal = store + '/meter.jsonl'
const secret = process.env.SILICONFLOW_API_KEY
const api = 'https://api.siliconflow.cn/v1/chat/completions'
const git = (...args: string[]) => execFileSync('git', args, { encoding:'utf8' }).trim()
const sourceFiles = [source, 'analysis/next/paired-collect.ts', 'analysis/next/paired-design.ts',
  'analysis/next/tasks.py', 'analysis/next/paired_tasks.py', 'analysis/next/environment.ts',
  'analysis/next/independent.py', 'docs/next/paired-plan.md', 'docs/next/decision-plan.md',
  'docs/next/certificate-plan.md', 'analysis/next/decision.py', 'analysis/next/screen.py']
const code = Object.fromEntries(sourceFiles.map(p => [p,hash(body(p))]))
const queue = makeQueue(data,stage)
const ids = new Set(queue.map(x => x.key))
if (!ids.size || ids.size !== queue.length) throw new Error('Repeated coordinates')
const settings = {
  version:data.version, phase:stage, seed:data.seed, commit:git('rev-parse','HEAD'), code,
  dsh_commit:null, model:data.models, judge:data.judge, styles:data.styles, provider:api,
  n_planned:queue.length, sequence:hash(JSON.stringify([...ids])), task_sha256:expected,
  max_steps:1, ...params, conditions:data.conditions[stage],
  pacing:{judge_ms:900, agent_ms:480, backoff_ms:20000, workers:6},
  enable_thinking:false, timeout_ms:60000, retry_attempts:2, replacements:1,
  seed_role:'order and task generation only, not provider RNG', cost:'observed tokens and latency only; CNY unknown'
}
function atomic(path: string, value: unknown) {
  writeFileSync(path+'.tmp', JSON.stringify(value,null,2)+'\n')
  renameSync(path+'.tmp',path)
}
const now = () => new Date().toISOString()
if (!live) {
  const fills = data.tasks.map(verifySketch)
  console.log(JSON.stringify({mode:'offline',stage,n:queue.length,first:queue[0].key,sequence:settings.sequence,
    tasks:fills.length,fills:fills.reduce((n,r)=>n+r.total,0),valid:fills.reduce((n,r)=>n+r.valid,0)}))
  process.exit(0)
}
if (!secret || !secret.trim()) throw new Error('Provider credential missing')
if (git('status','--porcelain','--',...sourceFiles)) throw new Error('Commit the capture sources first')
if (stage === 'evaluation') {
  const lockPath = 'docs/next/paired-results/choices.lock.json'
  if (!existsSync(lockPath) || git('status','--porcelain','--',lockPath)) throw new Error('Commit choices first')
  const lock = JSON.parse(body(lockPath))
  if (lock.task_sha256 !== expected || !Object.keys(lock.files).length) throw new Error('Choice lock mismatch')
  for (const [file,digest] of Object.entries(lock.files)) {
    if (hash(body(file)) !== digest || git('status','--porcelain','--',file)) throw new Error('Choice inputs changed')
  }
}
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
let tokenIn = 0, tokenOut = 0, ok = 0, errors = 0, issued = 0, previousCooldown = 0
const pending = new Map<string,{action:string,index:number,key:string,model:string,requestHash:string,time:string}>()
function readEvent(r: any) {
  if (r.kind === 'request') {
    issued++
    if (prior.has(r.action) || pending.has(r.action) || !ids.has(r.key) ||
        (attempts.get(r.action) ?? 0)+1 !== r.index || r.index>4) throw new Error('Corrupt request journal')
    pending.set(r.action,r)
    attempts.set(r.action,r.index)
  }
  if (r.kind === 'response' || r.kind === 'error') {
    const req=pending.get(r.action)
    if (!req || req.index!==r.index || req.requestHash!==r.requestHash) throw new Error('Attempt mismatch')
    pending.delete(r.action)
  }
  if (r.kind === 'response') {
    if (hash(r.wire)!==r.output.responseHash) throw new Error('Stored response mismatch')
    ok++
    tokenIn += r.output.prompt
    tokenOut += r.output.completion
    if (r.valid) prior.set(r.action,r.output)
  }
  if (r.kind === 'error' || (r.kind==='response' && !r.valid)) errors++
  if (r.kind==='error' && r.resumeAt) previousCooldown = Math.max(previousCooldown,r.resumeAt)
}
function record(r: object) {
  appendFileSync(journal, JSON.stringify(r)+'\n')
  readEvent(r)
}
if (existsSync(journal)) {
  const { createReadStream } = await import('node:fs')
  const { createInterface } = await import('node:readline')
  for await (const line of createInterface({input:createReadStream(journal),crlfDelay:Infinity})) {
    readEvent(JSON.parse(line))
  }
}
for (const row of result.values()) {
  for (const phase of ['agent','judge'] as const) {
    const action=row.uid+'/'+phase
    if (phase==='judge' && (stage==='evaluation' || !row.agent)) continue
    if (row[phase] ? JSON.stringify(prior.get(action))!==JSON.stringify(row[phase]) :
        attempts.get(action)!==4 || prior.has(action) || pending.has(action)) {
      throw new Error('Inconsistent public and private capture')
    }
  }
}
const parse = (s: string) => /^[YN]$/.test(s.trim().toUpperCase()) ? s.trim().toUpperCase()==='Y' : null
let stop = '', consecutiveErrors = 0
const pacer = new Pacer(data.judge)
const submit = async (c: Coord, phase: 'agent' | 'judge', plan?: Output): Promise<Output | null> => {
  const action = c.key+'/'+phase
  const agent = phase === 'agent'
  const {model,payload,requestHash} = makePayload(data,c,phase,plan?.text)
  const existing = prior.get(action)
  if (existing) {
    if (existing.requestHash !== requestHash) throw new Error('Resume payload differs')
    return existing
  }
  while ((attempts.get(action) ?? 0) < 4 && !stop) {
    const index = (attempts.get(action) ?? 0)+1
    if (index > 1) await wait([0,0,1500,5000,15000][index])
    while (!stop) {
      const delay = pacer.reserve(model,Date.now())
      if (delay<=0) break
      await wait(Math.min(delay,60000))
    }
    if (stop) break
    const time = now()
    const start = Date.now()
    const meta = {action,index,key:c.key,model,requestHash}
    record({kind:'request',...meta,time,phase,replacement:index===4,interval:pacer.gap(model)})
    let status=0, providerId:string|null=null, response:any=null, issue=''
    let responseHash = '', wire='', resumeAt=0
    try {
      const reply: Response = await fetch(api,{method:'POST',body:payload, redirect:'error',
        headers:{'Content-Type':'application/json',Authorization:'Bearer '+secret},signal:AbortSignal.timeout(settings.timeout_ms)})
      status=reply.status
      providerId = reply.headers.get('x-siliconcloud-trace-id') ?? reply.headers.get('x-request-id')
      wire = await reply.text()
      if (wire.includes(secret!) || providerId?.includes(secret!)) {
        wire=''
        providerId=null
        stop='sensitive_response'
        throw new Error('Unexpected sensitive content')
      }
      responseHash=hash(wire)
      if (!reply.ok) {
        issue = 'HTTP_'+status
        if (status===429) resumeAt=pacer.backoff(model,Date.now(),reply.headers.get('retry-after'))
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
      record({kind:'error',...meta,providerId,status,issue,ms,time:now(),responseHash,resumeAt})
      if (++consecutiveErrors>=10) stop='repeated_infra_'+issue
      continue
    }
    consecutiveErrors=0
    pacer.success(model)
    const valid = agent || parse(text)!==null
    const id=providerId ?? response.id ?? null
    const output: Output = {
      model:response.model,text,ms,time,requestHash,responseHash,
      prompt:usage.prompt_tokens, completion:usage.completion_tokens,
      cached:usage.prompt_cache_hit_tokens ?? usage.prompt_tokens_details?.cached_tokens ?? null,
      finish:response.choices[0].finish_reason, idHash:id ? hash(id) : '',
    }
    record({kind:'response',...meta,providerId:id,responseId:response.id,valid,output,usage,time:now(),wire,status})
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
      uid:c.key,task_id:c.task.id,base:c.base,arm:c.arm,config_id:c.style,trial:c.trial,seed:data.seed,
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
  // An interrupted send may have been billed. Charge the attempt and retain the uncertainty.
  // Only a verified dead owner permits manual archival of the previous exclusive lock.
  for (const {action,index,key,model,requestHash,time} of [...pending.values()]) {
    record({kind:'error',action,index,key,model,requestHash,providerId:null,status:0,issue:'transport',
      ms:Math.max(0,Date.now()-Date.parse(time)),intervalOnly:true,interrupted:true,time:now(),responseHash:''})
  }
  while (previousCooldown>Date.now()) await wait(Math.min(60000,previousCooldown-Date.now()))
  record({kind:'start',time:now(),commit:settings.commit,process:process.pid,resuming:result.size})
  summarize('collecting')
  const exits=await Promise.allSettled(Array.from({length:settings.pacing.workers},()=>worker().catch(e=>{stop='integrity_error';throw e})))
  const done = result.size === queue.length && !stop
  summarize(done?'finished':'paused')
  if (exits.some(r=>r.status==='rejected')) throw new Error('Acquisition journal failed. Check state before restarting.')
  if (!done) process.exitCode=2
}
finally {
  unlinkSync(lock)
}
