"""What tracing sends to Langfuse, caught by an exporter that keeps it in memory."""

import json
from uuid import uuid4

import pytest
from langfuse import Langfuse
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import agent, chat, tracing
from app.schemas import ChatRequest
from app.shops import KETTLE
from tests.test_agent import FakeModel, fake_search
from tests.test_chat import send, types, use
from tests.test_refunds import ask, decide, script, shop  # noqa: F401 (a fixture)

SECRET = "account 0123abcd, ana@example.com"


@pytest.fixture
def sent(monkeypatch):
    """Turn tracing on. Call the result to get everything sent so far."""
    exporter = InMemorySpanExporter()
    clients = []

    def client(**settings):
        clients.append(
            Langfuse(
                **settings,
                span_exporter=exporter,
                tracer_provider=TracerProvider(),
            )
        )

    # Langfuse keeps one client per key, so each test needs its own.
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", f"pk-{uuid4().hex}")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setattr(tracing, "Langfuse", client)
    monkeypatch.setattr(agent, "search", fake_search)
    tracing.tracers.cache_clear()

    def spans():
        clients[0].flush()
        return exporter.get_finished_spans()

    yield spans
    tracing.tracers.cache_clear()
    for c in clients:
        c.shutdown()


@pytest.fixture
def memory_chat(monkeypatch):
    monkeypatch.setattr(chat, "checkpointer", lambda shop_id: InMemorySaver())
    chat.graph.cache_clear()
    chat.recent_chats.clear()
    yield
    chat.graph.cache_clear()


def everything(spans) -> str:
    return "\n".join(span.to_json() for span in spans)


def test_a_chat_is_one_trace_without_the_email_or_the_session_id(
    monkeypatch, memory_chat, sent
):
    use(monkeypatch, FakeModel(messages=iter(["You have 30 days [1].", "Yes."])))
    session_id = str(uuid4())

    assert types(send("I am ana@example.com, returns?", session_id))[-1] == "done"
    first = sent()
    assert types(send("sure?", session_id))[-1] == "done"

    assert {"retrieve", "answer"} <= {span.name for span in first}
    assert len({span.context.trace_id for span in first}) == 1
    assert len({span.context.trace_id for span in sent()}) == 2
    text = everything(sent())
    assert "You have 30 days [1]." in text
    assert "I am [email], returns?" in text
    assert "ana@example.com" not in text
    assert session_id not in text
    # Both turns belong to one session in Langfuse.
    assert len({s.attributes.get("session.id") for s in sent()} - {None}) == 1


def test_unusual_addresses_are_hidden_and_the_json_stays_valid(
    monkeypatch, memory_chat, sent
):
    use(monkeypatch, FakeModel(messages=iter(["Hello."])))

    send("Order 1001\nana@example.com, jürgen@example.com, ana@müller.de")

    text = everything(sent())
    for part in ("ana@", "rgen@", "example.com", "ller.de"):
        assert part not in text
    root = next(span for span in sent() if span.name == "chat")
    sent_input = json.loads(root.attributes["langfuse.observation.input"])
    hidden = "Order 1001\n[email], [email], [email]"
    assert hidden in json.dumps(sent_input, ensure_ascii=False).replace("\\n", "\n")


def test_a_visitor_who_leaves_ends_the_trace(monkeypatch, memory_chat, sent):
    use(monkeypatch, FakeModel(messages=iter(["You have 30 days."])))
    events = chat.reply_events(KETTLE, ChatRequest(session_id=uuid4(), message="hi"))

    next(events)
    events.close()

    assert "chat" in {span.name for span in sent()}
    [tracer] = tracing.tracers()
    assert not tracer._runs  # nothing stays in memory
    assert not tracer._run_states


def test_an_error_sends_only_its_type(monkeypatch, memory_chat, sent):
    def broken_search(shop_id, question):
        raise ConnectionError(SECRET)

    monkeypatch.setattr(agent, "search", broken_search)
    use(monkeypatch, FakeModel(messages=iter([])))

    assert types(send()) == ["error"]

    text = everything(sent())
    assert "ConnectionError" in text
    assert "0123abcd" not in text


def test_a_refund_and_its_approval_share_a_session(monkeypatch, shop, sent):  # noqa: F811
    script(monkeypatch, [ask()], "It is approved.")
    session_id = str(uuid4())

    pending = next(e for e in send("Refund it", session_id) if e.type == "refund_request")
    decide(pending.refund_request.id, session_id)

    spans = sent()
    assert "request_refund" in {span.name for span in spans}
    # Two traces, so the wait for a person does not count as a slow reply.
    assert len({span.context.trace_id for span in spans}) == 2
    assert len({s.attributes.get("session.id") for s in spans} - {None}) == 1
    text = everything(spans)
    assert "It is approved." in text
    assert "ana@example.com" not in text
    assert session_id not in text


def test_without_keys_nothing_is_traced(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")  # as in .env.example
    assert tracing.tracers() == []


def test_a_broken_langfuse_does_not_break_the_chat(monkeypatch, memory_chat):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", f"pk-{uuid4().hex}")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://127.0.0.1:9")  # nobody listens
    monkeypatch.setattr(agent, "search", fake_search)
    use(monkeypatch, FakeModel(messages=iter(["Hello.", "Hello again."])))

    assert types(send())[-1] == "done"
    [tracer] = tracing.tracers()  # it was on
    tracer._langfuse_client.flush()  # tries to send, and fails
    assert types(send())[-1] == "done"

    tracer._langfuse_client.shutdown()
