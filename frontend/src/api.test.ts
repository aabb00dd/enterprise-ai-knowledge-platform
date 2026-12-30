import { describe, expect, it } from 'vitest'
import { formatDate, jsonBody, readNdjson, type ChatEvent } from './api'

function chunks(...parts: Uint8Array[]) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const part of parts) controller.enqueue(part)
      controller.close()
    },
  })
}

describe('NDJSON chat decoding', () => {
  it('decodes separated JSON frames and UTF-8 characters split across chunks', async () => {
    const bytes = new TextEncoder().encode('{"type":"delta","text":"Åtgärd"}\n\n{"type":"meta","conversation_id":"abc"}')
    const split = bytes.indexOf(195) + 1
    const frames: ChatEvent[] = []
    for await (const event of readNdjson<ChatEvent>(chunks(bytes.slice(0, split), bytes.slice(split)))) frames.push(event)
    expect(frames).toEqual([
      { type: 'delta', text: 'Åtgärd' },
      { type: 'meta', conversation_id: 'abc' },
    ])
  })

  it('surfaces invalid stream data and releases the reader', async () => {
    const input = chunks(new TextEncoder().encode('not a JSON frame\n'))
    await expect(readNdjson(input).next()).rejects.toThrow(SyntaxError)
    expect(input.locked).toBe(false)
  })
})

describe('display and request helpers', () => {
  it('keeps date-only maintenance records stable in UTC', () => {
    expect(formatDate('2026-03-07')).toBe('7 Mar 2026')
  })

  it('sets the JSON media type and encodes a confirmed write', () => {
    expect(jsonBody({ confirmed: true })).toEqual({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{"confirmed":true}',
    })
  })
})
