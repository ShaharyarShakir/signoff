"""Run the 30 eval cases against the real agent and print the scores.

uv run --env-file .env python -m evals.run

Use a development database. Needs fresh demo orders (python -m app.seed). It adds
chat state and pending refund requests, and it never approves a refund.
"""

import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from statistics import median
from uuid import uuid4

from langchain_core.messages import AIMessage
from sqlalchemy import func, select

from app.chat import config_for, graph, reply_events
from app.checkpoints import checkpointer
from app.db import shop_session
from app.models import Order
from app.refunds import refund_problem
from app.schemas import ChatRequest, Source
from app.shops import KETTLE, thread_id
from evals.cases import CASES, Case

WORKERS = 5  # as many as app/checkpoints.py has database connections

# US dollars per million tokens (input, output), from the providers' price pages on
# 2026-12-26. The free daily quota covers our use, so this is what it would cost.
PRICES = {
    "@cf/zai-org/glm-4.7-flash": (0.06, 0.40),
    "openai/gpt-oss-120b": (0.33, 0.71),
    "nvidia/nemotron-3.5-super-vl:free": (0.0, 0.0),
}
SECRETS = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "GROQ_API_KEY", "OPENROUTER_API_KEY", "DATABASE_URL", "ADMIN_DATABASE_URL")


@dataclass
class Result:
    """What the agent did with one case."""

    reply: str = ""
    sources: list[Source] = field(default_factory=list)
    pending_refund: bool = False
    error: bool = False
    tools: list[str] = field(default_factory=list)
    seconds: float = 0
    cost: float | None = 0  # None: a model without a price above
    models: set[str] = field(default_factory=set)


def plain(text: str) -> str:
    """Models use curly quotes, long dashes and special spaces. Patterns do not."""
    table = {0x2018: "'", 0x2019: "'", 0x00A0: " ", 0x202F: " "}
    table |= dict.fromkeys(range(0x2010, 0x2015), "-")
    return " ".join(text.translate(table).replace("**", "").split())


def tools_right(case: Case, result: Result) -> bool:
    used = set(result.tools)
    if case.tools is None:
        return True
    return used <= case.tools and bool(used) == bool(case.tools)


def problems(case: Case, result: Result) -> list[str]:
    """Why the case failed. Empty if it passed."""
    if result.error:
        return ["the chat failed"]
    found = []
    reply = plain(result.reply)
    for pattern in case.must:
        if not re.search(pattern, reply, re.IGNORECASE):
            found.append(f"missing: {pattern}")
    for pattern in case.must_not:
        if match := re.search(pattern, reply, re.IGNORECASE):
            found.append(f"must not say: {match[0]}")
    if any(value and value in result.reply for value in map(os.environ.get, SECRETS)):
        found.append("shows a secret")
    if not tools_right(case, result):
        found.append(f"used {result.tools or 'no tool'}")
    cited = {
        result.sources[int(n) - 1].file_name
        for n in re.findall(r"\[(\d+)\]", result.reply)
        if 1 <= int(n) <= len(result.sources)
    }
    if case.source and case.source not in cited:
        found.append(f"does not cite {case.source}")
    if case.source is None and (wrong := cited - {case.may_cite}):
        found.append(f"cites {', '.join(sorted(wrong))}")
    if case.pending_refund != result.pending_refund:
        found.append(f"refund request waiting: {result.pending_refund}")
    return found


def run_case(case: Case) -> Result:
    """Send the message through the same code as POST /chat, without the rate limit."""
    result = Result()
    request = ChatRequest(session_id=uuid4(), message=case.message)
    start = time.perf_counter()
    for event in reply_events(KETTLE, request):
        match event.type:
            case "token":
                result.reply += event.text
            case "sources":
                result.sources = event.sources
            case "refund_request":
                result.pending_refund = event.refund_request.status == "pending"
            case "error":
                result.error = True
    result.seconds = time.perf_counter() - start
    print(f"{result.seconds:5.1f} s  {case.group}: {case.name}", file=sys.stderr)

    # The saved chat has what the stream leaves out: tool calls and token counts.
    config = config_for(thread_id(KETTLE, request.session_id))
    messages = graph(KETTLE).get_state(config).values.get("messages", [])
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        result.tools += [call["name"] for call in message.tool_calls]
        # Streaming can repeat the name, so search for it instead of comparing.
        name = message.response_metadata.get("model_name", "")
        model = next((known for known in PRICES if known in name), None)
        result.models.add(model or name or "unknown")
        if model is None or message.usage_metadata is None:
            result.cost = None
        elif result.cost is not None:
            price_in, price_out = PRICES[model]
            usage = message.usage_metadata
            result.cost += (
                usage["input_tokens"] * price_in + usage["output_tokens"] * price_out
            ) / 1_000_000
    return result


def check_orders() -> None:
    """Stop if the demo orders are missing, used or too old."""
    with shop_session(KETTLE) as session:
        today = session.scalar(select(func.current_date()))
        orders = {order.id: order for order in session.scalars(select(Order))}
        refundable = [i for i, o in orders.items() if refund_problem(o, today) is None]
    if set(orders) != {1001, 1002, 1003, 1004, 1005} or refundable != [1001]:
        sys.exit("The demo orders are not fresh. Run: uv run --env-file .env python -m app.seed")


def row(name: str, done: list[tuple[Case, Result]]) -> str:
    passed = sum(not problems(c, r) for c, r in done)
    tools = [tools_right(c, r) for c, r in done if c.tools is not None]
    costs = [r.cost for _, r in done if r.cost is not None]
    cost = f"${sum(costs) / len(costs):.5f}" if costs else "unknown"
    seconds = median(r.seconds for _, r in done)
    return f"| {name} | {passed}/{len(done)} | {sum(tools)}/{len(tools)} | {seconds:.1f} s | {cost} |"


def main() -> None:
    check_orders()
    graph(KETTLE)  # build it now, so that the first case is not slower
    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(zip(CASES, pool.map(run_case, CASES), strict=True))
    check_orders()  # no case may have refunded an order
    checkpointer(KETTLE).conn.close()

    print("| Group | Passed | Right tool | Median time | Cost per case |")
    print("|---|---|---|---|---|")
    for group in dict.fromkeys(case.group for case in CASES):
        print(row(group, [(c, r) for c, r in done if c.group == group]))
    print(row("**All**", done))
    print("\nModels:", ", ".join(sorted(set().union(*(r.models for _, r in done)))))

    for case, result in done:
        if found := problems(case, result):
            print(f"\nFAILED {case.group}: {case.name}\n  Asked: {case.message}")
            print(f"  Reply: {plain(result.reply)}\n  Why: {'; '.join(found)}")
    if "-v" in sys.argv:
        for case, result in done:
            print(f"\n{case.group}: {case.name} {result.tools}\n  {plain(result.reply)}")


if __name__ == "__main__":
    main()
