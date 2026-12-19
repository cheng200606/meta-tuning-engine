/** R2 atomic plans run entirely in memory. No generated source code is executed. */
export interface Problem {
  id: string; split: string; block: number; stage: number; harder: number; instruction: string
  family: 'dispatch' | 'calendar' | 'stacks'
  spec: {
    capacity?: number[]
    orders?: [number, number[]][]
    jobs?: [number, number, number, number[], number[]][]
    from?: number[][]
    to?: number[][]
    limit?: number
  }
  witness: number[][]
}

export function execute(task: Problem, text: string) {
  const fail = (reason: string, actions = 0) => ({ success: false, reason, actions })
  if (!/^[\x20\t\n\r0-9,\[\]]+$/.test(text)) return fail('syntax')
  let plan: number[][]
  try {
    plan = JSON.parse(text)
  }
  catch {
    return fail('syntax')
  }
  const n = task.family === 'calendar' ? 3 : 2
  if (!Array.isArray(plan) || plan.some(a => !Array.isArray(a) || a.length !== n ||
      !a.every(Number.isSafeInteger))) return fail('schema')
  const s = task.spec
  const ok = { success: true, reason: null, actions: plan.length }
  if (task.family === 'dispatch') {
    const pending = new Set(s.orders!.keys())
    const free = [...s.capacity!]
    for (const [i, j] of plan) {
      if (!pending.delete(i)) return fail('order', plan.length)
      const [w, allowed] = s.orders![i]
      if (!allowed.includes(j)) return fail('vehicle', plan.length)
      if ((free[j] -= w) < 0) return fail('capacity', plan.length)
    }
    return pending.size ? fail('missing_order', plan.length) : ok
  }
  if (task.family === 'calendar') {
    const jobs = s.jobs!
    const starts = new Map<number, number>()
    const used = new Set<string>()
    for (const [i, m, start] of plan) {
      if (!jobs[i] || starts.has(i)) return fail('job', plan.length)
      starts.set(i, start)
      const [length, open, close, machines] = jobs[i]
      if (start < open || start + length > close) return fail('window', plan.length)
      if (!machines.includes(m)) return fail('machine', plan.length)
      for (let t = start; t < start + length; t++) {
        const slot = [m, t].join('/')
        if (used.has(slot)) return fail('overlap', plan.length)
        used.add(slot)
      }
    }
    if (starts.size !== jobs.length) return fail('missing_job', plan.length)
    for (const [i, time] of starts) {
      for (const j of jobs[i][4]) {
        if (starts.get(j)! + jobs[j][0] > time) return fail('precedence', plan.length)
      }
    }
    return ok
  }
  if (task.family !== 'stacks') throw new Error('Unknown family')
  const env = s.from!.map(a => [...a])
  if (plan.length > s.limit!) return fail('move_limit', plan.length)
  for (const [a, b] of plan) {
    if (a === b || !env[a]?.length || !env[b]) return fail('move', plan.length)
    env[b].push(env[a].pop()!)
  }
  return JSON.stringify(env) === JSON.stringify(s.to) ? ok : fail('target', plan.length)
}
