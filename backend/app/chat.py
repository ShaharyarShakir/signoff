"""POST /chat and the refund decision. app/schemas.py describes the event stream."""

import logging
import re
import time
from collections import deque
from collections.abc import Iterator
from functools import lru_cache
from threading import Lock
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

CHATS_PER_MINUTE = 20  # for all visitors together
ERROR_MESSAGE = "Something went wrong. Please try again."
WAITING_MESSAGE = "Your refund request now waits for a staff member to approve it."

logger = logging.getLogger(__name__)
router = APIRouter()

# When each chat of the last minute started, oldest first.
recent_chats: deque[float] = deque()
# Sessions with a reply in progress. In memory is enough: there is one server.
running: set[UUID] = set()
lock = Lock()  # for both: requests run in parallel threads


def rate_limit() -> None:
    now = time.monotonic()
    with lock:
        while recent_chats and recent_chats[0] <= now - 60:
            recent_chats.popleft()
        if len(recent_chats) >= CHATS_PER_MINUTE:
            raise HTTPException(429, "Too many messages. Try again in a minute.")
        recent_chats.append(now)


def start_turn(session_id: UUID) -> None:
    """One turn at a time: two would overwrite each other's saved state."""
    with lock:
        if session_id in running:
            raise HTTPException(409, "A reply is still in progress.")
        running.add(session_id)


def end_turn(session_id: UUID) -> None:
    with lock:
        running.discard(session_id)


@lru_cache
def graph() -> CompiledStateGraph:
    """Built on the first chat, so the app starts without the chat settings."""
    return build_graph(chat_model(), checkpointer())


def config_for(session_id: UUID) -> dict:
    return {"configurable": {"thread_id": str(session_id)}}


def open_refund(state: StateSnapshot) -> dict | None:
    """The refund request whose turn is unfinished: no decision, or no reply to it."""
    return state.values.get("refund") if state.next else None


def cites_a_source(reply: str, source_count: int) -> bool:
    """Whether the reply has a [n] that points at one of the sources."""
    return any(1 <= int(n) <= source_count for n in re.findall(r"\[(\d+)\]", reply))


def run_graph(graph_input: dict | Command | None, session_id: UUID) -> Iterator[StreamEvent]:
    """Run the graph until it finishes or pauses."""
    agent = graph()
    config = config_for(session_id)
    reply = ""
    last_step = None
    # "messages" mode yields the model's output piece by piece.
    for message, metadata in agent.stream(graph_input, config, stream_mode="messages"):
        if metadata["langgraph_node"] == "answer" and message.text:
            text = message.text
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
        # Models often say nothing before a tool call, so the text comes from here.
        yield TokenEvent(text=f"\n\n{WAITING_MESSAGE}" if reply else WAITING_MESSAGE)
        refund = RefundRequestOut(**state.interrupts[0].value)
        yield RefundRequestEvent(refund_request=refund)


def finish(events: Iterator[StreamEvent], session_id: UUID) -> Iterator[StreamEvent]:
    """Add the last event, always one done or one error, and end the turn."""
    try:
        yield from events
    except GeneratorExit:  # the visitor left in the middle
        end_turn(session_id)
        raise
    except Exception as error:
        # Only the type is logged: a provider's error message can hold the
        # account id or the visitor's text.
        logger.error("Chat failed: %s", type(error).__name__)
        end_turn(session_id)
        yield ErrorEvent(message=ERROR_MESSAGE)
    else:
        # Before the last event, so that the next message is never refused.
        end_turn(session_id)
        yield DoneEvent()


def reply_events(request: ChatRequest) -> Iterator[StreamEvent]:
    turn = {"messages": [("user", request.message)], "refund": None}
    return finish(run_graph(turn, request.session_id), request.session_id)


def decision_events(
    decision: refunds.Decision, session_id: UUID
) -> Iterator[StreamEvent]:
    yield RefundRequestEvent(refund_request=decision.request)
    state = graph().get_state(config_for(session_id))
    refund = open_refund(state)
    # Nothing is open if this decision already got its reply.
    if refund and refund["id"] == str(decision.request.id):
        if state.next == ("approval",):
            outcome = {"status": decision.request.status, "message": decision.message}
            yield from run_graph(Command(resume=outcome), session_id)
        else:
            # The graph knows the decision, but its reply failed. None continues
            # from the last saved step.
            yield from run_graph(None, session_id)


def event_stream(events: Iterator[StreamEvent]) -> StreamingResponse:
    lines = (f"data: {e.model_dump_json()}\n\n" for e in events)
    # If the visitor disconnects mid-reply, the generator stays open until Python
    # collects it, maybe on the event loop thread. Closing it waits for the model,
    # so that would freeze the server. This closes it in a worker thread instead.
    return StreamingResponse(
        lines,
        media_type="text/event-stream",
        background=BackgroundTask(lines.close),
    )


# Plain defs: the database and the model calls block, so FastAPI must run them in
# a thread. It does the same for the plain generators above.
@router.post("/chat", dependencies=[Depends(rate_limit)])
def chat(request: ChatRequest) -> StreamingResponse:
    start_turn(request.session_id)
    try:
        state = graph().get_state(config_for(request.session_id))
        waiting = open_refund(state) is not None
    except Exception:
        waiting = False  # the stream will meet the same error and report it
    if waiting:
        end_turn(request.session_id)
        raise HTTPException(409, "A refund request is still waiting for a decision.")
    return event_stream(reply_events(request))


@router.post("/refund-requests/{request_id}/decision")
def decide_refund(request_id: UUID, request: DecisionRequest) -> StreamingResponse:
    session_id = request.session_id
    start_turn(session_id)
    try:
        # Saved before the graph resumes. If the reply then fails, the decision
        # stands, and sending it again only fetches the reply.
        decision = refunds.decide(request_id, session_id, request.decision)
        if decision is None:
            raise HTTPException(404, "There is no such refund request.")
    except Exception:
        end_turn(session_id)
        raise
    return event_stream(finish(decision_events(decision, session_id), session_id))
