/** Optional client-side pacing after repeated provider 429s.
 * It never retries, changes the body, looks at a completion, or changes the
 * collector timeout. Queueing counts toward its original deadline.
 */
import { setTimeout as delay } from 'node:timers/promises'
import { appendFileSync, existsSync } from 'node:fs'
import { createHash } from 'node:crypto'

export function limiter(send, record, clock = Date.now, sleep = delay) {
  const queue = new Map()
  return async function paced(url, options) {
    if (url !== 'https://api.siliconflow.cn/v1/chat/completions' || typeof options?.body !== 'string') {
      return send(url, options)
    }
    const { model } = JSON.parse(options.body)
    const base = model === 'Qwen/Qwen3-8B' ? 900 : 480
    if (!queue.has(model)) queue.set(model, { tail: Promise.resolve(), next: 0, gap: base, stable: 0 })
    const lane = queue.get(model)
    const received = clock()
    const turn = lane.tail.then(async () => {
      while (clock() < lane.next) {
        await sleep(lane.next - clock(), undefined, { signal: options.signal })
      }
      options.signal?.throwIfAborted()
      const start = clock()
      lane.next = start + lane.gap
      record({ model, requestHash: createHash('sha256').update(options.body).digest('hex'),
        start: new Date(start).toISOString(), queued_ms: start-received, gap_ms: lane.gap })
    })
    lane.tail = turn.catch(() => {})
    await turn
    const reply = await send(url, options)
    if (reply.status === 429) {
      lane.stable = 0
      lane.gap = Math.min(6000, lane.gap*2)
      lane.next = Math.max(lane.next, clock()+Math.max(20000,
        (Number(reply.headers.get('retry-after')) || 0)*1000))
    }
    else if (reply.ok && ++lane.stable >= 90) {
      lane.gap = Math.max(base, Math.ceil(lane.gap*0.9))
      lane.stable = 0
    }
    return reply
  }
}

if (process.argv[1]?.replaceAll('\\','/').endsWith('/analysis/next/collect.ts') &&
    process.argv[2] === 'comparison' && process.argv[3] === '--acquire') {
  const dir = 'experiments/2026-12-19-r2-comparison/traces'
  if (!existsSync(dir)) throw new Error('Pacing is for the existing R2 comparison only')
  globalThis.fetch = limiter(globalThis.fetch, row =>
    appendFileSync(dir + '/pacing.jsonl', JSON.stringify(row)+'\n'))
}
