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
    // The server's own words.
    readonly detail: unknown,
    message: string,
  ) {
    super(message)
  }
}

// The server's `detail` of two 409 replies: change them together with
// backend/app/chat.py.
const CUSTOMER_CHANGED = 'This chat belongs to another sign-in. Start a new one.'
const REPLY_IN_PROGRESS = 'A reply is still in progress.'

// The server refuses a chat whose customer changed. Then, and only then, `restart`
// starts a new session, and the message is sent once more.
export async function restartIfCustomerChanged(post: () => Promise<void>, restart: () => void) {
  try {
    await post()
  } catch (error) {
    if (!(error instanceof HttpError) || error.detail !== CUSTOMER_CHANGED) throw error
    restart()
    await post()
  }
}

function errorMessage(status: number, detail: unknown) {
  if (detail === REPLY_IN_PROGRESS) return `${REPLY_IN_PROGRESS} Try again in a moment.`
  return HTTP_ERRORS[status] ?? `The server returned an error (${status}).`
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
    // An error from a proxy can be a page instead of JSON.
    const detail: unknown = await response.json().then(
      (body) => body?.detail,
      () => undefined,
    )
    throw new HttpError(response.status, detail, errorMessage(response.status, detail))
  }
  await readEvents(response.body!, onEvent)
}
