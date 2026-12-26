"""Optional tracing with Langfuse: how long each step of a reply takes, and its tokens.

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set. Langfuse sends the
traces from a thread of its own, so a slow or broken Langfuse never delays a reply.
"""

import json
import os
import re
from functools import lru_cache
from hashlib import sha256
from uuid import UUID

from langfuse import Langfuse
from langfuse.langchain import CallbackHandler
from langfuse.types import MaskOtelSpansParams, MaskOtelSpansResult, OtelSpanPatch
from langgraph.errors import GraphBubbleUp

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# LangGraph adds the thread_id to every step, and that is the session id. Whoever
# knows it owns the session (see schemas.py), so it must not leave the app.
SESSION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)


def hide(text: str) -> str:
    """Langfuse sends most values as JSON, which writes "ü" as "\\u00fc" and a line
    break as "\\n". Read the JSON first, or the patterns miss or break such text."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, (str, list, dict)):
        hidden = hide_inside(data)
        return text if hidden == data else json.dumps(hidden, ensure_ascii=False)
    return SESSION_ID.sub("[id]", EMAIL.sub("[email]", text))


def hide_inside(data):
    if isinstance(data, str):
        return hide(data)
    if isinstance(data, list):
        return [hide_inside(item) for item in data]
    if isinstance(data, dict):
        return {key: hide_inside(value) for key, value in data.items()}
    return data


def hide_in_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    """Langfuse calls this for each batch, just before sending it.

    If this fails, Langfuse drops the batch instead of sending it as it is.
    """
    patches = {}
    for span_id, span in params.spans.items():
        changed = {}
        for key, value in span.attributes.items():
            if isinstance(value, str):
                hidden = hide(value)
            elif isinstance(value, tuple):
                hidden = tuple(hide(v) if isinstance(v, str) else v for v in value)
            else:
                continue
            if hidden != value:
                changed[key] = hidden
        if changed:
            patches[span_id] = OtelSpanPatch(set_attributes=changed)
    return MaskOtelSpansResult(span_patches=patches)


def type_only(error: BaseException) -> BaseException:
    """An error without its message, which can hold the account id or customer data."""
    if isinstance(error, GraphBubbleUp):  # not a failure: the pause for approval
        return error
    return RuntimeError(type(error).__name__)


class Tracer(CallbackHandler):
    """Langfuse also puts an error's message where hide_in_spans cannot reach it."""

    def on_chain_error(self, error: BaseException, **kwargs) -> None:
        super().on_chain_error(type_only(error), **kwargs)

    def on_llm_error(self, error: BaseException, **kwargs) -> None:
        super().on_llm_error(type_only(error), **kwargs)

    def on_tool_error(self, error: BaseException, **kwargs) -> None:
        super().on_tool_error(type_only(error), **kwargs)


@lru_cache
def tracers() -> list[Tracer]:
    """One tracer for all chats, or none."""
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    if not (public_key and os.environ.get("LANGFUSE_SECRET_KEY")):
        return []
    Langfuse(mask_otel_spans=hide_in_spans)  # reads the LANGFUSE_ variables
    return [Tracer(public_key=public_key)]


def trace_settings(session_id: UUID) -> dict:
    """What a graph run needs to be traced.

    Each run is one trace: a message, or the reply to a decision. The hash groups the
    traces of one chat, and nobody can turn it back into the session id.
    """
    return {
        "run_name": "chat",
        "callbacks": tracers(),
        "metadata": {
            "langfuse_session_id": sha256(str(session_id).encode()).hexdigest()[:16]
        },
    }
