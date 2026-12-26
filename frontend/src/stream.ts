// Reads the server's event stream. The rules are in backend/app/schemas.py.

import type { StreamEvent } from './types'

// The events the page draws. `done` and `error` only say how the stream ended.
export type ReplyEvent = Exclude<StreamEvent, { type: 'done' } | { type: 'error' }>

const CUT_OFF = 'The connection was lost before the reply finished.'

// Returns when the stream ends with `done`. Throws on an `error` event, or if
// the stream breaks or ends without either.
export async function readEvents(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: ReplyEvent) => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  // Text received but not yet parsed: a chunk can stop in the middle of an event.
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read().catch(() => {
      throw new Error(CUT_OFF)
    })
    if (done) throw new Error(CUT_OFF)
    // `stream: true` holds back the bytes of a character split between chunks.
    buffer += decoder.decode(value, { stream: true })

    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()! // the last piece is not complete yet
    for (const block of blocks) {
      if (!block.startsWith('data: ')) continue // for example a keep-alive comment
      const event: StreamEvent = JSON.parse(block.slice('data: '.length))
      if (event.type === 'done' || event.type === 'error') {
        if (event.type === 'error') throw new Error(`The agent reported an error: ${event.message}`)
        return
      }
      onEvent(event)
    }
  }
}
