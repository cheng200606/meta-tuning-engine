import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { execute, type Problem } from './environment.js'

const data: Problem[] = JSON.parse(readFileSync('docs/next/tasks.json', 'utf8')).tasks

describe('R2 plan checker', () => {
  it('accepts every witness and rejects every empty plan and malformed command', () => {
    expect(new Set(data.map(t => t.instruction)).size).toBe(876)
    for (const t of data) {
      expect(execute(t, JSON.stringify(t.witness)).success).toBe(true)
      for (const bad of ['[]', 'null', '[[true,0]]', '[[-0,0]]', '[[1e0,0]]', '[[1,1.0]]', '[[99,0]]']) {
        expect(execute(t, bad).success).toBe(false)
      }
      if (t.family !== 'stacks') {
        expect(execute(t, JSON.stringify([...t.witness].reverse())).success).toBe(true)
        expect(execute(t, JSON.stringify(t.witness.slice(1))).success).toBe(false)
      }
    }
  })

  it('rejects conflict, overcapacity and dependency violation separately', () => {
    const job = { ...data[0], family: 'calendar' as const,
      spec: { jobs: [[2,0,4,[0],[]], [2,0,4,[0,1],[0]]] } } as Problem
    expect(execute(job,'[[1,0,2],[0,0,0]]').success).toBe(true)
    expect(execute(job,'[[0,0,0],[1,0,1]]').reason).toBe('overlap')
    expect(execute(job,'[[0,0,0],[1,1,1]]').reason).toBe('precedence')
    const box = { ...data[0], family: 'dispatch', spec: { orders:[[2,[0]],[3,[0]]], capacity:[4] } } as Problem
    expect(execute(box,'[[0,0],[1,0]]').reason).toBe('capacity')
    expect(execute(box,'[[0,0],[0,0]]').reason).toBe('order')
  })
})
