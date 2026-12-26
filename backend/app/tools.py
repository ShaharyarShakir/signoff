"""The tools the model can call. It reads their descriptions to choose one."""

from typing import Annotated
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from app import refunds
from app.schemas import RefundRequestOut

OrderId = Annotated[int, Field(description="The order number, for example 1234")]
Email = Annotated[str, Field(description="The email address the customer gave")]
Reason = Annotated[
    str, Field(description="Why the customer wants a refund", min_length=1, max_length=500)
]


@tool
def lookup_order(order_id: OrderId, email: Email) -> str:
    """Get the item, price, delivery status and refund options of an order."""
    return refunds.describe_order(order_id, email)


@tool
def request_refund(
    order_id: OrderId, email: Email, reason: Reason, config: RunnableConfig
) -> RefundRequestOut | str:
    """Ask a staff member to approve a refund. This does not refund anything yet."""
    # LangChain passes config in and hides it from the model, so the model
    # cannot choose another customer's session.
    session_id = UUID(config["configurable"]["thread_id"])
    return refunds.request_refund(session_id, order_id, email, reason)


TOOLS = [lookup_order, request_refund]
