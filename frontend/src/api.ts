import { readEvents, type ReplyEvent } from './stream'
import type { ChatRequest, DecisionRequest } from './types'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

// The HTTP errors the server can send before a stream starts.
const HTTP_ERRORS: Record<number, string> = {
  401: 'The shop could not confirm who you are. Reload the page, then try again.',
  403: 'This chat is not allowed on this page.',
  404: 'This refund request was not found. Reload the page to start a new conversation.',
  409: 'A refund request is still waiting for a decision. If none is shown, reload the page to start a new conversation.',
  422: 'The server did not accept that message. Try a shorter or simpler one.',
  429: 'Too many requests. Wait a moment, then try again.',
}

export class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

// Where to send a request, and the headers of a widget (its site key and token).
export type Target = { apiUrl?: string; headers?: Record<string, string> }

export function streamChat(
  body: ChatRequest,
  onEvent: (event: ReplyEvent) => void,
  target: Target = {},
) {
  return postStream('/chat', body, onEvent, target)
}

export function streamDecision(
  requestId: string,
  body: DecisionRequest,
  onEvent: (event: ReplyEvent) => void,
) {
  return postStream(`/refund-requests/${requestId}/decision`, body, onEvent)
}

// EventSource can only send GET requests, so we read the fetch body ourselves.
async function postStream(
  path: string,
  body: object,
  onEvent: (event: ReplyEvent) => void,
  { apiUrl = API_URL, headers = {} }: Target = {},
) {
  const response = await fetch(`${apiUrl}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(body),
  }).catch(() => {
    throw new Error('Could not reach the server. Check your connection, then try again.')
  })

  if (!response.ok) {
    throw new HttpError(
      response.status,
      HTTP_ERRORS[response.status] ?? `The server returned an error (${response.status}).`,
    )
  }
  await readEvents(response.body!, onEvent)
}
