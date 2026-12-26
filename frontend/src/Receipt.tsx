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

const buttonStyle = 'flex-1 border-2 bg-white px-3 py-1.5 font-semibold disabled:opacity-50 lg:py-2'

export function Receipt({ request, awaitingReply, busy, onDecide }: Props) {
  return (
    <div className="torn mx-auto mt-2 max-w-sm bg-white px-4 pt-3 pb-4 font-mono text-xs text-ink lg:mt-4 lg:pt-5 lg:pb-6 lg:text-sm">
      <h3 className="border-b border-dashed border-slate-400 pb-2 text-center font-semibold">
        KETTLE &amp; CO
        <span className="max-lg:hidden">
          <br />
        </span>{' '}
        REFUND REQUEST
      </h3>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 lg:gap-y-1">
        <dt>Order</dt>
        <dd className="text-right">{request.order_id}</dd>
        <dt>Item</dt>
        <dd className="text-right">{request.item}</dd>
        <dt>Reason</dt>
        <dd className="max-h-12 overflow-y-auto text-right break-words lg:max-h-32">{request.reason}</dd>
      </dl>
      <dl className="mt-2 flex justify-between border-t border-dashed border-slate-400 pt-2 text-base font-semibold lg:text-lg">
        <dt>REFUND</dt>
        <dd>{money.format(request.total_cents / 100)}</dd>
      </dl>

      {/* Always present, so that screen readers announce the change. */}
      <p role="status" className="mt-2 text-center">
        {request.status === 'pending' ? (
          <span className="sr-only">Waiting for a decision</span>
        ) : (
          <span
            className={`inline-block -rotate-6 rounded border-4 border-double px-4 py-0.5 text-xl font-semibold tracking-widest uppercase ${
              request.status === 'approved' ? 'border-green-800 text-green-800' : 'border-red-700 text-red-700'
            }`}
          >
            {request.status}
          </span>
        )}
      </p>

      {request.status === 'pending' && (
        <div className="flex gap-3">
          <button
            type="button"
            className={`${buttonStyle} border-green-800 text-green-800`}
            disabled={busy}
            onClick={() => onDecide('approve')}
          >
            Approve
          </button>
          <button
            type="button"
            className={`${buttonStyle} border-red-700 text-red-700`}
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
          className={`${buttonStyle} mt-3 w-full border-ink`}
          disabled={busy}
          onClick={() => onDecide(request.status === 'approved' ? 'approve' : 'reject')}
        >
          {busy ? 'Getting the reply…' : 'Try the reply again'}
        </button>
      )}
    </div>
  )
}
