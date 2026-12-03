import { createServer } from 'node:http'
import { mkdtempSync, readFileSync, rmSync, rmdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, it, vi } from 'vitest'
import { createExperimentCostLedger, executeMeteredChat } from './index.js'

const tariff = { tariffId: 'fixture', input: 2_000_000, cachedInput: 500_000, output: 8_000_000 }
const first = { id: 'openai-1', kind: 'user_simulator' as const, maxInputTokens: 100, maxOutputTokens: 10, tariff }
const mockReply = {
  model: 'fixture',
  choices: [{ message: { role: 'assistant', content: 'ok' } }],
  usage: {
    prompt_tokens: 20, completion_tokens: 6, prompt_cache_hit_tokens: 10,
    completion_tokens_details: { reasoning_tokens: 2 },
  },
}

it('sends one local chat request per admitted attempt and keeps HTTP failures reserved', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'meta-tuning-chat-'))
  const journalPath = path.join(dir, 'costs.jsonl')
  const ledger = createExperimentCostLedger(journalPath, { cnyMicros: 850, humanSeconds: 0 })
  const requests: unknown[] = []
  const server = createServer(async (req, res) => {
    const chunks = []
    for await (const chunk of req) chunks.push(Buffer.from(chunk))
    requests.push({ url: req.url, authorization: req.headers.authorization, ...JSON.parse(Buffer.concat(chunks).toString()) })
    if (requests.length === 2) {
      res.writeHead(503, { 'x-siliconcloud-trace-id': 'receipt-2' }).end('unavailable')
    } else if (requests.length === 1) {
      res.writeHead(200, { 'content-type': 'application/json', 'x-request-id': 'receipt-1' }).end(JSON.stringify(mockReply))
    }
  })
  try {
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
    const port = (server.address() as { port: number }).port
    const request = {
      provider: 'openai' as const, baseUrl: `http://127.0.0.1:${port}/v1`,
      apiKey: 'fixture-only', model: 'fixture', messages: [{ role: 'user', content: 'hello' }],
      timeoutMs: 1_000, boundInputTokens: () => 70,
    }
    expect(await executeMeteredChat(ledger, first, request)).toMatchObject({
      status: 'completed', estimatedCnyMicros: 73, value: { model: 'fixture' },
    })
    expect(requests[0]).toMatchObject({
      url: '/v1/chat/completions', authorization: 'Bearer fixture-only', max_completion_tokens: 10, stream: false,
    })
    expect(requests[0]).not.toHaveProperty('max_tokens')
    await expect(executeMeteredChat(ledger, { ...first, id: 'siliconflow-2', kind: 'agent' }, {
      ...request, provider: 'siliconflow', parameters: { enable_thinking: false },
    })).rejects.toMatchObject({ status: 503, requestId: 'receipt-2' })
    expect(requests[1]).toMatchObject({ max_tokens: 10, enable_thinking: false, stream: false })
    expect(requests[1]).not.toHaveProperty('max_completion_tokens')
    await expect(executeMeteredChat(ledger, { ...first, id: 'deepseek-3', kind: 'agent' }, {
      ...request, provider: 'deepseek', parameters: { thinking: { type: 'disabled' } }, timeoutMs: 100,
    })).rejects.toMatchObject({ name: 'TimeoutError' })
    expect(requests[2]).toMatchObject({ max_tokens: 10, thinking: { type: 'disabled' } })
    await expect(executeMeteredChat(ledger, { ...first, id: 'over-cap' }, request)).resolves.toEqual({
      status: 'budget_exhausted',
    })
    expect(requests).toHaveLength(3)
    const journal = readFileSync(journalPath, 'utf8')
    expect(journal).toContain('receipt-2')
    expect(journal).not.toContain('fixture-only')
    expect(ledger.summary().cnyMicros).toMatchObject({ spent: 0, pending: 840 })
  } finally {
    server.closeAllConnections()
    await new Promise<void>((resolve) => server.close(() => resolve()))
    ledger.close()
    rmSync(journalPath)
    rmdirSync(dir)
  }
})

it('rejects unknown strict input bounds and disallows SiliconFlow thinking before dispatch', () => {
  const send = vi.fn()
  const request = {
    provider: 'siliconflow' as const, baseUrl: 'http://127.0.0.1/v1', apiKey: 'fixture',
    model: 'fixture', messages: [{ role: 'user', content: 'hello' }],
    timeoutMs: 100, boundInputTokens: () => 101,
  }
  const ledger = { reserve: vi.fn() } as unknown as ReturnType<typeof createExperimentCostLedger>
  expect(() => executeMeteredChat(ledger, first, request, send)).toThrow(/non-thinking/)
  expect(() => executeMeteredChat(ledger, first, {
    ...request, parameters: { enable_thinking: false },
  }, send)).toThrow(/ceiling/)
  expect(send).not.toHaveBeenCalled()
  expect(ledger.reserve).not.toHaveBeenCalled()
})
