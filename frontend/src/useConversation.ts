// Everything the page knows about one conversation. The components only draw it.

import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { HttpError, streamChat, streamDecision, type Target } from './api'
import type { ReplyEvent } from './stream'
import type { DecisionRequest, RefundRequest, Source } from './types'

type Message = {
  from: 'you' | 'agent'
  text: string
  sources: Source[]
  cutOff: boolean
}

const newMessage = (from: Message['from'], text: string): Message => ({
  from,
  text,
  sources: [],
  cutOff: false,
})

// Sends a request and passes each event of the reply to `onEvent`.
type Send = (onEvent: (event: ReplyEvent) => void) => Promise<void>

// The widget also sets `restartOnConflict`: the server refuses a chat whose customer
// changed, and the widget then goes on in a new session.
type Options = Target & { restartOnConflict?: boolean }

export function useConversation({ restartOnConflict = false, ...target }: Options = {}) {
  // Whoever knows this id owns the session, so it stays in memory: never shown,
  // stored or logged.
  const [firstSessionId] = useState(() => crypto.randomUUID())
  const sessionId = useRef<string>(firstSessionId)
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [refund, setRefund] = useState<RefundRequest | null>(null)
  // True from a pending refund request until the reply to its decision is complete.
  const [awaitingDecision, setAwaitingDecision] = useState(false)

  // Only one reply streams at a time, so it is always the last message.
  function updateReply(change: (reply: Message) => Message) {
    setMessages((all) => [...all.slice(0, -1), change(all[all.length - 1])])
  }

  function handleEvent(event: ReplyEvent) {
    switch (event.type) {
      case 'token':
        updateReply((message) => ({ ...message, text: message.text + event.text }))
        break
      case 'sources':
        updateReply((message) => ({ ...message, sources: event.sources }))
        break
      case 'refund_request':
        setRefund(event.refund_request)
        if (event.refund_request.status === 'pending') setAwaitingDecision(true)
        break
    }
  }

  const reply = useMutation({
    // Without this, an offline browser pauses the request instead of failing it.
    networkMode: 'always',
    mutationFn: async (send: Send) => {
      setMessages((all) => [...all, newMessage('agent', '')])
      try {
        await send(handleEvent)
      } catch (error) {
        updateReply((message) => ({ ...message, cutOff: message.text !== '' }))
        throw error
      }
    },
  })

  const busy = reply.isPending

  // Sends the draft, or a suggestion that the visitor clicked.
  function send(message = draft) {
    const text = message.trim()
    if (!text || busy || awaitingDecision) return
    setDraft('')
    setRefund(null) // a finished request belongs to an earlier turn
    setMessages((all) => [...all, newMessage('you', text)])
    const post = (onEvent: (event: ReplyEvent) => void) =>
      streamChat({ session_id: sessionId.current, message: text }, onEvent, target)
    reply.mutate(
      async (onEvent) => {
        try {
          await post(onEvent)
        } catch (error) {
          if (!restartOnConflict || !(error instanceof HttpError) || error.status !== 409) {
            throw error
          }
          sessionId.current = crypto.randomUUID()
          setMessages((all) => all.slice(-2)) // the earlier turns belong to the old chat
          await post(onEvent)
        }
      },
      // Give the text back so it can be sent again.
      { onError: () => setDraft(text) },
    )
  }

  function decide(requestId: string, decision: DecisionRequest['decision']) {
    // A chat that broke after asking for approval left its text in the input.
    setDraft('')
    reply.mutate(
      (onEvent) => streamDecision(requestId, { session_id: sessionId.current, decision }, onEvent),
      { onSuccess: () => setAwaitingDecision(false) },
    )
  }

  return {
    messages,
    draft,
    setDraft,
    refund,
    awaitingDecision,
    busy,
    error: reply.error,
    send,
    decide,
  }
}

export type Conversation = ReturnType<typeof useConversation>
