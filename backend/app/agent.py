"""The agent graph: retrieve documents, then answer from them.

START -> retrieve -> answer -> END
"""

import logging
import os
from collections.abc import Iterator
from dataclasses import asdict

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import SystemMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.retrieval import search

MAX_REPLY_TOKENS = 600  # per model call
TIMEOUT_SECONDS = 20  # so a dead provider is skipped quickly

CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/v1"
GROQ_URL = "https://api.groq.com/openai/v1"
OPENROUTER_URL = "https://openrouter.ai/api/v1"

PROMPT = """You are the support assistant of Kettle & Co, an online shop.

Answer questions about the shop's policies only from the numbered documents below.
Cite each document you use right after the sentence it supports, as [1], [2] or [3].
If the documents do not cover the question, say so and cite nothing. Never make up
a policy.
The numbers refer to these documents only. Numbers in your earlier replies referred
to other documents.
Keep answers short.

Documents:

{documents}"""

logger = logging.getLogger(__name__)
# At INFO, httpx2 logs every request URL, and Cloudflare's has the account id.
logging.getLogger("httpx2").setLevel(logging.WARNING)


class State(MessagesState):
    """MessagesState holds `messages`, and adds new ones to the history."""

    # The documents for the latest question, as plain dicts (see Source in
    # schemas.py). Each turn replaces them.
    sources: list[dict[str, str]]


class ProviderModel(ChatOpenAI):
    """ChatOpenAI that holds back the chunks that have nothing to show yet.

    Providers start a reply with chunks without text: the role, then maybe the
    reasoning. with_fallbacks() stays with a provider as soon as it has one chunk,
    so an error right after those would not reach the next provider.
    """

    def _stream(self, *args, **kwargs) -> Iterator[ChatGenerationChunk]:
        held = None
        started = False
        for chunk in super()._stream(*args, **kwargs):
            if not started:
                held = chunk if held is None else held + chunk
                if not (held.text or held.message.tool_call_chunks):
                    continue
                chunk, started = held, True
            yield chunk
        if not started and held is not None:
            yield held  # the whole reply had no text


class LogFailure(BaseCallbackHandler):
    """Logs which provider failed. Only the error type: messages can hold secrets."""

    def __init__(self, provider: str) -> None:
        self.provider = provider

    def on_llm_error(self, error: BaseException, **kwargs) -> None:
        logger.warning(
            "Chat provider %s failed: %s", self.provider, type(error).__name__
        )


def chat_model() -> Runnable:
    """The providers that have all their variables set, tried in this order.

    All three speak the OpenAI API, so one class covers them.
    """
    env = os.environ.get
    account = env("CLOUDFLARE_ACCOUNT_ID")
    providers = [
        (
            "Cloudflare",
            account and CLOUDFLARE_URL.format(account),
            env("CLOUDFLARE_API_TOKEN"),
            env("CLOUDFLARE_MODEL"),
        ),
        ("Groq", GROQ_URL, env("GROQ_API_KEY"), env("GROQ_MODEL")),
        (
            "OpenRouter",
            OPENROUTER_URL,
            env("OPENROUTER_API_KEY"),
            env("OPENROUTER_MODEL"),
        ),
    ]
    models = [
        ProviderModel(
            base_url=base_url,
            api_key=api_key,
            model=model,
            max_tokens=MAX_REPLY_TOKENS,  # sent as max_completion_tokens
            timeout=TIMEOUT_SECONDS,
            max_retries=0,  # try the next provider instead
            use_responses_api=False,  # all three offer Chat Completions
            callbacks=[LogFailure(name)],
        )
        for name, base_url, api_key, model in providers
        if base_url and api_key and model
    ]
    if not models:
        message = "No chat provider is set. See backend/.env.example."
        logger.error(message)
        raise RuntimeError(message)
    return models[0].with_fallbacks(models[1:])


def retrieve(state: State) -> dict:
    question = state["messages"][-1].text  # the message the visitor just sent
    return {"sources": [asdict(chunk) for chunk in search(question)]}


def build_graph(
    model: Runnable, checkpointer: BaseCheckpointSaver
) -> CompiledStateGraph:
    def answer(state: State) -> dict:
        documents = "\n\n".join(
            f"[{n}] {source['file_name']} > {source['heading']}\n{source['text']}"
            for n, source in enumerate(state["sources"], start=1)
        )
        # The documents go into this call only, not into the saved history.
        system = SystemMessage(PROMPT.format(documents=documents))
        # stream(), not invoke(): it goes to the next provider only if one fails
        # before its first chunk. After that the error is raised, because the
        # visitor has seen part of the answer. invoke() would start it again.
        reply = None
        for chunk in model.stream([system, *state["messages"]]):
            reply = chunk if reply is None else reply + chunk
        return {"messages": [reply]}

    graph = StateGraph(State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("answer", answer)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "answer")
    graph.add_edge("answer", END)
    # The checkpointer saves the state per thread_id: the memory of a session.
    return graph.compile(checkpointer=checkpointer)
