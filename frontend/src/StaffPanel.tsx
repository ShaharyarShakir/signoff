import { Receipt } from './Receipt'
import type { DecisionRequest } from './types'
import type { Conversation } from './useConversation'

type Props = {
  chat: Conversation
  onDecide: (requestId: string, decision: DecisionRequest['decision']) => void
}

export function StaffPanel({ chat, onDecide }: Props) {
  const { refund, awaitingDecision, busy } = chat

  return (
    // On a phone there is no room for an empty desk: it appears with a request.
    <aside
      aria-labelledby="staff-title"
      className={`max-h-[65dvh] overflow-y-auto bg-desk p-3 lg:max-h-none lg:w-88 lg:shrink-0 lg:p-5 max-lg:landscape:max-h-none max-lg:landscape:w-72 max-lg:landscape:shrink-0 ${
        refund ? '' : 'max-lg:hidden'
      }`}
    >
      <h2 id="staff-title" className="text-sm font-semibold text-copper">
        Staff view, demo only
      </h2>
      {refund ? (
        <Receipt
          request={refund}
          awaitingReply={awaitingDecision}
          busy={busy}
          onDecide={(decision) => onDecide(refund.id, decision)}
        />
      ) : (
        <div className="mt-4 rounded-lg border border-dashed border-leaf p-5 text-sm text-tint">
          <p className="font-semibold">No refund is waiting</p>
          <p className="mt-1">When a customer asks for one, you approve or reject it here.</p>
        </div>
      )}
    </aside>
  )
}
