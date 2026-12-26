import type { DecisionRequest, RefundRequest } from './types'

type Decision = DecisionRequest['decision']

type Props = {
  request: RefundRequest
  // True until the agent's reply to a decision has fully arrived.
  awaitingReply: boolean
  busy: boolean
  onDecide: (decision: Decision) => void
}

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

const buttonStyle = 'rounded-md px-4 py-2 font-medium text-white disabled:opacity-50'

export function ApprovalPanel({ request, awaitingReply, busy, onDecide }: Props) {
  return (
    <section
      aria-labelledby="approval-title"
      className="rounded-lg border-2 border-amber-500 bg-amber-50 p-3 text-sm"
    >
      <h2 id="approval-title" className="font-semibold">
        Staff view: refund request
      </h2>
      <p className="text-slate-600">Demo only. In a real shop, customers would not see this.</p>
      <dl className="my-2 grid grid-cols-[auto_1fr] gap-x-3">
        <dt className="font-medium">Order</dt>
        <dd>{request.order_id}</dd>
        <dt className="font-medium">Item</dt>
        <dd>{request.item}</dd>
        <dt className="font-medium">Amount</dt>
        <dd>{money.format(request.total_cents / 100)}</dd>
        <dt className="font-medium">Reason</dt>
        <dd className="max-h-16 overflow-y-auto break-words">{request.reason}</dd>
        <dt className="font-medium">Status</dt>
        <dd role="status">{request.status}</dd>
      </dl>

      {request.status === 'pending' && (
        <div className="flex gap-2">
          <button
            type="button"
            className={`${buttonStyle} bg-green-700`}
            disabled={busy}
            onClick={() => onDecide('approve')}
          >
            Approve
          </button>
          <button
            type="button"
            className={`${buttonStyle} bg-red-700`}
            disabled={busy}
            onClick={() => onDecide('reject')}
          >
            Reject
          </button>
        </div>
      )}

      {/* The decision is saved but the reply broke off: asking again resumes it. */}
      {request.status !== 'pending' && awaitingReply && (
        <button
          type="button"
          className={`${buttonStyle} bg-slate-800`}
          disabled={busy}
          onClick={() => onDecide(request.status === 'approved' ? 'approve' : 'reject')}
        >
          {busy ? 'Getting the reply…' : 'Try the reply again'}
        </button>
      )}
    </section>
  )
}
