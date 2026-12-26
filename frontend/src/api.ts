import { readEvents, type ReplyEvent } from './stream'
import type { ChatRequest, DecisionRequest } from './types'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

// The HTTP errors the server can send before a stream starts.
const HTTP_ERRORS: Record<number, string> = {
  404: 'This refund request was not found. Reload the page to start a new conversation.',
  409: 'A refund request is still waiting for a decision. If none is shown, reload the page to start a new conversation.',
  422: 'The server did not accept that message. Try a shorter or simpler one.',
  429: 'Too many requests. Wait a moment, then try again.',
}

export function streamChat(body: ChatRequest, onEvent: (event: ReplyEvent) => void) {
  return postStream('/chat', body, onEvent)
}

export function streamDecision(
  requestId: string,
  body: DecisionRequest,
  onEvent: (event: ReplyEvent) => void,
) {
  return postStream(`/refund-requests/${requestId}/decision`, body, onEvent)
}

// EventSource can only send GET requests, so we read the fetch body ourselves.
async function postStream(path: string, body: object, onEvent: (event: ReplyEvent) => void) {
  const response = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch(() => {
    throw new Error('Could not reach the server. Check your connection, then try again.')
  })

  if (!response.ok) {
    throw new Error(HTTP_ERRORS[response.status] ?? `The server returned an error (${response.status}).`)
  }
  await readEvents(response.body!, onEvent)
}
