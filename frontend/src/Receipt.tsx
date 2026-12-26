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

const buttonStyle = 'flex-1 rounded-md border-2 px-3 py-1.5 font-semibold disabled:opacity-50 lg:py-2'

export function Receipt({ request, awaitingReply, busy, onDecide }: Props) {
  return (
    <div className="torn mx-auto mt-2 max-w-sm bg-white px-4 pt-3 pb-4 font-mono text-xs text-ink lg:mt-4 lg:pt-5 lg:pb-6 lg:text-sm">
      <h3 className="border-b border-dashed border-edge pb-2 text-center font-semibold">
        KETTLE &amp; CO <span className="lg:block">REFUND REQUEST</span>
      </h3>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 lg:gap-y-1">
        <dt>Order</dt>
        <dd className="text-right">{request.order_id}</dd>
        <dt>Item</dt>
        <dd className="text-right">{request.item}</dd>
        <dt>Reason</dt>
        <dd className="max-h-12 overflow-y-auto text-right break-words lg:max-h-32">{request.reason}</dd>
      </dl>
      <dl className="mt-2 flex justify-between border-t border-dashed border-edge pt-2 text-base font-semibold lg:text-lg">
        <dt>REFUND</dt>
        <dd>{money.format(request.total_cents / 100)}</dd>
      </dl>

      {request.status !== 'pending' && (
        <p className="mt-2 text-center">
          <span
            className={`inline-block -rotate-6 rounded border-4 border-double px-4 py-0.5 text-xl font-semibold tracking-widest uppercase ${
              request.status === 'approved' ? 'border-brand text-brand' : 'border-red text-red'
            }`}
          >
            {request.status}
          </span>
        </p>
      )}

      {request.status === 'pending' && (
        <div className="mt-2 flex gap-3">
          <button
            type="button"
            className={`${buttonStyle} border-brand bg-brand text-white`}
            disabled={busy}
            onClick={() => onDecide('approve')}
          >
            Approve
          </button>
          <button
            type="button"
            className={`${buttonStyle} border-brand text-brand`}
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
          className={`${buttonStyle} mt-3 w-full border-brand text-brand`}
          disabled={busy}
          onClick={() => onDecide(request.status === 'approved' ? 'approve' : 'reject')}
        >
          {busy ? 'Getting the reply…' : 'Try the reply again'}
        </button>
      )}
    </div>
  )
}
