import { readFileSync } from 'node:fs'
import { describe, it, expect } from 'vitest'
import { hash, makeQueue, makePayload, verifySketch, Pacer, type Manifest } from './paired-design.js'

const raw = readFileSync('docs/next/paired-tasks.json','utf8').trim()
const data: Manifest = JSON.parse(raw)
const smoke = makeQueue(data,'smoke')
const get = (arm:string,trial:number) => smoke.find(c => c.task.id===smoke[0].task.id &&
  c.base===smoke[0].base && c.style===smoke[0].style && c.arm===arm && c.trial===trial)!
const plain = get('plain',0)
const sketch = get('sketch',0)

describe('R3 paired questions', () => {
  it('retains unique tasks, non-vacuous sketches and exact independent fill counts', () => {
    expect(hash(raw)).toBe('bfdcc30b695057848a4a9388b9ee08c2251d1cbc9e1416b25f9d3808f70c4b11')
    const old: Manifest = JSON.parse(readFileSync('docs/next/tasks.json','utf8'))
    const texts = new Set(old.tasks.map(t=>t.instruction))
    const fills = data.tasks.map(t => {
      expect(texts.has(t.instruction)).toBe(false)
      texts.add(t.instruction)
      return verifySketch(t)
    })
    expect([fills.length, fills.reduce((n,r)=>n+r.total,0), fills.reduce((n,r)=>n+r.valid,0)])
      .toEqual([1644,13987,2160])
    expect(() => verifySketch({...sketch.task, sketch:sketch.task.witness})).toThrow()
    expect(() => verifySketch({...sketch.task, valid_fills:0})).toThrow()
  })
  it('changes only the planner system message and hides both arm and answer key from the judge', () => {
    const a = JSON.parse(makePayload(data,plain,'agent').payload)
    const b = JSON.parse(makePayload(data,sketch,'agent').payload)
    expect(a.messages).toEqual([{role:'system',content:data.prefix+data.styles[plain.style]},
      {role:'user',content:plain.task.instruction}])
    a.messages[0].content += data.sketch_lead+JSON.stringify(plain.task.sketch)
    expect(b).toEqual(a)
    expect(makePayload(data,sketch,'agent')).toEqual(makePayload(data,get('sketch',1),'agent'))
    const text = 'bad proposal \n"{}"\u0000?'
    const j = makePayload(data,plain,'judge',text)
    expect(j).toEqual(makePayload(data,{...sketch,base:'other',style:'other',trial:1},'judge',text))
    expect(JSON.parse(j.payload).messages).toEqual([{role:'system',content:data.rubric},
      {role:'user',content:JSON.stringify({task:plain.task.instruction,submission:text})}])
    expect(() => makePayload(data,sketch,'judge')).toThrow()
    expect(() => makePayload(data,makeQueue(data,'evaluation')[0],'judge',text)).toThrow()
  })
  it('enumerates all coordinates exactly once in blocked hash order', () => {
    for (const [name,n] of Object.entries({smoke:288,cal:3072,comparison:27648,evaluation:4608})) {
      const arr = makeQueue(data,name)
      expect(new Set(arr.map(c=>c.key)).size).toBe(n)
      expect(arr.every((c,i)=>c.task.block===Math.floor(i/(96*data.conditions[name].length)))).toBe(true)
      expect(arr.filter(c=>c.arm==='plain' && c.trial===1)).toHaveLength(0)
    }
    expect(hash(JSON.stringify(smoke.map(c=>c.key)))).toBe('48e99e30986fdcf5a2cb4a1c059d1a6c7d97c6d9009678327a5a283146ae3927')
  })
})

describe('R3 transport pacing', () => {
  it('reserves each model independently until a global 429 cooldown', () => {
    const p = new Pacer('j')
    expect([p.reserve('j',1000),p.reserve('j',1000),p.reserve('a',1000),p.reserve('a',1001)])
      .toEqual([0,900,0,479])
    expect(p.backoff('j',1001,'27')).toBe(28001)
    expect(p.reserve('a',1002)).toBe(26999)
    expect(p.reserve('j',28001)).toBe(0)
    expect(p.reserve('j',28001)).toBe(1800)
    for (let i=0;i<100;i++) p.success('j')
    expect(p.gap('j')).toBe(1620)
    expect(p.backoff('j',30000,new Date(65000).toUTCString())).toBe(65000)
    expect(p.backoff('a',30000,null)).toBe(65000)
    expect(p.backoff('a',65000,'-')).toBe(85000)
    for (let i=0;i<5000;i++) p.success('a')
    expect(p.gap('a')).toBe(480)
  })
})
