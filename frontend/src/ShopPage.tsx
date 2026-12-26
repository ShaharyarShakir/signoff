import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { ChatWidget } from './ChatWidget'
import { StaffPanel } from './StaffPanel'
import { Storefront } from './Storefront'
import { useConversation } from './useConversation'

const refundNews = {
  pending: 'A refund request is waiting for a decision',
  approved: 'Refund approved',
  rejected: 'Refund rejected',
}

export function ShopPage() {
  const chat = useConversation()
  // The chat starts open where it fits beside the shop, closed on a phone.
  const [open, setOpen] = useState(() => window.matchMedia('(min-width: 64rem)').matches)
  const toggleRef = useRef<HTMLButtonElement>(null)

  // The round button is hidden while the chat is open, so focus moves in.
  function show() {
    flushSync(() => setOpen(true))
    document.getElementById('chat')?.focus()
  }

  // Closing only hides the widget. The conversation lives here, so it carries on.
  function close() {
    // Update the page first: the round button is hidden until then.
    flushSync(() => setOpen(false))
    toggleRef.current?.focus()
  }

  return (
    // Wide or sideways: staff panel on the right. Upright phone: the panel is below,
    // so the open chat, which covers only the shop, never covers it.
    <main className="flex h-dvh flex-col bg-page text-ink lg:flex-row landscape:flex-row">
      <div className="relative min-h-0 min-w-0 flex-1">
        <Storefront chatOpen={open} />
        <ChatWidget chat={chat} open={open} onClose={close} />
        <button
          ref={toggleRef}
          type="button"
          aria-label="Chat with support"
          aria-controls="chat"
          onClick={show}
          hidden={open}
          className="absolute right-4 bottom-4 grid size-14 place-items-center rounded-full bg-brand shadow-lg"
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6 fill-white">
            <path d="M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 5v-5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" />
          </svg>
        </button>
      </div>
      {/* Always present, even when the panel is hidden, so that screen readers announce each change. */}
      <p role="status" className="sr-only">
        {chat.refund && refundNews[chat.refund.status]}
      </p>
      <StaffPanel
        chat={chat}
        // Open the chat on a decision, so the reply and any error can be seen.
        onDecide={(requestId, decision) => {
          setOpen(true)
          chat.decide(requestId, decision)
        }}
      />
    </main>
  )
}
