"""POST /chat and the refund decision. app/schemas.py describes the event stream."""

import inspect
import logging
import re
import time
from collections import deque
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from functools import lru_cache
from threading import Lock
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from starlette.background import BackgroundTask

from app import refunds
from app.agent import build_graph, chat_model
from app.checkpoints import checkpointer
from app.schemas import (
    ChatRequest,
    DecisionRequest,
    DoneEvent,
    ErrorEvent,
    RefundRequestEvent,
    RefundRequestOut,
    Source,
    SourcesEvent,
    StreamEvent,
    TokenEvent,
)
from app.shops import current_shop, split_thread, thread_id
from app.tracing import trace_settings

CHATS_PER_MINUTE = 20  # for all visitors together
ERROR_MESSAGE = "Something went wrong. Please try again."
WAITING_MESSAGE = "Your refund request now waits for a staff member to approve it."

# Some models cite like this, and the page looks for [1].
PLAIN_BRACKETS = str.maketrans("【】", "[]")

logger = logging.getLogger(__name__)
router = APIRouter()
ShopId = Annotated[str, Depends(current_shop)]

# When each chat of the last minute started, oldest first.
recent_chats: deque[float] = deque()
# Chats with a reply in progress, by thread id. In memory is enough: there is one server.
running: set[str] = set()
lock = Lock()  # for both: requests run in parallel threads


def rate_limit() -> None:
    now = time.monotonic()
    with lock:
        while recent_chats and recent_chats[0] <= now - 60:
            recent_chats.popleft()
        if len(recent_chats) >= CHATS_PER_MINUTE:
            raise HTTPException(429, "Too many messages. Try again in a minute.")
        recent_chats.append(now)


def start_turn(thread: str) -> None:
    """One turn at a time: two would overwrite each other's saved state."""
    with lock:
        if thread in running:
            raise HTTPException(409, "A reply is still in progress.")
        running.add(thread)


def end_turn(thread: str) -> None:
    with lock:
        running.discard(thread)


@contextmanager
def preparing(thread: str) -> Iterator[None]:
    """Start a turn, and end it again if the reply cannot start."""
    start_turn(thread)
    try:
        yield
    except HTTPException:
        end_turn(thread)
        raise
    except Exception as error:
        end_turn(thread)
        # Only the type: a database error can hold the session id.
        logger.error("Chat could not start: %s", type(error).__name__)
        raise HTTPException(500, ERROR_MESSAGE) from None


@lru_cache
def graph(shop_id: str) -> CompiledStateGraph:
    """One per shop. Built on its first chat, so the app starts without the chat settings."""
    return build_graph(chat_model(), checkpointer(shop_id))


def config_for(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}


def open_refund(state: StateSnapshot) -> dict | None:
    """The refund request whose turn is unfinished: no decision, or no reply to it."""
    return state.values.get("refund") if state.next else None


def cites_a_source(reply: str, source_count: int) -> bool:
    """Whether the reply has a [n] that points at one of the sources."""
    return any(1 <= int(n) <= source_count for n in re.findall(r"\[(\d+)\]", reply))


def run_graph(graph_input: dict | Command | None, thread: str) -> Iterator[StreamEvent]:
    """Run the graph until it finishes or pauses."""
    agent = graph(split_thread(thread)[0])
    config = config_for(thread)
    reply = ""
    last_step = None
    # "messages" mode yields the model's output piece by piece. "exit" saves the
    # state once, when the graph stops: at the end, at a pause, at an error, or when
    # the visitor leaves (a half-written reply is then lost). Saving every step made
    # each turn several seconds slower.
    for message, metadata in agent.stream(
        graph_input,
        config | trace_settings(thread),
        stream_mode="messages",
        durability="exit",
    ):
        if metadata["langgraph_node"] == "answer" and message.text:
            text = message.text.translate(PLAIN_BRACKETS)
            # The model can write before and after a tool call.
            if reply and metadata["langgraph_step"] != last_step:
                text = "\n\n" + text
            last_step = metadata["langgraph_step"]
            reply += text
            yield TokenEvent(text=text)

    state = agent.get_state(config)
    if cites_a_source(reply, len(state.values["sources"])):
        yield SourcesEvent(sources=[Source(**s) for s in state.values["sources"]])
    if state.interrupts:
        refund = RefundRequestOut(**state.interrupts[0].value)
        yield RefundRequestEvent(refund_request=refund)
        # Models often say nothing before a tool call, so the text comes from here.
        yield TokenEvent(text=f"\n\n{WAITING_MESSAGE}" if reply else WAITING_MESSAGE)


def finish(events: Iterator[StreamEvent], thread: str) -> Generator[StreamEvent]:
    """Add the last event, always one done or one error, and end the turn."""
    try:
        yield from events
    except GeneratorExit:  # the visitor left in the middle
        end_turn(thread)
        raise
    except Exception as error:
        # Only the type is logged: a provider's error message can hold the
        # account id or the visitor's text.
        logger.error("Chat failed: %s", type(error).__name__)
        end_turn(thread)
        yield ErrorEvent(message=ERROR_MESSAGE)
    else:
        # Before the last event, so that the next message is never refused.
        end_turn(thread)
        yield DoneEvent()


def reply_events(shop_id: str, request: ChatRequest) -> Generator[StreamEvent]:
    turn = {"messages": [("user", request.message)], "refund": None}
    thread = thread_id(shop_id, request.session_id)
    return finish(run_graph(turn, thread), thread)


def decision_events(
    decision: refunds.Decision, thread: str
) -> Iterator[StreamEvent]:
    yield RefundRequestEvent(refund_request=decision.request)
    state = graph(split_thread(thread)[0]).get_state(config_for(thread))
    refund = state.values.get("refund")
    if refund is None or refund["id"] != str(decision.request.id):
        return  # the chat has moved on
    if state.next == ("approval",):  # paused: it has no decision yet
        outcome = {"status": decision.request.status, "message": decision.message}
        yield from run_graph(Command(resume=outcome), thread)
    elif state.next:  # the graph has the decision, but writing the reply failed
        yield from run_graph(None, thread)  # None: go on from the last step
    else:  # the reply is saved, but the visitor may have missed it
        yield TokenEvent(text=state.values["messages"][-1].text)


def event_stream(
    events: Generator[StreamEvent], thread: str
) -> StreamingResponse:
    lines = (f"data: {e.model_dump_json()}\n\n" for e in events)

    # If the visitor disconnects mid-reply, the generator stays open until Python
    # collects it, maybe on the event loop thread. Closing it waits for the model,
    # so that would freeze the server. This closes it in a worker thread instead.
    def close() -> None:
        # Closing a generator that never started skips its code, end_turn() too.
        never_started = inspect.getgeneratorstate(events) == inspect.GEN_CREATED
        lines.close()
        events.close()
        if never_started:
            end_turn(thread)

    return StreamingResponse(
        lines, media_type="text/event-stream", background=BackgroundTask(close)
    )


# Plain defs: the database and the model calls block, so FastAPI must run them in
# a thread. It does the same for the plain generators above.
@router.post("/chat", dependencies=[Depends(rate_limit)])
def chat(request: ChatRequest, shop_id: ShopId) -> StreamingResponse:
    thread = thread_id(shop_id, request.session_id)
    with preparing(thread):
        if open_refund(graph(shop_id).get_state(config_for(thread))):
            raise HTTPException(409, "A refund request is still waiting for a decision.")
    return event_stream(reply_events(shop_id, request), thread)


@router.post("/refund-requests/{request_id}/decision")
def decide_refund(
    request_id: UUID, request: DecisionRequest, shop_id: ShopId
) -> StreamingResponse:
    thread = thread_id(shop_id, request.session_id)
    with preparing(thread):
        graph(shop_id)  # if it cannot start, stop before anything is decided
        # Saved before the graph resumes. If the reply then fails, the decision
        # stands, and sending it again only fetches the reply.
        decision = refunds.decide(
            shop_id, request_id, request.session_id, request.decision
        )
        if decision is None:
            raise HTTPException(404, "There is no such refund request.")
    return event_stream(finish(decision_events(decision, thread), thread), thread)
