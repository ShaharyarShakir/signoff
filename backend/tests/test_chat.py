import gc
import socket
import time
from threading import Event, Thread
from uuid import uuid4

import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.memory import InMemorySaver

from app import agent, chat
from app.main import app
from app.schemas import ChatRequest, stream_event_adapter
from app.shops import KETTLE
from tests.test_agent import FakeModel, fake_search

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    """A stubbed search, no memory of earlier tests and an empty rate limit."""
    monkeypatch.setattr(agent, "search", fake_search)
    monkeypatch.setattr(chat, "checkpointer", lambda shop_id: InMemorySaver())
    chat.graph.cache_clear()
    chat.recent_chats.clear()
    chat.running.clear()
    yield
    chat.graph.cache_clear()
    chat.recent_chats.clear()
    chat.running.clear()


def use(monkeypatch, model):
    monkeypatch.setattr(chat, "chat_model", lambda *tools: [("Fake", model)])
    return model


def replies(monkeypatch, *texts: str) -> FakeModel:
    return use(monkeypatch, FakeModel(messages=iter(texts)))


def send(message: str = "returns?", session_id: str | None = None) -> list:
    response = client.post(
        "/chat", json={"session_id": session_id or str(uuid4()), "message": message}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    *blocks, rest = response.text.split("\n\n")
    assert rest == ""  # every event ends with a blank line
    assert all(block.startswith("data: ") for block in blocks)
    return [
        stream_event_adapter.validate_json(block.removeprefix("data: "))
        for block in blocks
    ]


def types(events: list) -> list[str]:
    return [event.type for event in events]


def test_a_cited_reply_streams_tokens_then_sources_then_done(monkeypatch):
    replies(monkeypatch, "You have 30 days [2].")

    events = send()

    tokens = [e.text for e in events if e.type == "token"]
    assert len(tokens) > 1
    assert "".join(tokens) == "You have 30 days [2]."
    assert types(events) == ["token"] * len(tokens) + ["sources", "done"]
    # All retrieved chunks, in order, so that [2] is the second one.
    assert [s.file_name for s in events[-2].sources] == ["returns.docx", "shipping.pdf"]
    assert events[-2].sources[1].text == "Second fact for returns?"


def test_other_brackets_still_give_sources(monkeypatch):
    replies(monkeypatch, "You have 30 days【1】.")

    events = send()

    text = "".join(e.text for e in events if e.type == "token")
    assert text == "You have 30 days[1]."
    assert types(events)[-2:] == ["sources", "done"]


@pytest.mark.parametrize(
    "reply", ["The documents do not say.", "See [0].", "See [3].", "Item 1 [a]"]
)
def test_no_sources_without_a_valid_citation(monkeypatch, reply):
    replies(monkeypatch, reply)

    events = send()

    tokens = [e.text for e in events if e.type == "token"]
    assert "".join(tokens) == reply
    assert types(events) == ["token"] * len(tokens) + ["done"]


def test_a_session_remembers_its_earlier_turns(monkeypatch):
    model = replies(monkeypatch, "Hello Sam.", "Sam.", "I do not know.")
    session_id = str(uuid4())

    send("my name is Sam", session_id)
    second = send("what is my name?", session_id)
    send("what is my name?")  # another session

    history = [m.text for m in model.calls[1][1:]]
    assert history == ["my name is Sam", "Hello Sam.", "what is my name?"]
    assert [m.text for m in model.calls[2][1:]] == ["what is my name?"]
    # Earlier replies are not streamed again, and the model never sees the id.
    assert "".join(e.text for e in second if e.type == "token") == "Sam."
    assert session_id not in str(model.calls)


def test_tokens_arrive_while_the_model_is_still_writing(monkeypatch):
    first_token_received = Event()
    waited = []

    class SlowModel(GenericFakeChatModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            for text in ["first ", "second"]:
                # LangChain passes each yielded chunk on to the graph.
                yield ChatGenerationChunk(message=AIMessageChunk(content=text))
                if text == "first ":
                    waited.append(first_token_received.wait(timeout=5))

    use(monkeypatch, SlowModel(messages=iter([])))
    events = chat.reply_events(KETTLE, ChatRequest(session_id=uuid4(), message="hi"))

    assert next(events).text == "first "
    first_token_received.set()
    assert types(list(events)) == ["token", "done"]
    assert waited == [True]


def test_a_disconnect_does_not_freeze_the_server(monkeypatch):
    """Needs a real server: TestClient cannot disconnect in the middle."""
    disconnected = Event()
    finish = Event()

    class SlowModel(GenericFakeChatModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            yield ChatGenerationChunk(message=AIMessageChunk(content="first "))
            disconnected.wait(timeout=5)
            yield ChatGenerationChunk(message=AIMessageChunk(content="second "))
            finish.wait(timeout=5)  # still writing

    async def collect_then_serve(scope, receive, send):
        # Python's garbage collector may run on any thread. Make it run on the
        # event loop, the worst case: there it must not find an open chat.
        if scope["type"] == "http" and scope["path"] == "/health":
            gc.collect()
        await app(scope, receive, send)

    use(monkeypatch, SlowModel(messages=iter([])))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))  # any free port
    sock.listen()  # connections wait until the server starts
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(collect_then_serve, log_level="warning"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()
    try:
        body = {"session_id": str(uuid4()), "message": "hi"}
        with httpx2.stream("POST", f"{url}/chat", json=body, timeout=5) as response:
            assert "first" in next(response.iter_lines())
        time.sleep(0.3)  # the server notices the disconnect
        disconnected.set()
        time.sleep(0.3)
        assert httpx2.get(f"{url}/health", timeout=2).status_code == 200
    finally:
        disconnected.set()
        finish.set()
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@pytest.mark.parametrize(
    "body",
    [
        {"session_id": str(uuid4()), "message": ""},
        {"session_id": str(uuid4()), "message": "x" * 2001},
        {"session_id": "not-a-uuid", "message": "hi"},
        {"message": "hi"},
    ],
)
def test_an_invalid_body_is_refused(body):
    assert client.post("/chat", json=body).status_code == 422


def test_the_rate_limit_is_for_all_sessions_and_lasts_a_minute(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(chat.time, "monotonic", lambda: now[0])
    model = replies(monkeypatch, *["ok"] * 21)

    for _ in range(20):
        send()
    body = {"session_id": str(uuid4()), "message": "hi"}

    now[0] += 59
    assert client.post("/chat", json=body).status_code == 429
    assert len(model.calls) == 20
    now[0] += 1
    assert client.post("/chat", json=body).status_code == 200


def assert_generic_error(events: list) -> None:
    assert types(events).count("error") == 1
    assert types(events)[-1] == "error"
    assert "done" not in types(events)
    assert events[-1].message == "Something went wrong. Please try again."


def test_a_model_failure_gives_a_generic_error(monkeypatch):
    class BrokenModel(GenericFakeChatModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            yield ChatGenerationChunk(message=AIMessageChunk(content="Half [1]"))
            raise RuntimeError("secret internal detail")

    use(monkeypatch, BrokenModel(messages=iter([])))

    events = send()

    assert types(events) == ["token", "error"]
    assert_generic_error(events)


def test_a_search_failure_gives_a_generic_error(monkeypatch):
    def broken_search(shop_id, question):
        raise RuntimeError("database password rejected")

    monkeypatch.setattr(agent, "search", broken_search)
    replies(monkeypatch, "unused")

    events = send()

    assert types(events) == ["error"]
    assert_generic_error(events)


