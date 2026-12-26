"""The agent graph: retrieve documents, then answer from them.

START -> retrieve -> answer -> END
"""

import logging
import os
from dataclasses import asdict

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessageChunk, SystemMessage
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


# A provider's name for the log, and its model (maybe with tools bound to it).
Providers = list[tuple[str, Runnable[LanguageModelInput, AIMessageChunk]]]


def chat_model() -> Providers:
    """The providers that have all their variables set, in the order to try them.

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
        (
            name,
            ChatOpenAI(
                base_url=base_url,
                api_key=api_key,
                model=model,
                max_tokens=MAX_REPLY_TOKENS,  # sent as max_completion_tokens
                timeout=TIMEOUT_SECONDS,
                max_retries=0,  # try the next provider instead
                use_responses_api=False,  # all three offer Chat Completions
            ),
        )
        for name, base_url, api_key, model in providers
        if base_url and api_key and model
    ]
    if not models:
        message = "No chat provider is set. See backend/.env.example."
        logger.error(message)
        raise RuntimeError(message)
    return models


def retrieve(state: State) -> dict:
    question = state["messages"][-1].text  # the message the visitor just sent
    return {"sources": [asdict(chunk) for chunk in search(question)]}


def build_graph(
    models: Providers, checkpointer: BaseCheckpointSaver
) -> CompiledStateGraph:
    def answer(state: State) -> dict:
        documents = "\n\n".join(
            f"[{n}] {source['file_name']} > {source['heading']}\n{source['text']}"
            for n, source in enumerate(state["sources"], start=1)
        )
        # The documents go into this call only, not into the saved history.
        system = SystemMessage(PROMPT.format(documents=documents))
        messages = [system, *state["messages"]]
        for name, model in models:
            reply = None
            try:
                # The graph passes each chunk on to the visitor as it arrives.
                for chunk in model.stream(messages):
                    reply = chunk if reply is None else reply + chunk
            except Exception as error:
                # Only the type: a provider's message can hold the account id.
                logger.warning(
                    "Chat provider %s failed: %s", name, type(error).__name__
                )
                # The visitor has seen part of this answer, so no second one.
                if reply is not None and reply.text.strip():
                    raise
                continue
            if reply is not None and (reply.text.strip() or reply.tool_calls):
                return {"messages": [reply]}
            logger.warning("Chat provider %s sent no text", name)
        raise RuntimeError("No chat provider answered")

    graph = StateGraph(State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("answer", answer)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "answer")
    graph.add_edge("answer", END)
    # The checkpointer saves the state per thread_id: the memory of a session.
    return graph.compile(checkpointer=checkpointer)
