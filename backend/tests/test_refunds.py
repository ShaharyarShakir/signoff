"""The refund rules and the approval flow, on a temporary Postgres."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Event, Timer
from uuid import UUID, uuid4

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import agent, chat, checkpoints, library_tables, refunds
from app.models import Order, RefundRequest
from app.schemas import RefundRequestOut
from app.seed import seed
from app.shops import FERN, KETTLE, thread_id
from tests.test_agent import fake_search
from tests.test_chat import client, send, types, use

TODAY = date(2026, 6, 30)


class ScriptedModel(GenericFakeChatModel):
    """Each reply is a text, a list of (tool, arguments), or an error to raise."""

    script: list
    calls: list = []

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        reply = self.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            yield ChatGenerationChunk(message=AIMessageChunk(content=reply))
            return
        chunks = [
            {"name": name, "args": json.dumps(args), "id": str(uuid4()), "index": i}
            for i, (name, args) in enumerate(reply)
        ]
        yield ChatGenerationChunk(
            message=AIMessageChunk(content="", tool_call_chunks=chunks)
        )


def ask(order_id=1001, email="ana@example.com", reason="Changed my mind"):
    args = {"order_id": order_id, "email": email, "reason": reason}
    return ("request_refund", args)


@pytest.fixture
def shop(database, monkeypatch):
    """Seeded orders, the real checkpointer and a fresh server."""
    seed()
    monkeypatch.setattr(agent, "search", fake_search)
    restart()
    library_tables.set_up()
    yield database
    restart()


def restart() -> None:
    """Forget everything that is only in memory, like a server restart."""
    if checkpoints.checkpointer.cache_info().currsize:
        for shop_id in (KETTLE, FERN):
            checkpoints.checkpointer(shop_id).conn.close()
    checkpoints.checkpointer.cache_clear()
    chat.graph.cache_clear()
    chat.recent_chats.clear()
    chat.running.clear()


def script(monkeypatch, *replies) -> ScriptedModel:
    return use(monkeypatch, ScriptedModel(messages=iter([]), script=list(replies)))


def post_decision(request_id, session_id, decision="approve"):
    return client.post(
        f"/refund-requests/{request_id}/decision",
        json={"session_id": session_id, "decision": decision},
    )


def decide(request_id, session_id, decision="approve") -> list[dict]:
    response = post_decision(request_id, session_id, decision)
    assert response.status_code == 200
    return [
        json.loads(block.removeprefix("data: "))
        for block in response.text.split("\n\n")
        if block
    ]


def text_of(events: list[dict]) -> str:
    return "".join(e["text"] for e in events if e["type"] == "token")


def order_status(database, order_id=1001) -> str:
    with Session(database) as session:
        return session.get(Order, (KETTLE, order_id)).status


def request_statuses(database) -> list[str]:
    with Session(database) as session:
        return sorted(session.scalars(select(RefundRequest.status)))


# The rules


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({}, None),
        ({"delivered_on": TODAY - timedelta(days=30)}, None),
        ({"delivered_on": TODAY - timedelta(days=31)}, "more than 30 days ago"),
        ({"status": "shipped", "delivered_on": None}, "not been delivered"),
        ({"is_sale_item": True}, "Sale items"),
        ({"status": "refunded"}, "already refunded"),
    ],
)
def test_the_refund_rules(changes, problem):
    order = {"status": "delivered", "is_sale_item": False, "delivered_on": TODAY}
    result = refunds.refund_problem(Order(**order | changes), TODAY)
    assert result is None if problem is None else problem in result


@pytest.mark.parametrize(
    ("order_id", "email", "problem"),
    [
        (1002, "ben@example.com", "This order was delivered more than 30 days ago."),
        (1003, "cam@example.com", "Sale items cannot be returned."),
        (1004, "dee@example.com", "This order has not been delivered yet."),
        (1005, "eli@example.com", "This order was already refunded."),
        (1001, "ben@example.com", refunds.NO_MATCH),
        (9999, "ana@example.com", refunds.NO_MATCH),
    ],
)
def test_a_refused_refund_creates_no_request(shop, order_id, email, problem):
    result = refunds.request_refund(KETTLE, uuid4(), order_id, email, "Why not")
    assert result == refunds.NO_REQUEST + problem
    assert request_statuses(shop) == []


def test_an_order_is_shown_only_with_its_own_email(shop):
    shown = refunds.describe_order(KETTLE, 1001, " Ana@Example.com ")
    assert "Electric kettle, $45.00" in shown
    assert "can be requested" in shown
    assert "arrival date and shipping method are not known" in refunds.describe_order(
        KETTLE, 1004, "dee@example.com"
    )
    # The same words for a wrong email and a wrong number.
    assert refunds.describe_order(KETTLE, 1001, "ben@example.com") == refunds.NO_MATCH
    assert refunds.describe_order(KETTLE, 9999, "ben@example.com") == refunds.NO_MATCH


# Decisions


def test_two_sessions_cannot_both_refund_an_order(shop):
    sessions = [uuid4(), uuid4()]
    requests = [
        refunds.request_refund(KETTLE, s, 1001, "ana@example.com", "Mine") for s in sessions
    ]
    assert all(isinstance(r, RefundRequestOut) for r in requests)

    with ThreadPoolExecutor() as pool:
        decisions = list(
            pool.map(
                lambda r, s: refunds.decide(KETTLE, r.id, s, "approve"), requests, sessions
            )
        )

    assert sorted(d.request.status for d in decisions) == ["approved", "rejected"]
    [refused] = [d for d in decisions if d.request.status == "rejected"]
    assert "already refunded" in refused.message
    assert order_status(shop) == "refunded"


def test_the_first_decision_is_final(shop):
    session = uuid4()
    request = refunds.request_refund(KETTLE, session, 1001, "ana@example.com", "Mine")
    assert refunds.decide(KETTLE, request.id, session, "reject").request.status == "rejected"
    assert refunds.decide(KETTLE, request.id, session, "approve").request.status == "rejected"
    assert order_status(shop) == "delivered"


# The whole flow


def start_refund(monkeypatch, *replies) -> tuple[ScriptedModel, str, dict]:
    model = script(monkeypatch, [ask()], *replies)
    session = str(uuid4())
    events = send("Refund order 1001 please", session)
    assert types(events) == ["refund_request", "token", "done"]
    assert events[1].text == chat.WAITING_MESSAGE
    return model, session, json.loads(events[0].refund_request.model_dump_json())


def test_approval_refunds_once_and_survives_a_restart(shop, monkeypatch):
    model, session, request = start_refund(monkeypatch, "It is approved.", "Bye.")
    assert request["status"] == "pending"
    assert request["item"] == "Electric kettle"
    assert order_status(shop) == "delivered"  # nothing happens before the decision
    restart()

    events = decide(request["id"], session)

    assert [e["type"] for e in events] == ["refund_request", "token", "done"]
    assert events[0]["refund_request"]["status"] == "approved"
    assert text_of(events) == "It is approved."
    assert order_status(shop) == "refunded"
    assert "approved the refund of $45.00" in model.calls[1][-1].text
    assert "First fact" not in model.calls[1][0].text  # nothing to cite

    # A second approval changes nothing and does not ask the model again. It only
    # repeats the reply, which the visitor may have missed.
    assert decide(request["id"], session) == events
    assert len(model.calls) == 2
    assert request_statuses(shop) == ["approved"]

    assert types(send("thanks", session)) == ["token", "done"]  # the chat goes on
    again = decide(request["id"], session)
    assert [e["type"] for e in again] == ["refund_request", "done"]


def test_a_rejection_refunds_nothing(shop, monkeypatch):
    model, session, request = start_refund(monkeypatch, "It was rejected.")

    events = decide(request["id"], session, "reject")

    assert events[0]["refund_request"]["status"] == "rejected"
    assert "rejected the request" in model.calls[1][-1].text
    assert order_status(shop) == "delivered"


def test_an_order_that_no_longer_qualifies_is_rejected(shop, monkeypatch):
    model, session, request = start_refund(monkeypatch, "Sorry.")
    other = uuid4()
    first = refunds.request_refund(KETTLE, other, 1001, "ana@example.com", "Mine")
    refunds.decide(KETTLE, first.id, other, "approve")

    events = decide(request["id"], session)

    assert events[0]["refund_request"]["status"] == "rejected"
    assert "already refunded" in model.calls[1][-1].text


def test_a_lost_reply_can_be_fetched_again(shop, monkeypatch):
    broken = RuntimeError("provider down")
    _, session, request = start_refund(monkeypatch, broken, "It is approved.")

    first = decide(request["id"], session)
    assert [e["type"] for e in first] == ["refund_request", "error"]
    assert order_status(shop) == "refunded"
    body = {"session_id": session, "message": "hello?"}
    assert client.post("/chat", json=body).status_code == 409

    # The answer to the retry does not matter: the decision is made.
    second = decide(request["id"], session, "reject")
    assert second[0]["refund_request"]["status"] == "approved"
    assert text_of(second) == "It is approved."
    assert [e["type"] for e in second][-1] == "done"


def test_another_session_cannot_decide(shop, monkeypatch):
    _, session, request = start_refund(monkeypatch)

    assert post_decision(request["id"], str(uuid4())).status_code == 404
    assert post_decision(str(uuid4()), session).status_code == 404
    assert request_statuses(shop) == ["pending"]
    # A refused decision does not block the session.
    assert chat.running == set()


def test_no_chat_while_a_request_waits(shop, monkeypatch):
    model, session, _ = start_refund(monkeypatch)
    body = {"session_id": session, "message": "hello?"}
    assert client.post("/chat", json=body).status_code == 409
    assert len(model.calls) == 1


def test_one_turn_at_a_time(shop, monkeypatch):
    script(monkeypatch, "Hi.")
    session = uuid4()
    chat.start_turn(thread_id(KETTLE, session))
    body = {"session_id": str(session), "message": "hello"}
    assert client.post("/chat", json=body).status_code == 409
    assert post_decision(str(uuid4()), str(session)).status_code == 409
    chat.end_turn(thread_id(KETTLE, session))
    assert client.post("/chat", json=body).status_code == 200


def test_a_visitor_who_leaves_does_not_block_the_session(shop, monkeypatch):
    script(monkeypatch, "Hi.")
    session = uuid4()
    chat.start_turn(thread_id(KETTLE, session))
    events = chat.reply_events(KETTLE, chat.ChatRequest(session_id=session, message="hello"))
    next(events)
    events.close()
    assert chat.running == set()


@pytest.mark.parametrize("path", ["chat", "decision"])
def test_a_visitor_who_leaves_before_the_reply_starts(shop, monkeypatch, path):
    if path == "chat":
        script(monkeypatch, "Hi.")
        session = str(uuid4())
        body = chat.ChatRequest(session_id=session, message="hello")
        response = chat.chat(body, KETTLE)
    else:
        _, session, request = start_refund(monkeypatch, "It is approved.")
        body = chat.DecisionRequest(session_id=session, decision="approve")
        response = chat.decide_refund(UUID(request["id"]), body, KETTLE)
    assert len(chat.running) == 1

    response.background.func()  # what the server runs after a disconnect

    assert chat.running == set()
    if path == "decision":
        assert text_of(decide(request["id"], session)) == "It is approved."


def test_a_visitor_who_leaves_during_the_reply_to_a_decision(shop, monkeypatch):
    left = Event()

    class SlowModel(ScriptedModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            if messages[-1].type != "tool":  # the request itself
                yield from super()._stream(messages)
                return
            yield ChatGenerationChunk(message=AIMessageChunk(content="It is "))
            left.wait(timeout=5)
            yield ChatGenerationChunk(message=AIMessageChunk(content="approved."))

    use(monkeypatch, SlowModel(messages=iter([]), script=[[ask()]]))
    session = uuid4()
    [event, _, _] = send("Refund order 1001 please", str(session))
    request = event.refund_request
    chat.start_turn(thread_id(KETTLE, session))
    decision = refunds.decide(KETTLE, request.id, session, "approve")
    thread = thread_id(KETTLE, session)
    events = chat.finish(chat.decision_events(decision, thread), thread)
    assert next(events).refund_request.status == "approved"
    assert next(events).text == "It is "
    Timer(0.2, left.set).start()  # closing waits for the model
    events.close()
    assert chat.running == set()

    again = decide(str(request.id), str(session))

    assert again[0]["refund_request"]["status"] == "approved"
    assert text_of(again) == "It is approved."
    assert again[-1]["type"] == "done"
    assert order_status(shop) == "refunded"


def test_only_one_refund_per_message(shop, monkeypatch):
    model, session, request = start_refund(monkeypatch, [ask()], "Ask me again.", "Ok")

    events = decide(request["id"], session, "reject")

    assert [e["type"] for e in events] == ["refund_request", "token", "done"]
    assert "one refund per message" in model.calls[2][-1].text
    assert request_statuses(shop) == ["rejected"]
    assert types(send("next one", session)) == ["token", "done"]


@pytest.mark.parametrize("path", ["chat", "decision"])
def test_a_database_error_is_hidden(shop, monkeypatch, caplog, path):
    session = str(uuid4())

    def broken(*args):
        raise RuntimeError(f"cannot read {session}")

    script(monkeypatch, "Hi.")
    monkeypatch.setattr(refunds, "decide", broken)
    monkeypatch.setattr(chat, "open_refund", broken)
    if path == "chat":
        body = {"session_id": session, "message": "hello"}
        response = client.post("/chat", json=body)
    else:
        response = post_decision(str(uuid4()), session)

    assert response.status_code == 500
    assert response.json() == {"detail": chat.ERROR_MESSAGE}
    assert "RuntimeError" in caplog.text
    assert session not in caplog.text
    assert chat.running == set()


# Tool calls


def test_a_lookup_reaches_the_model(shop, monkeypatch):
    lookup = ("lookup_order", {"order_id": 1004, "email": "dee@example.com"})
    model = script(monkeypatch, [lookup], "It is on its way.")

    events = send("where is my toaster?")

    assert types(events) == ["token", "done"]
    assert "Toaster, $60.00. Status: shipped" in model.calls[1][-1].text


@pytest.mark.parametrize(
    ("call", "result"),
    [
        (("lookup_order", {"order_id": "abc", "email": "a@b.c"}), "not valid"),
        (("request_refund", {"order_id": 1001}), "not valid"),
        (("approve_refund", {}), "no such tool"),
        (ask(email="ben@example.com"), refunds.NO_MATCH),
    ],
)
def test_a_bad_tool_call_is_explained_to_the_model(shop, monkeypatch, call, result):
    model = script(monkeypatch, [call], "Sorry.")
    assert types(send("refund!")) == ["token", "done"]
    assert result in model.calls[1][-1].text
    assert request_statuses(shop) == []


def test_a_broken_database_is_not_shown(shop, monkeypatch):
    def broken(*args):
        raise RuntimeError("password rejected")

    monkeypatch.setattr(refunds, "describe_order", broken)
    lookup = ("lookup_order", {"order_id": 1001, "email": "ana@example.com"})
    model = script(monkeypatch, [lookup], "Sorry.")
    assert types(send("my order?")) == ["token", "done"]
    assert "password" not in str(model.calls)


def test_two_refund_calls_at_once_create_one_request(shop, monkeypatch):
    model = script(monkeypatch, [ask(), ask()], "Done.")
    session = str(uuid4())
    [event, _, _] = send("refund twice", session)
    assert request_statuses(shop) == ["pending"]

    decide(event.refund_request.id, session)
    results = [m for m in model.calls[1] if m.type == "tool"]
    assert len(results) == 2  # every call has its answer


def test_a_model_that_never_stops_calling_tools_is_stopped(shop, monkeypatch):
    lookup = ("lookup_order", {"order_id": 1001, "email": "ana@example.com"})
    model = script(monkeypatch, *[[lookup]] * 50)
    session = str(uuid4())
    assert types(send("loop", session)) == ["error"]
    assert len(model.calls) < 10

    # The broken turn does not spoil the next one.
    model.script[:] = ["Hello."]
    assert types(send("hi", session)) == ["token", "done"]


def test_a_stale_request_is_closed_by_the_next_one(shop):
    session = uuid4()
    refunds.request_refund(KETTLE, session, 1001, "ana@example.com", "First")
    refunds.request_refund(KETTLE, session, 1001, "ana@example.com", "Second")
    assert request_statuses(shop) == ["pending", "rejected"]


def test_history_is_short_and_has_no_open_tool_calls(shop, monkeypatch):
    model = script(monkeypatch, *["ok"] * 15)
    session = str(uuid4())
    for number in range(15):
        send(f"message {number}", session)
    system, *history = model.calls[-1]
    assert system.type == "system"
    assert len(history) <= agent.MAX_HISTORY
    assert history[0].type == "human"
    assert history[-1].text == "message 14"
