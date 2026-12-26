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
      className={`max-h-[65dvh] overflow-y-auto bg-desk p-3 lg:max-h-none lg:w-88 lg:shrink-0 lg:p-5 ${
        refund ? '' : 'max-lg:hidden'
      }`}
    >
      <h2 id="staff-title" className="text-sm font-semibold text-mustard">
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
        <p className="mt-2 text-sm text-slate-300">No refund is waiting.</p>
      )}
    </aside>
  )
}
