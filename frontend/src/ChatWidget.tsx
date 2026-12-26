import { useEffect, useRef } from 'react'
import { Sources } from './Sources'
import type { Conversation } from './useConversation'

type Props = { chat: Conversation; open: boolean; onClose: () => void }

export function ChatWidget({ chat, open, onClose }: Props) {
  const { messages, draft, setDraft, refund, awaitingDecision, busy, error, send } = chat
  const logRef = useRef<HTMLDivElement>(null)

  // Keep the newest text in view. An error or the receipt also shrinks the log.
  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [messages, refund, busy, error, open])

  return (
    <section
      id="chat"
      hidden={!open}
      tabIndex={-1}
      aria-labelledby="chat-title"
      // Covers the shop on a phone; a floating card when wide.
      className="absolute inset-0 z-10 flex flex-col overflow-y-auto bg-white outline-none lg:top-22 lg:right-6 lg:bottom-6 lg:left-auto lg:w-96 lg:rounded-2xl lg:shadow-[0_8px_30px_rgb(18_51_41/0.18)]"
    >
      <header className="flex items-center justify-between bg-green py-2 pr-2 pl-4 text-white">
        <h2 id="chat-title" className="font-semibold">
          Ask Kettle &amp; Co
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close chat"
          className="grid size-9 place-items-center rounded-full text-2xl leading-none hover:bg-white/15 focus-visible:outline-white"
        >
          ×
        </button>
      </header>

      <div ref={logRef} role="log" aria-label="Conversation" className="min-h-24 flex-1 overflow-y-auto p-3">
        {messages.length === 0 && (
          <div className="rounded-2xl rounded-bl-sm bg-tint p-3">
            <p>Hello. Ask about shipping, returns or an order.</p>
            <p className="mt-2 text-sm text-muted">Try one of these:</p>
            <ul className="list-disc pl-5 text-sm text-muted">
              <li>What is your return policy?</li>
              <li>Refund order 1001, email ana@example.com. I changed my mind.</li>
            </ul>
          </div>
        )}
        <ul className="flex flex-col gap-2">
          {messages.map((message, index) => {
            const streaming = busy && index === messages.length - 1
            // A reply with nothing to show, for example one that failed at once.
            if (!message.text && message.sources.length === 0 && !streaming) return null
            return (
              <li
                key={index}
                className={`rounded-2xl px-3 py-2 break-words ${
                  message.from === 'you'
                    ? 'max-w-[85%] self-end rounded-br-sm bg-green text-white'
                    : 'max-w-[94%] self-start rounded-bl-sm bg-tint'
                }`}
              >
                <h3 className="sr-only">{message.from}</h3>
                <p className="whitespace-pre-wrap">{message.text || (streaming && '…')}</p>
                {message.cutOff && <p className="text-sm text-red">This reply is incomplete.</p>}
                <Sources sources={message.sources} />
              </li>
            )
          })}
        </ul>
      </div>

      {error && (
        <p role="alert" className="mx-3 mb-2 rounded-lg border border-red p-2 text-sm text-red">
          {error.message}
        </p>
      )}

      <form
        onSubmit={(event) => {
          event.preventDefault()
          send()
        }}
        className="border-t border-line p-3"
      >
        <label htmlFor="message" className="sr-only">
          Your message
        </label>
        <div className="flex gap-2">
          <input
            id="message"
            className="min-w-0 flex-1 rounded-full border border-leaf px-4 py-2 disabled:bg-tint"
            placeholder="Write a message"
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
            className="rounded-full bg-green px-4 py-2 font-semibold text-white disabled:opacity-50"
            disabled={busy || awaitingDecision || !draft.trim()}
          >
            Send
          </button>
        </div>
        {awaitingDecision && !busy && (
          <p className="mt-1 text-sm text-muted">Finish the refund in the staff view to keep chatting.</p>
        )}
      </form>
    </section>
  )
}
