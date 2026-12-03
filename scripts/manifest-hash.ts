import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'

/** Hash the frozen LF representation even when Git checks it out with CRLF. */
export function manifestHash(file: string): string {
  const text = readFileSync(file, 'utf8').replace(/\r\n/g, '\n')
  return createHash('sha256').update(text).digest('hex')
}
