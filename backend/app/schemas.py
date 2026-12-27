"""The API contract. frontend/src/types.ts mirrors it: change both together.

POST /chat                           ChatRequest      -> event stream
POST /refund-requests/{id}/decision  DecisionRequest  -> event stream

The staff endpoints, with the ones that later steps add, are in docs/v2/api.md.

Session: the browser makes a random session_id once per page load and sends it
in every body. It is also the LangGraph thread_id. Whoever knows it owns the
session, so never put it in a prompt, a log or an error message.

Stream (server-sent events): each event is "data: <json>\\n\\n".
- /chat sends token events, sources at most once, and refund_request when the
  agent asks for a refund.
- [n] in a reply means the nth item (from 1) of the sources event.
- A decision sends refund_request with the new status, then the agent's reply
  as token events.
- The last event is always one done or one error. A chat that pauses for
  approval ends with done.

Errors before the stream starts are normal HTTP errors:
- 404: no such refund request in this session. The reply is the same when it
  belongs to another session.
- 409: a refund request still waits for its decision, or for the reply to it. Or
  another reply of this session is still in progress.
- 422: invalid body.
- 429: rate limit.
- 500: the server cannot read the state of the chat or save the decision.

Decisions:
- Approving checks the refund rules again, in the transaction that updates the
  order. Two sessions can ask for the same order: if it no longer qualifies,
  the request becomes rejected and the agent's reply says why.
- A second decision never changes the status or refunds again. It sends
  refund_request with the existing status, then the agent's reply again, in
  case the first stream broke off. Once the chat has moved on, it sends only
  the status. Then it sends done.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import UUID4, BaseModel, Field, TypeAdapter


class ChatRequest(BaseModel):
    session_id: UUID4
    message: str = Field(min_length=1, max_length=2000)


class DecisionRequest(BaseModel):
    session_id: UUID4
    decision: Literal["approve", "reject"]


class Source(BaseModel):
    file_name: str
    heading: str
    text: str


class RefundRequestOut(BaseModel):
    """What the staff view shows. It leaves out session_id on purpose."""

    id: UUID4
    order_id: int
    item: str
    total_cents: int
    reason: str
    status: Literal["pending", "approved", "rejected"]


class TokenEvent(BaseModel):
    type: Literal["token"] = "token"
    text: str


class SourcesEvent(BaseModel):
    type: Literal["sources"] = "sources"
    sources: list[Source]


class RefundRequestEvent(BaseModel):
    type: Literal["refund_request"] = "refund_request"
    refund_request: RefundRequestOut


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    message: str


StreamEvent = Annotated[
    TokenEvent | SourcesEvent | RefundRequestEvent | DoneEvent | ErrorEvent,
    Field(discriminator="type"),
]
stream_event_adapter: TypeAdapter[StreamEvent] = TypeAdapter(StreamEvent)


# Staff


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class StaffOut(BaseModel):
    """Who is signed in. The page uses it to choose a screen, never to allow anything."""

    email: str
    role: Literal["shop_admin", "platform_admin"]
    shop_id: str | None


class ShopOut(BaseModel):
    id: str
    name: str


class DocumentOut(BaseModel):
    id: UUID4
    file_name: str
    size_bytes: int
    status: Literal["pending", "ready", "failed"]
    uploaded_at: datetime


# An exact origin, as browsers send it: no path, no wildcard, lowercase. It goes into a
# response header, so nothing else may get through. HTTP only for tests on a laptop.
AllowedDomain = Annotated[
    str,
    Field(
        max_length=253,
        pattern=r"^(https://[a-z0-9-]+(\.[a-z0-9-]+)+|http://(localhost|127\.0\.0\.1))(:[0-9]{1,5})?$",
    ),
]


class WidgetOut(BaseModel):
    site_key: str
    allowed_domains: list[AllowedDomain]


class DomainsRequest(BaseModel):
    allowed_domains: list[AllowedDomain] = Field(max_length=20)


class KeyOut(BaseModel):
    """A new key. A secret one is shown only in this reply."""

    key: str
