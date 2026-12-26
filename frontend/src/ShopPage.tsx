import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { ChatWidget } from './ChatWidget'
import { StaffPanel } from './StaffPanel'
import { Storefront } from './Storefront'
import { useConversation } from './useConversation'

export function ShopPage() {
  const chat = useConversation()
  // The chat starts open where it fits beside the shop, closed on a phone.
  const [open, setOpen] = useState(() => window.matchMedia('(min-width: 64rem)').matches)
  const toggleRef = useRef<HTMLButtonElement>(null)

  // On a phone the round button is hidden while the chat is open, so focus moves in.
  function show() {
    flushSync(() => setOpen(true))
    document.getElementById('chat')?.focus()
  }

  // Closing only hides the widget. The conversation lives here, so it carries on.
  function close() {
    // Update the page first: on a phone the round button is hidden until then.
    flushSync(() => setOpen(false))
    toggleRef.current?.focus()
  }

  return (
    // Wide: shop on the left, staff panel on the right. Narrow: the panel is below,
    // so the open chat, which covers only the shop, never covers it.
    <main className="flex h-dvh flex-col bg-mist text-ink lg:flex-row">
      <div className="relative min-h-0 min-w-0 flex-1">
        <Storefront chatOpen={open} />
        <ChatWidget chat={chat} open={open} onClose={close} />
        <button
          ref={toggleRef}
          type="button"
          aria-label="Chat with support"
          aria-expanded={open}
          aria-controls="chat"
          onClick={open ? close : show}
          className={`absolute right-4 bottom-4 grid size-14 place-items-center rounded-full bg-teal shadow-lg ${
            open ? 'max-lg:hidden' : ''
          }`}
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6 fill-mustard">
            <path d="M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 5v-5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z" />
          </svg>
        </button>
      </div>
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
