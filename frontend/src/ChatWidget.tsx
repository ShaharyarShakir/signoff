import { useEffect, useRef } from 'react'
import { Reply } from './Reply'
import type { Conversation } from './useConversation'

const demoSuggestions = [
  'What is your return policy?',
  'Where is order 1004? My email is dee@example.com',
  'Refund order 1001, email ana@example.com. I changed my mind.',
]

type Props = {
  chat: Conversation
  open: boolean
  onClose: () => void
  // The defaults are those of the demo page.
  shopName?: string
  greeting?: string
  suggestions?: string[]
}

export function ChatWidget({
  chat,
  open,
  onClose,
  shopName = 'Kettle & Co',
  greeting = 'Hi! How can I help? Ask me about shipping, returns or an order.',
  suggestions = demoSuggestions,
}: Props) {
  const { messages, draft, setDraft, refund, awaitingDecision, busy, error, send } = chat
  const logRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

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
      className="absolute inset-0 z-10 flex flex-col overflow-y-auto bg-white outline-none lg:top-22 lg:right-6 lg:bottom-6 lg:left-auto lg:w-96 lg:rounded-2xl lg:shadow-[0_8px_30px_rgb(29_29_27/0.18)]"
    >
      <header className="flex items-center justify-between bg-brand py-2 pr-2 pl-4 text-white">
        <div>
          <h2 id="chat-title" className="font-semibold">
            {shopName} support
          </h2>
          <p className="text-sm text-line">AI assistant</p>
        </div>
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
          <>
            <p className="w-fit max-w-[85%] rounded-2xl rounded-bl-sm bg-tint px-3 py-2">
              {greeting}
            </p>
            <ul aria-label="Suggestions" className="mt-4 flex flex-col items-end gap-2">
              {suggestions.map((suggestion) => (
                <li key={suggestion} className="max-w-[85%]">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      send(suggestion)
                      inputRef.current?.focus() // this button disappears
                    }}
                    className="cursor-pointer rounded-2xl border border-edge px-3 py-2 text-left text-sm hover:bg-tint"
                  >
                    {suggestion}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        <ul className="flex flex-col gap-3">
          {messages.map((message, index) => {
            const streaming = busy && index === messages.length - 1
            // A reply with nothing to show, for example one that failed at once.
            if (!message.text && message.sources.length === 0 && !streaming) return null
            return (
              <li
                key={index}
                className={`rounded-2xl px-3 py-2 break-words ${
                  message.from === 'you'
                    ? 'max-w-[85%] self-end rounded-br-sm bg-brand text-white'
                    : 'max-w-[90%] self-start rounded-bl-sm bg-tint'
                }`}
              >
                <h3 className="sr-only">{message.from}</h3>
                {message.from === 'you' ? (
                  <p className="whitespace-pre-wrap">{message.text}</p>
                ) : (
                  <Reply text={message.text} sources={message.sources} />
                )}
                {streaming && !message.text && <Typing />}
                {message.cutOff && <p className="text-sm text-red">This reply is incomplete.</p>}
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
            ref={inputRef}
            className="min-w-0 flex-1 rounded-full border border-edge px-4 py-2 disabled:bg-tint"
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
            className="rounded-full bg-brand px-4 py-2 font-semibold text-white disabled:opacity-50"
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

// Three dots while the first words are on their way.
function Typing() {
  return (
    <p className="flex h-6 items-center gap-1">
      <span className="sr-only">Writing a reply</span>
      {['0ms', '150ms', '300ms'].map((animationDelay) => (
        <span
          key={animationDelay}
          style={{ animationDelay }}
          className="size-2 animate-bounce rounded-full bg-muted motion-reduce:animate-none"
        />
      ))}
    </p>
  )
}
