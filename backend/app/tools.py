"""The tools the model can call. It reads their descriptions to choose one."""

from typing import Annotated
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from app import refunds
from app.schemas import RefundRequestOut
from app.shops import split_thread

OrderId = Annotated[int, Field(description="The order number, for example 1234")]
Email = Annotated[str, Field(description="The email address the customer gave")]
Reason = Annotated[
    str, Field(description="Why the customer wants a refund", min_length=1, max_length=500)
]


@tool
def lookup_order(order_id: OrderId, email: Email, config: RunnableConfig) -> str:
    """Get the item, price, delivery status and refund options of an order."""
    shop_id, _ = split_thread(config["configurable"]["thread_id"])
    return refunds.describe_order(shop_id, order_id, email)


@tool
def request_refund(
    order_id: OrderId, email: Email, reason: Reason, config: RunnableConfig
) -> RefundRequestOut | str:
    """Ask a staff member to approve a refund. This does not refund anything yet."""
    shop_id, session_id = split_thread(config["configurable"]["thread_id"])
    return refunds.request_refund(shop_id, UUID(session_id), order_id, email, reason)


@tool("lookup_order")
def lookup_own_order(order_id: OrderId, config: RunnableConfig) -> str:
    """Get the item, price, delivery status and refund options of one of the customer's
    orders."""
    shop_id, _ = split_thread(config["configurable"]["thread_id"])
    # From the verified token of this request, never from the model.
    customer = config["configurable"]["customer"]
    return refunds.describe_order(shop_id, order_id, customer, refunds.NOT_THEIRS)


# LangChain passes config in and hides it from the model, so the model cannot choose
# another shop or another customer's session.
TOOLS = [lookup_order, request_refund]  # the public demo
# A signed-in customer of a widget. No refunds until step 5: until then the visitor who
# asks for one could approve it too.
CUSTOMER_TOOLS = [lookup_own_order]
