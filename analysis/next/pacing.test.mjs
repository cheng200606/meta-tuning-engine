import assert from 'node:assert/strict'
import { test } from 'node:test'
import { limiter } from './pacing.mjs'

const url = 'https://api.siliconflow.cn/v1/chat/completions'
const opts = { body: JSON.stringify({model:'Qwen/Qwen3-8B',messages:[{content:'test'}]}) }
test('unchanged body, FIFO pacing, no implicit retries or response reads', async () => {
  const log = []
  let time = 15000, calls = 0
  const paced = limiter(async (u,o) => {
    assert.equal(u, url)
    assert.equal(o,opts)
    calls++
    return {status:calls===1 ? 429 : 200, ok:calls>1, headers:{get:()=>30}}
  }, r=>log.push(r), ()=>time, async n=>{time += n})
  assert.equal((await paced(url,opts)).status,429)
  assert.equal(calls,1)
  await paced(url,opts)
  await paced(url,opts)
  assert.equal(calls,3)
  assert.deepEqual(log.map(r=>r.queued_ms),[0,30000,1800])
  assert.deepEqual(log.map(r=>r.gap_ms),[900,1800,1800])
  assert.equal(JSON.stringify(log).includes('test'),false)
  assert.equal(new Set(log.map(r=>r.requestHash)).size,1)
})
test('cancelled work is never sent', async () => {
  const paced = limiter(()=>assert.fail(), ()=>assert.fail())
  await assert.rejects(paced(url,{...opts,signal:AbortSignal.abort()}))
})
