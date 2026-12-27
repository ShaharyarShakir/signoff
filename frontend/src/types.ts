// The API contract. Mirrors backend/app/schemas.py, which also describes the
// endpoints and the stream rules: change both together.
//
// [n] in a reply means the nth item (from 1) of the `sources` event.

export type ChatRequest = {
  session_id: string
  message: string
}

export type DecisionRequest = {
  session_id: string
  decision: 'approve' | 'reject'
}

export type Source = {
  file_name: string
  heading: string
  text: string
}

export type RefundRequest = {
  id: string
  order_id: number
  item: string
  total_cents: number
  reason: string
  status: 'pending' | 'approved' | 'rejected'
}

export type StreamEvent =
  | { type: 'token'; text: string }
  | { type: 'sources'; sources: Source[] }
  | { type: 'refund_request'; refund_request: RefundRequest }
  | { type: 'done' }
  | { type: 'error'; message: string }

export type LoginRequest = {
  email: string
  password: string
}

// Use the role to choose a screen, never to allow anything: the server checks it.
export type Staff = {
  email: string
  role: 'shop_admin' | 'platform_admin'
  shop_id: string | null
}

export type Shop = {
  id: string
  name: string
}

export type ShopDocument = {
  id: string
  file_name: string
  size_bytes: number
  status: 'pending' | 'ready' | 'failed'
  uploaded_at: string
}

// allowed_domains are exact origins, such as https://shop.example
export type WidgetSettings = {
  site_key: string
  allowed_domains: string[]
}

export type DomainsRequest = {
  allowed_domains: string[]
}

export type NewKey = {
  key: string
}
