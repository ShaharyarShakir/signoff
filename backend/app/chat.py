"""POST /chat. The event stream is described in app/schemas.py."""

import logging
import re
import time
from collections import deque
from collections.abc import Iterator
from functools import lru_cache
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from starlette.background import BackgroundTask

from app.agent import build_graph, chat_model
from app.schemas import (
    ChatRequest,
    DoneEvent,
    ErrorEvent,
    Source,
    SourcesEvent,
    StreamEvent,
    TokenEvent,
)

CHATS_PER_MINUTE = 20  # for all visitors together
ERROR_MESSAGE = "Something went wrong. Please try again."

logger = logging.getLogger(__name__)
router = APIRouter()

# Lost when the server restarts.
checkpointer = InMemorySaver()

# When each chat of the last minute started, oldest first.
recent_chats: deque[float] = deque()
recent_chats_lock = Lock()  # requests run in parallel threads


def rate_limit() -> None:
    now = time.monotonic()
    with recent_chats_lock:
        while recent_chats and recent_chats[0] <= now - 60:
            recent_chats.popleft()
        if len(recent_chats) >= CHATS_PER_MINUTE:
            raise HTTPException(429, "Too many messages. Try again in a minute.")
        recent_chats.append(now)


@lru_cache
def graph() -> CompiledStateGraph:
    """Built on the first chat, so the app starts without the chat settings."""
    return build_graph(chat_model(), checkpointer)


def cites_a_source(reply: str, source_count: int) -> bool:
    """Whether the reply has a [n] that points at one of the sources."""
    return any(1 <= int(n) <= source_count for n in re.findall(r"\[(\d+)\]", reply))


def reply_events(request: ChatRequest) -> Iterator[StreamEvent]:
    """The events of one turn. The last one is always one done or one error."""
    try:
        agent = graph()
        config = {"configurable": {"thread_id": str(request.session_id)}}
        reply = ""
        # "messages" mode yields the model's output piece by piece.
        for message, metadata in agent.stream(
            {"messages": [("user", request.message)]},
            config,
            stream_mode="messages",
        ):
            if metadata["langgraph_node"] == "answer" and message.text:
                reply += message.text
                yield TokenEvent(text=message.text)

        sources = agent.get_state(config).values["sources"]
        if cites_a_source(reply, len(sources)):
            yield SourcesEvent(sources=[Source(**source) for source in sources])
    except Exception as error:
        # Only the type is logged: a provider's error message can hold the
        # account id or the visitor's text.
        logger.error("Chat failed: %s", type(error).__name__)
        yield ErrorEvent(message=ERROR_MESSAGE)
    else:
        yield DoneEvent()


# A plain def: search() and the model calls block, so FastAPI must run them in a
# thread. It does the same for the plain generator below.
@router.post("/chat", dependencies=[Depends(rate_limit)])
def chat(request: ChatRequest) -> StreamingResponse:
    events = (f"data: {e.model_dump_json()}\n\n" for e in reply_events(request))
    # If the visitor disconnects mid-reply, the generator stays open until Python
    # collects it, maybe on the event loop thread. Closing it waits for the model,
    # so that would freeze the server. This closes it in a worker thread instead.
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        background=BackgroundTask(events.close),
    )
