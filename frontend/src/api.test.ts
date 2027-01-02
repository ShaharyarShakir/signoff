import { afterEach, describe, expect, it, vi } from 'vitest'
import { restartIfCustomerChanged, streamChat } from './api'

// The words of backend/app/chat.py and of its refund check.
const CUSTOMER_CHANGED = 'This chat belongs to another sign-in. Start a new one.'
const IN_PROGRESS = 'A reply is still in progress.'
const REFUND_OPEN = 'A refund request is still waiting for a decision.'

const refused = (detail: string) => () => Response.json({ detail }, { status: 409 })
const done = () => new Response('data: {"type":"done"}\n\n')

// Sends one message against these replies, in order.
function send(...replies: (() => Response)[]) {
  const fetch = vi.fn(async () => replies.shift()!())
  vi.stubGlobal('fetch', fetch)
  const restart = vi.fn()
  const result = restartIfCustomerChanged(
    () => streamChat({ session_id: 's', message: 'hi' }, () => {}),
    restart,
  )
  return { result, fetch, restart }
}

afterEach(() => vi.unstubAllGlobals())

describe('a 409 reply', () => {
  it('starts a new chat when the customer changed, and sends once more', async () => {
    const { result, fetch, restart } = send(refused(CUSTOMER_CHANGED), done)
    await result
    expect(restart).toHaveBeenCalledOnce()
    expect(fetch).toHaveBeenCalledTimes(2)
  })

  it('does not restart twice', async () => {
    const { result, fetch } = send(refused(CUSTOMER_CHANGED), refused(CUSTOMER_CHANGED))
    await expect(result).rejects.toThrow()
    expect(fetch).toHaveBeenCalledTimes(2)
  })

  it('keeps the chat while a reply is in progress', async () => {
    const { result, fetch, restart } = send(refused(IN_PROGRESS))
    await expect(result).rejects.toThrow('A reply is still in progress. Try again in a moment.')
    expect(restart).not.toHaveBeenCalled()
    expect(fetch).toHaveBeenCalledOnce()
  })

  it('keeps the chat while a refund request is open', async () => {
    const { result, restart } = send(refused(REFUND_OPEN))
    await expect(result).rejects.toThrow('A refund request is still waiting')
    expect(restart).not.toHaveBeenCalled()
  })

  it('keeps the chat when the reply is not JSON', async () => {
    const { result, restart } = send(() => new Response('<html>', { status: 409 }))
    await expect(result).rejects.toThrow()
    expect(restart).not.toHaveBeenCalled()
  })
})
