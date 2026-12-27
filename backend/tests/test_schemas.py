from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import ChatRequest, DomainsRequest, stream_event_adapter

REFUND_REQUEST = {
    "id": str(uuid4()),
    "order_id": 1001,
    "item": "Electric kettle",
    "total_cents": 4500,
    "reason": "Changed my mind",
    "status": "pending",
}


@pytest.mark.parametrize(
    "event",
    [
        {"type": "token", "text": "Hi"},
        {"type": "sources", "sources": [{"file_name": "a.pdf", "heading": "A", "text": "B"}]},
        {"type": "refund_request", "refund_request": REFUND_REQUEST},
        {"type": "done"},
        {"type": "error", "message": "Something went wrong"},
    ],
)
def test_each_event_keeps_its_shape(event):
    parsed = stream_event_adapter.validate_python(event)
    assert parsed.model_dump(mode="json") == event


def test_unknown_event_is_rejected():
    with pytest.raises(ValidationError):
        stream_event_adapter.validate_python({"type": "surprise"})


@pytest.mark.parametrize("message", ["", "x" * 2001])
def test_chat_message_length_is_limited(message):
    with pytest.raises(ValidationError):
        ChatRequest(session_id=uuid4(), message=message)


@pytest.mark.parametrize(
    "domain",
    ["https://shop.example", "https://a.b-c.example:8443", "http://localhost:5174"],
)
def test_an_exact_origin_is_an_allowed_domain(domain):
    assert DomainsRequest(allowed_domains=[domain]).allowed_domains == [domain]


@pytest.mark.parametrize(
    "domain",
    [
        "shop.example",
        "http://shop.example",
        "https://*.example",
        "https://shop.example/",
        "https://Shop.example",
        "https://shop.example\n",
        "https://shop.example; script-src *",
        "https://shop.example https://evil.example",
        "https://user@shop.example",
        "http://localhost.evil.example",
        "null",
        "*",
    ],
)
def test_anything_else_is_not(domain):
    with pytest.raises(ValidationError):
        DomainsRequest(allowed_domains=[domain])
