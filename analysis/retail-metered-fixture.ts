// The fixture replaces fetch entirely. This worker can never send a real request.
import { readFileSync } from 'node:fs'
import { createInterface } from 'node:readline'
import { createExperimentCostLedger } from '../packages/search/src/cost-ledger.ts'
import { executeMeteredChat } from '../packages/search/src/metered-chat.ts'

const fixtures = JSON.parse(readFileSync(process.argv[2], 'utf8')) as Array<{
  kind: 'agent' | 'user_simulator' | 'initial_judge'
  message: object
}>
const ledger = createExperimentCostLedger(process.argv[3], { cnyMicros: 5_000, humanSeconds: 0 })
const tariff = { tariffId: 'fixture-only', input: 1_000_000, cachedInput: 0, output: 1_000_000 }
const rows = createInterface({ input: process.stdin, crlfDelay: Infinity })
let next = 0
try {
  for await (const row of rows) {
    const request = JSON.parse(row) as {
      id: string; kind: 'agent' | 'user_simulator' | 'initial_judge'; model: string;
      messages: Record<string, unknown>[]; tools: Record<string, unknown>[]; parameters: Record<string, unknown>
    }
    const fixture = fixtures[next]
    if (!fixture || request.kind !== fixture.kind || request.model !== 'fixture') {
      throw new Error('Unexpected role or model in Retail metering fixture')
    }
    const result = await executeMeteredChat(
      ledger,
      { id: request.id, kind: request.kind, maxInputTokens: 900, maxOutputTokens: 100, tariff },
      {
        ...request, provider: 'openai', baseUrl: 'http://127.0.0.1:0',
        apiKey: 'fixture-only', timeoutMs: 1_000, boundInputTokens: () => 900,
      },
      async (_url, init) => {
        const payload = JSON.parse(init?.body as string)
        if (!Array.isArray(payload.messages) || payload.messages.length === 0
            || (request.kind === 'agent' && !payload.tools?.length)) {
          throw new Error('Fixture did not receive the configured messages or tools')
        }
        return Response.json({
          id: `mock-${++next}`, model: 'fixture', choices: [{ message: fixture.message }],
          usage: { prompt_tokens: 10, completion_tokens: 2, prompt_tokens_details: { cached_tokens: 0 } },
        })
      },
    )
    console.log(JSON.stringify({ id: request.id, ...result }))
  }
  if (next !== fixtures.length) throw new Error(`Expected ${fixtures.length} requests, saw ${next}`)
} finally {
  ledger.close()
}
