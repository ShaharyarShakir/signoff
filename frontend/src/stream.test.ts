import { expect, test } from 'vitest'
import { readEvents, type ReplyEvent } from './stream'
import type { StreamEvent } from './types'

const encode = (text: string) => new TextEncoder().encode(text)
const line = (event: StreamEvent) => `data: ${JSON.stringify(event)}\n\n`
const token = (text: string): ReplyEvent => ({ type: 'token', text })
const done = line({ type: 'done' })

// Runs the parser on a stream that delivers exactly these network chunks.
async function read(chunks: Uint8Array[]) {
  const events: ReplyEvent[] = []
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
  await readEvents(body, (event) => events.push(event))
  return events
}

test('reads several events in one chunk', async () => {
  const chunk = line(token('a')) + line(token('b')) + done
  expect(await read([encode(chunk)])).toEqual([token('a'), token('b')])
})

test('joins events split across chunks, at every position', async () => {
  const bytes = encode(line(token('hello')) + done)
  for (let cut = 1; cut < bytes.length; cut++) {
    const events = await read([bytes.slice(0, cut), bytes.slice(cut)])
    expect(events).toEqual([token('hello')])
  }
})

test('joins multi-byte characters split across chunks', async () => {
  const bytes = encode(line(token('café €5 🎉')) + done)
  const oneByteEach = Array.from(bytes, (byte) => Uint8Array.of(byte))
  expect(await read(oneByteEach)).toEqual([token('café €5 🎉')])
})

test('fails when the stream ends without done or error', async () => {
  await expect(read([encode(line(token('a')))])).rejects.toThrow('connection was lost')
})

test('fails when the last event is incomplete', async () => {
  await expect(read([encode('data: {"type":"done"}')])).rejects.toThrow('connection was lost')
})

test('fails on an error event, with its message', async () => {
  const chunk = line({ type: 'error', message: 'model is down' })
  await expect(read([encode(chunk)])).rejects.toThrow('model is down')
})

test('fails when the connection drops', async () => {
  const body = new ReadableStream<Uint8Array>({
    start: (controller) => controller.error(new TypeError('network error')),
  })
  await expect(readEvents(body, () => {})).rejects.toThrow('connection was lost')
})

test('skips a keep-alive comment', async () => {
  const chunk = ': ping\n\n' + line(token('a')) + done
  expect(await read([encode(chunk)])).toEqual([token('a')])
})
