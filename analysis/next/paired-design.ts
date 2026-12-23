/** Frozen R3 task and request constructors. This file does not perform I/O. */
import { createHash } from 'node:crypto'
import { execute, type Problem } from './environment.js'

type Arm = 'plain' | 'sketch'
export type Sketch = Problem & {
  sketch: (number | '?')[][]; positions: [number, number, number][]
  valid_fills: number; possible_fills: number
}
export type Manifest = {
  version: string; seed: number; judge: string; models: Record<string, string>
  styles: Record<string, string>; prefix: string; rubric: string; tasks: Sketch[]
  conditions: Record<string, [Arm, number][]>; sketch_lead: string
}
export type Coord = { task: Sketch; base: string; arm: Arm; style: string; trial: number; key: string }
export const hash = (s: string) => createHash('sha256').update(s).digest('hex')
export const params = {
  agent: { temperature: 0.7, max_tokens: 256 },
  judge_parameters: { temperature: 0, max_tokens: 8 },
}
export function makeQueue(data: Manifest, stage: string): Coord[] {
  const coords: Coord[] = []
  for (const task of data.tasks.filter(t => t.split === stage)) {
    for (const base in data.models) for (const style in data.styles) {
      for (const [arm, trial] of data.conditions[stage]) {
        const key = [task.id,base,arm,style,trial].join('__')
        coords.push({task, base, arm, style, trial, key})
      }
    }
  }
  const priority = new Map(coords.map(c => [c.key,hash(data.seed + '|' + c.key)]))
  if (!priority.size || priority.size !== coords.length) throw new Error('Missing or repeated coordinates')
  return coords.sort((a,b) => a.task.block-b.task.block || (priority.get(a.key)! < priority.get(b.key)! ? -1 : 1))
}

export function makePayload(data: Manifest, c: Coord, phase: 'agent' | 'judge', submission?: string) {
  if (phase === 'judge' && (typeof submission !== 'string' || c.task.split === 'evaluation')) {
    throw new Error('Unexpected judgment')
  }
  const agent = phase === 'agent'
  const model = agent ? data.models[c.base] : data.judge
  const extra = c.arm === 'sketch' ? data.sketch_lead + JSON.stringify(c.task.sketch) : ''
  const payload = JSON.stringify({model, messages:[
    {role:'system',content:agent ? data.prefix + data.styles[c.style] + extra : data.rubric},
    {role:'user',content:agent ? c.task.instruction : JSON.stringify({task:c.task.instruction,submission})}
  ], stream:false,enable_thinking:false,...(agent ? params.agent : params.judge_parameters)})
  return {model, payload, requestHash:hash(payload)}
}

/** Independently enumerate all masked arguments using the TypeScript checker. */
export function verifySketch(t: Sketch) {
  const fail = () => { throw new Error('Invalid sketch: '+t.id) }
  if (!execute(t,JSON.stringify(t.witness)).success || t.positions.length !== 1+t.harder ||
      new Set(t.positions.map(([i])=>i)).size !== t.positions.length) fail()
  const expected = t.witness.map<(number|'?')[]>(row => [...row])
  const guess = t.witness.map(row => [...row])
  for (const [i,j,size] of t.positions) {
    const a = t.witness[i][j]
    const range = t.family === 'dispatch' ? t.spec.capacity!.length :
      t.family === 'stacks' ? 3 : j === 1 ? 1+Math.max(...t.spec.jobs!.flatMap(x=>x[3])) :
      1+t.spec.jobs![t.witness[i][0]][2]
    if (a === undefined || a >= size || size !== range ||
        (t.family === 'dispatch' && j !== 1) || (t.family === 'calendar' && j === 0)) fail()
    expected[i][j] = '?'
    let wrong = false
    for (let x=0; x<size; x++) {
      guess[i][j] = x
      if (!execute(t,JSON.stringify(guess)).success) wrong = true
    }
    if (!wrong) fail()
    guess[i][j] = a
  }
  if (JSON.stringify(expected) !== JSON.stringify(t.sketch)) fail()
  let total=0, valid=0
  function visit(pos: number) {
    if (pos === t.positions.length) {
      total++
      if (execute(t,JSON.stringify(guess)).success) valid++
      return
    }
    const [i,j,size] = t.positions[pos]
    for (let x=0; x<size; x++) {
      guess[i][j] = x
      visit(pos+1)
    }
  }
  visit(0)
  if (total !== t.possible_fills || valid !== t.valid_fills || valid === 0 || total === valid) fail()
  return {total, valid}
}

// Reserve before writing a request, so waiting for a quota does not consume the HTTP timeout.
export class Pacer {
  private readonly next = new Map<string, number>()
  private readonly step = new Map<string, number>()
  private readonly hits = new Map<string, number>()
  private cooldown = 0
  constructor(readonly judge: string) {}
  base(model: string) { return model === this.judge ? 900 : 480 }
  gap(model: string) { return this.step.get(model) ?? this.base(model) }
  reserve(model: string, now: number) {
    const delay = Math.max(this.cooldown,this.next.get(model) ?? 0) - now
    if (delay > 0) return delay
    this.next.set(model,now+this.gap(model))
    return 0
  }
  backoff(model: string, now: number, retry: string | null) {
    const wait = retry && /^\d+(?:\.\d+)?$/.test(retry) ? Number(retry)*1000 :
      retry ? Date.parse(retry)-now : 0
    this.cooldown = Math.max(this.cooldown, now+Math.max(20000, Number.isFinite(wait) ? wait : 0))
    this.hits.set(model,0)
    this.step.set(model,Math.min(30000,2*this.gap(model)))
    return this.cooldown
  }
  success(model: string) {
    const n = 1+(this.hits.get(model) ?? 0)
    this.hits.set(model,n%100)
    if (n%100 === 0) this.step.set(model,Math.max(this.base(model),Math.ceil(0.9*this.gap(model))))
  }
}
