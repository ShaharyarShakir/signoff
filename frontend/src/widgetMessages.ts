// What the chat in the iframe accepts from the shop's page around it.

type Message = { source: unknown; origin: string; data: unknown }

// The customer token of a message, or null for every message that does not count: one
// that is not from the parent window, or not from a domain of the shop.
export function tokenFromMessage(
  event: Message,
  parent: unknown,
  self: unknown,
  allowedDomains: string[],
): { token: string | null } | null {
  // Outside an iframe, a window is its own parent.
  if (parent === self || event.source !== parent) return null
  // Browsers leave out a default port, so compare in their spelling.
  // The server accepts some domains that no URL can have, such as port 99999.
  const allowed = allowedDomains.some(
    (domain) => URL.canParse(domain) && new URL(domain).origin === event.origin,
  )
  if (!allowed) return null
  const data = event.data as { type?: unknown; token?: unknown } | null
  if (data?.type !== 'signoff:token') return null
  if (data.token !== null && typeof data.token !== 'string') return null
  return { token: data.token }
}

// Whom a token names, only to start a new conversation when that changes. Nothing is
// trusted here: the server checks the token.
export function customerOf(token: string | null): string | null {
  try {
    const payload = token!.split('.')[1].replaceAll('-', '+').replaceAll('_', '/')
    const { sub } = JSON.parse(atob(payload))
    return typeof sub === 'string' ? sub : null
  } catch {
    return null
  }
}
