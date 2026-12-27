# API of version 2

The shapes that steps 3 to 6 build. An endpoint marked "step 2" exists. The tables and shapes of steps 3 and 4 exist too, without behaviour. If a step needs another shape, change this file first, in its own PR (`docs/parallel.md`).

## Who is asking

| Caller | Proves it with | The server takes from it |
|---|---|---|
| Staff | Login cookie `__Host-staff` | Role, and the shop of a shop admin |
| Visitor of a shop's site | Header `X-Site-Key` | The shop |
| Signed-in customer | Also `Authorization: Bearer <token>`, signed by the shop's server | Customer id. Its shop must be the shop of the site key |

- A shop id in a path, query, body or header never chooses the shop. Only `/platform` endpoints name a shop.
- Staff pages call `/api/...` on the site's own address. Netlify forwards it to the backend without the `/api`. The chat calls the backend directly, because Netlify stops waiting after 26 seconds.
- A sleeping backend needs about a minute to start, longer than Netlify waits. So the login page first calls `GET /health` on the backend's own address, and shows the form when it answers.
- A `session_id` is a secret: whoever knows it owns the chat. It never goes into a path or query, because those are logged, and staff never see it.
- Errors are `{"detail": "..."}`, but for 422 `detail` is a list. 401: not signed in, or an unknown site key or bad customer token. 403: wrong role, or an origin that is not allowed. 404: not there, or in another shop, with the same reply. 409: not possible in this state. 422: invalid body. 429: over a limit.

## Logins (step 2)

| Endpoint | Body | Reply |
|---|---|---|
| `POST /auth/login` | `{email, password}` | `Staff`, and the cookie |
| `POST /auth/logout` | | 204 |
| `GET /auth/me` | | `Staff` |

`Staff`: `{email, role: "shop_admin" or "platform_admin", shop_id or null}`

## Shop dashboard, role `shop_admin`

| Endpoint | Body | Reply | Step |
|---|---|---|---|
| `GET /shop/refund-requests` | | List of `RefundRequest`, pending first | 2 |
| `POST /shop/refund-requests/{id}/decision` | `{decision: "approve" or "reject"}` | `RefundRequest`. A second decision changes nothing and returns the first result | 5 |
| `GET /shop/documents` | | List of `Document` | 3 |
| `POST /shop/documents` | Multipart, field `file` | 202 and `Document`. 413: over 5 MB. 415: not PDF, DOCX or MD | 3 |
| `DELETE /shop/documents/{id}` | | 204. Also deletes its chunks | 3 |
| `GET /shop/widget` | | `{site_key, allowed_domains}` | 4 |
| `PUT /shop/widget/domains` | `{allowed_domains: [...]}` | As above | 4 |
| `POST /shop/keys/{kind}/rotate` | | `{key}`. `kind`: `site`, `customer_token` or `order_api`. The last two are secret and shown only this once | 4, 5 |
| `GET /shop/order-api` | | `{base_url or null}` | 5 |
| `PUT /shop/order-api` | `{base_url}` | As above. 422: not HTTPS, or a private address | 5 |
| `GET /shop/chats` | | List of `{id, started_at, message_count}` | 6 |
| `GET /shop/chats/{id}` | | `{id, messages: [{role: "customer" or "agent", text}]}` | 6 |
| `GET /shop/usage` | | `{month, chats, chat_limit}` | 6 |

- `RefundRequest`: as in `backend/app/schemas.py`
- The `id` of a chat is made for the dashboard. It is never the `session_id`, so the tables need a row per chat with its own id and `started_at`.
- `Document`: `{id, file_name, size_bytes, status: "pending", "ready" or "failed", uploaded_at}`. While the worker reads a file, it is still `pending`.
- `allowed_domains`: at most 20 exact origins, such as `https://shop.example`. No path and no wildcard. HTTP only for `localhost` and `127.0.0.1`.

## Platform dashboard, role `platform_admin`

| Endpoint | Body | Reply | Step |
|---|---|---|---|
| `GET /platform/shops` | | List of `{id, name}`. Step 6 adds `suspended`, `chats` and `chat_limit` | 2 |
| `PATCH /platform/shops/{id}` | `{suspended?, chat_limit?}` | The changed shop | 6 |

## Widget (step 4)

| Endpoint | Reply |
|---|---|
| `GET /widget?site_key=...` | The HTML page for the iframe. Its `frame-ancestors` header lists the shop's `allowed_domains`, so a browser shows it only on those sites. 404: unknown site key |
| `GET /widget.js` | The script for the shop's site. It adds the iframe |

- `widget.js` adds the iframe. The page inside it comes from the backend, because Netlify cannot send a different header for each shop.
- The chat's requests come from the iframe, so their origin is the backend's own address, not the shop's site. `/chat` accepts that origin and the demo page's, and no other. It cannot check the shop's domain: `frame-ancestors` does that.
- The shop's page gives the customer token to the iframe with `postMessage`. The iframe accepts a message only from its parent window and from an allowed domain. `widget.js` sends the token only to the backend's origin, never to `*`.

## Chat

| Endpoint | Body | Reply | Step |
|---|---|---|---|
| `POST /chat` | `{session_id, message}` | Event stream, as now | 4 adds the site key and token |
| `POST /chat/resume` | `{session_id}` | Event stream, or an error. See below | 5 |

What `POST /chat` allows from step 4:

| The request has | The chat can use |
|---|---|
| No site key and no token | Everything, as in version 1, but only for Kettle & Co. This is the public demo page, until step 5 |
| A site key | The shop's documents. No tools |
| A site key and a customer token | Also `lookup_order`, only for the orders of that customer. `request_refund` waits for step 5: until then a visitor could approve their own refund |

- The customer token is a JWT, signed with HS256 and the shop's secret. It has `sub` (the customer), `shop`, `iat` and `exp`, and lives 15 minutes at most. The orders of the demo shops have no customer id, so there `sub` is the email address of the order.
- A bad token, or a token without a site key, gets 401, never a chat without a customer.
- The first message of a chat fixes its customer, or that it has none. Any other customer gets 409, and so does a chat without a customer that gets one. The widget then starts a new `session_id`. A renewed token with the same `sub` continues the chat.

In version 1 the visitor decides, and the reply runs in the same request. From step 5, staff decide in the dashboard and do not know the customer's `session_id`. So the decision only saves the result, and the customer's page asks for the reply with `resume` until it gets one:

| `POST /chat/resume` when | Reply |
|---|---|
| Staff have decided | Stream: `refund_request` with the new status, the agent's reply, `done` |
| The reply was already sent | The same stream again, without a new model call |
| Staff have not decided yet | 200 and a stream with `refund_request` (still `pending`) and `done`. Ask again in 5 seconds |
| A reply of this chat is in progress | 409 |
| The chat has no refund request | 404 |

It does not count towards the limit of chats per minute, which all visitors share. Step 5 gives it a limit per chat.

`POST /refund-requests/{id}/decision` lets a visitor approve their own refund, for the public demo. It works only for Kettle & Co, and step 5 removes it.
