"""The chain of chat providers: the real model classes, with faked HTTP replies."""

import json
import logging
from functools import partial
from uuid import uuid4

import httpx2
import pytest

from app import agent, chat
from app.schemas import ChatRequest
from app.shops import KETTLE
from tests.test_chat import (  # noqa: F401
    assert_generic_error,
    clean,
    client,
    send,
    types,
)

VARIABLES = {
    "CLOUDFLARE_ACCOUNT_ID": "account-123",
    "CLOUDFLARE_API_TOKEN": "cloudflare-secret",
    "CLOUDFLARE_MODEL": "cloudflare-model",
    "GROQ_API_KEY": "groq-secret",
    "GROQ_MODEL": "groq-model",
    "OPENROUTER_API_KEY": "openrouter-secret",
    "OPENROUTER_MODEL": "openrouter-model",
}
CLOUDFLARE = "api.cloudflare.com"
GROQ = "api.groq.com"
OPENROUTER = "openrouter.ai"

# The pieces of a streamed reply.
TOOL_CALL = {
    "tool_calls": [
        {
            "index": 0,
            "id": "call-1",
            "type": "function",
            "function": {"name": "lookup_order", "arguments": '{"order_id": 1}'},
        }
    ]
}
ROLE = {"role": "assistant", "content": ""}
REASONING = {"content": "", "reasoning": "secret thoughts", "reasoning_content": "hm"}
ERROR = {"error": {"message": "overloaded for account-123", "code": 502}}


def stream(*pieces: dict) -> httpx2.Response:
    """A 200 reply with server-sent events. ERROR is an error inside the stream."""
    events = []
    for piece in pieces:
        if "error" not in piece:
            choice = {"index": 0, "delta": piece, "finish_reason": None}
            piece = {
                "id": "1",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": "m",
                "choices": [choice],
            }
        events.append(f"data: {json.dumps(piece)}\n\n")
    return httpx2.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content="".join(events) + "data: [DONE]\n\n",
    )


def text(content: str) -> dict:
    return {"content": content}


def down() -> httpx2.Response:
    return httpx2.Response(500, json={"error": {"message": "account-123 is down"}})


@pytest.fixture
def providers(monkeypatch):
    """Sets all variables. Put a reply per host into `replies`; see `requests`."""
    for name, value in VARIABLES.items():
        monkeypatch.setenv(name, value)

    class Providers:
        replies = {}
        requests = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        Providers.requests.append(request)
        return Providers.replies[request.url.host]()

    client = httpx2.Client(transport=httpx2.MockTransport(handle))
    monkeypatch.setattr(
        agent, "ChatOpenAI", partial(agent.ChatOpenAI, http_client=client)
    )
    return Providers


def hosts(providers) -> list[str]:
    return [request.url.host for request in providers.requests]


def answer(events: list) -> str:
    return "".join(e.text for e in events if e.type == "token")


def test_each_provider_is_tried_once_in_order_with_its_settings(providers):
    providers.replies = {CLOUDFLARE: down, GROQ: down, OPENROUTER: down}

    events = send()

    assert types(events) == ["error"]
    assert_generic_error(events)
    assert [str(r.url) for r in providers.requests] == [
        "https://api.cloudflare.com/client/v4/accounts/account-123/ai/v1/chat/completions",
        "https://api.groq.com/openai/v1/chat/completions",
        "https://openrouter.ai/api/v1/chat/completions",
    ]
    bodies = [json.loads(r.content) for r in providers.requests]
    assert [b["model"] for b in bodies] == [
        "cloudflare-model",
        "groq-model",
        "openrouter-model",
    ]
    assert [b["max_completion_tokens"] for b in bodies] == [600] * 3
    assert [r.headers["authorization"] for r in providers.requests] == [
        "Bearer cloudflare-secret",
        "Bearer groq-secret",
        "Bearer openrouter-secret",
    ]
    for _, model in agent.chat_model():
        assert model.request_timeout == 20


@pytest.mark.parametrize(
    "failure",
    [
        down,
        lambda: stream(ERROR),
        lambda: stream(ROLE, ERROR),
        lambda: stream(ROLE, REASONING, ERROR),
    ],
    ids=["http error", "stream error", "after the role", "after the reasoning"],
)
def test_the_next_provider_answers_if_one_fails_before_any_text(providers, failure):
    providers.replies = {
        CLOUDFLARE: failure,
        GROQ: lambda: stream(ROLE, REASONING, text("Hello "), text("[1].")),
    }

    events = send()

    assert hosts(providers) == [CLOUDFLARE, GROQ]
    # Only the text: no empty tokens and no reasoning.
    assert [e.text for e in events if e.type == "token"] == ["Hello ", "[1]."]
    assert types(events) == ["token", "token", "sources", "done"]


def test_a_failure_after_the_first_text_does_not_start_another_answer(providers):
    providers.replies = {CLOUDFLARE: lambda: stream(ROLE, text("Half"), ERROR)}

    events = send()

    assert hosts(providers) == [CLOUDFLARE]
    assert types(events) == ["token", "error"]
    assert answer(events) == "Half"
    assert_generic_error(events)


def test_the_next_provider_answers_if_one_sends_no_text(providers, caplog):
    providers.replies = {
        CLOUDFLARE: lambda: stream(ROLE, REASONING),
        GROQ: lambda: stream(ROLE, text("Hello.")),
    }

    events = send()

    assert hosts(providers) == [CLOUDFLARE, GROQ]
    assert answer(events) == "Hello."
    assert types(events)[-1] == "done"
    assert "Chat provider Cloudflare sent no text" in caplog.text


def test_if_no_provider_sends_text_there_is_one_error(providers):
    empty = lambda: stream(ROLE, REASONING)  # noqa: E731
    providers.replies = {CLOUDFLARE: empty, GROQ: empty, OPENROUTER: empty}

    events = send()

    assert hosts(providers) == [CLOUDFLARE, GROQ, OPENROUTER]
    assert types(events) == ["error"]
    assert_generic_error(events)


def test_a_tool_call_without_text_is_a_reply(providers):
    """Then the next provider is not asked."""
    replies = iter([stream(ROLE, TOOL_CALL), stream(ROLE, text("Which email?"))])
    providers.replies = {CLOUDFLARE: lambda: next(replies)}

    events = send()

    # Once for the tool call, and once with its result.
    assert hosts(providers) == [CLOUDFLARE, CLOUDFLARE]
    assert types(events) == ["token", "done"]


@pytest.mark.parametrize(
    ("missing", "used"),
    [
        ("CLOUDFLARE_ACCOUNT_ID", [GROQ, OPENROUTER]),
        ("CLOUDFLARE_API_TOKEN", [GROQ, OPENROUTER]),
        ("CLOUDFLARE_MODEL", [GROQ, OPENROUTER]),
        ("GROQ_API_KEY", [CLOUDFLARE, OPENROUTER]),
        ("GROQ_MODEL", [CLOUDFLARE, OPENROUTER]),
        ("OPENROUTER_API_KEY", [CLOUDFLARE, GROQ]),
        ("OPENROUTER_MODEL", [CLOUDFLARE, GROQ]),
    ],
)
def test_a_provider_with_a_missing_variable_is_skipped(
    providers, monkeypatch, missing, used
):
    monkeypatch.delenv(missing)
    providers.replies = {CLOUDFLARE: down, GROQ: down, OPENROUTER: down}

    send()

    assert hosts(providers) == used


def test_without_any_provider_the_log_says_why(providers, monkeypatch, caplog):
    for name in VARIABLES:
        monkeypatch.delenv(name)

    body = {"session_id": str(uuid4()), "message": "hi"}
    response = client.post("/chat", json=body)

    assert response.status_code == 500
    assert response.json() == {"detail": chat.ERROR_MESSAGE}
    assert "No chat provider is set" in caplog.text


def test_the_log_names_the_provider_and_nothing_private(providers, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    caplog.set_level(logging.INFO)
    providers.replies = {CLOUDFLARE: down, GROQ: down, OPENROUTER: down}
    session_id = str(uuid4())

    send("my private question", session_id)

    for provider in ["Cloudflare", "Groq", "OpenRouter"]:
        assert f"Chat provider {provider} failed: OpenAIAPIError" in caplog.text
    for private in ["account-123", "secret", session_id, "private question"]:
        assert private not in caplog.text


def broken_call() -> dict:
    call = TOOL_CALL["tool_calls"][0]
    function = {"name": "lookup_order", "arguments": "order 1"}
    return {"tool_calls": [call | {"function": function}]}


def test_a_broken_tool_call_goes_to_the_next_provider(providers):
    providers.replies = {
        CLOUDFLARE: lambda: stream(ROLE, broken_call()),
        GROQ: lambda: stream(ROLE, text("Hello.")),
    }

    assert types(send()) == ["token", "done"]
    assert hosts(providers) == [CLOUDFLARE, GROQ]


def test_a_broken_tool_call_after_text_does_not_spoil_the_next_turn(providers):
    session_id = str(uuid4())
    providers.replies = {CLOUDFLARE: lambda: stream(text("One moment."), broken_call())}
    assert types(send("hi", session_id)) == ["token", "error"]

    providers.replies = {CLOUDFLARE: lambda: stream(ROLE, text("Hello."))}
    assert types(send("hi again", session_id)) == ["token", "done"]
    messages = json.loads(providers.requests[-1].content)["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "user"]


def test_every_provider_gets_the_tools_without_the_session(providers):
    providers.replies = {CLOUDFLARE: down, GROQ: down, OPENROUTER: down}

    send()

    assert hosts(providers) == [CLOUDFLARE, GROQ, OPENROUTER]
    for request in providers.requests:
        tools = [t["function"] for t in json.loads(request.content)["tools"]]
        assert {t["name"]: set(t["parameters"]["properties"]) for t in tools} == {
            "lookup_order": {"order_id", "email"},
            "request_refund": {"order_id", "email", "reason"},
        }


@pytest.mark.parametrize(
    ("visitor", "offered"),
    [
        (
            chat.DEMO,
            {
                "lookup_order": ["order_id", "email"],
                "request_refund": ["order_id", "email", "reason"],
            },
        ),
        (chat.Visitor("anonymous"), None),
        (chat.Visitor("customer", "ana@example.com"), {"lookup_order": ["order_id"]}),
    ],
    ids=["demo", "anonymous", "customer"],
)
def test_the_model_is_offered_only_the_tools_of_the_chat(providers, visitor, offered):
    providers.replies = {CLOUDFLARE: lambda: stream(ROLE, text("Hello."))}
    request = ChatRequest(session_id=uuid4(), message="hi")

    assert types(list(chat.reply_events(KETTLE, request, visitor)))[-1] == "done"

    body = json.loads(providers.requests[0].content)
    if offered is None:
        assert "tools" not in body
        return
    functions = [tool["function"] for tool in body["tools"]]
    assert {f["name"]: list(f["parameters"]["properties"]) for f in functions} == offered
