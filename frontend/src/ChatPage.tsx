import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import { streamChat, streamDecision } from './api'
import { ApprovalPanel } from './ApprovalPanel'
import { Sources } from './Sources'
import type { ReplyEvent } from './stream'
import type { DecisionRequest, RefundRequest, Source } from './types'

// One conversation per page load. Whoever knows this id owns the session, so it
// stays in memory: never shown, stored or logged.
const sessionId = crypto.randomUUID()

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

export function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [refund, setRefund] = useState<RefundRequest | null>(null)
  // True from a pending refund request until the reply to its decision is complete.
  const [awaitingDecision, setAwaitingDecision] = useState(false)
  const logRef = useRef<HTMLDivElement>(null)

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
  const inputDisabled = busy || awaitingDecision

  function submit(event: SubmitEvent) {
    event.preventDefault()
    const text = draft.trim()
    if (!text || inputDisabled) return
    setDraft('')
    setRefund(null) // a finished request belongs to an earlier turn
    setMessages((all) => [...all, newMessage('you', text)])
    reply.mutate(
      (onEvent) => streamChat({ session_id: sessionId, message: text }, onEvent),
      // Give the text back so it can be sent again.
      { onError: () => setDraft(text) },
    )
  }

  function decide(requestId: string, decision: DecisionRequest['decision']) {
    // A chat that broke after asking for approval left its text in the input.
    setDraft('')
    reply.mutate(
      (onEvent) => streamDecision(requestId, { session_id: sessionId, decision }, onEvent),
      { onSuccess: () => setAwaitingDecision(false) },
    )
  }

  // Keep the newest text in view. An error or the panel also shrinks the log.
  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [messages, refund, busy, reply.error])

  return (
    <main className="mx-auto flex h-dvh max-w-2xl flex-col gap-3 p-3">
      <header>
        <h1 className="text-lg font-semibold">signoff support</h1>
        <p className="text-sm text-slate-600">A demo agent for a fictional online shop.</p>
      </header>

      <div ref={logRef} role="log" aria-label="Conversation" className="min-h-32 flex-1 overflow-y-auto">
        {messages.length === 0 && (
          <p className="text-slate-600">Ask about shipping, returns or your order.</p>
        )}
        <ul className="space-y-3">
          {messages.map((message, index) => {
            const streaming = busy && index === messages.length - 1
            // A reply with nothing to show, for example one that failed at once.
            if (!message.text && message.sources.length === 0 && !streaming) return null
            return (
              <li
                key={index}
                className={`rounded-lg p-3 break-words ${
                  message.from === 'you' ? 'ml-8 bg-blue-100' : 'mr-8 bg-slate-100'
                }`}
              >
                <h2 className="text-xs font-semibold text-slate-600 uppercase">{message.from}</h2>
                <p className="whitespace-pre-wrap">{message.text || (streaming && '…')}</p>
                {message.cutOff && <p className="text-sm text-red-700">This reply is incomplete.</p>}
                <Sources sources={message.sources} />
              </li>
            )
          })}
        </ul>
      </div>

      {reply.error && (
        <p role="alert" className="rounded-md bg-red-100 p-2 text-sm text-red-800">
          {reply.error.message}
        </p>
      )}

      {refund && (
        <ApprovalPanel
          request={refund}
          awaitingReply={awaitingDecision}
          busy={busy}
          onDecide={(decision) => decide(refund.id, decision)}
        />
      )}

      <form onSubmit={submit} className="flex flex-col gap-1">
        <label htmlFor="message" className="text-sm font-medium">
          Your message
        </label>
        <div className="flex gap-2">
          <input
            id="message"
            className="min-w-0 flex-1 rounded-md border border-slate-400 px-3 py-2 disabled:bg-slate-100"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            maxLength={2000}
            autoComplete="off"
            // Read-only while a reply streams: a disabled input would lose focus.
            readOnly={busy}
            disabled={awaitingDecision}
          />
          <button
            type="submit"
            className="rounded-md bg-blue-700 px-4 py-2 font-medium text-white disabled:opacity-50"
            disabled={inputDisabled || !draft.trim()}
          >
            Send
          </button>
        </div>
        {awaitingDecision && !busy && (
          <p className="text-sm text-slate-600">Finish the refund request above to keep chatting.</p>
        )}
      </form>
    </main>
  )
}
