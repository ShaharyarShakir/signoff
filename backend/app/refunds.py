"""Orders and refunds. The rules live here, in plain code: the model only asks.

request_refund creates a pending request, and decide settles it.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import shop_session
from app.models import Order, RefundRequest
from app.schemas import RefundRequestOut

RETURN_DAYS = 30

# The same reply for a wrong number and a wrong email, so nobody can find out
# which orders exist.
NO_MATCH = "No order matches that order number and email together."
# Said outright, because models like to promise that somebody will look at it.
NO_REQUEST = "No refund request was created. "
# For a signed-in customer. The same for another customer's order and for none.
NOT_THEIRS = "This customer has no order with that number."


@dataclass
class Decision:
    request: RefundRequestOut
    message: str  # what happened, for the model to tell the customer


def dollars(cents: int) -> str:
    return f"${cents / 100:.2f}"


def refund_problem(order: Order, today: date) -> str | None:
    """Why this order cannot be refunded, or None if it can."""
    if order.status == "refunded":
        return "This order was already refunded."
    if order.status != "delivered":
        return "This order has not been delivered yet."
    if order.is_sale_item:
        return "Sale items cannot be returned."
    if (today - order.delivered_on).days > RETURN_DAYS:
        return f"This order was delivered more than {RETURN_DAYS} days ago."
    return None


def _today(session: Session) -> date:
    return session.scalar(select(func.current_date()))  # as in app/seed.py


def _find_order(
    session: Session, shop_id: str, order_id: int, email: str
) -> Order | None:
    return session.scalar(
        select(Order).where(
            Order.shop_id == shop_id,
            Order.id == order_id,
            func.lower(Order.email) == email.strip().lower(),
        )
    )


def _public(request: RefundRequest, order: Order) -> RefundRequestOut:
    return RefundRequestOut(
        id=request.id,
        order_id=order.id,
        item=order.item,
        total_cents=order.total_cents,
        reason=request.reason,
        status=request.status,
    )


def describe_order(
    shop_id: str, order_id: int, email: str, *, signed_in: bool = False
) -> str:
    """The order with this number and email. For a signed-in customer of a demo shop,
    the email is their customer id: the demo orders have no other. Such a chat cannot
    request refunds, so it must not say that one can be requested."""
    with shop_session(shop_id) as session:
        order = _find_order(session, shop_id, order_id, email)
        if order is None:
            return NOT_THEIRS if signed_in else NO_MATCH
        delivered = f", delivered on {order.delivered_on}" if order.delivered_on else ""
        if order.status == "shipped":
            delivered = ", not delivered yet. The arrival date and shipping method are not known"
        problem = refund_problem(order, _today(session))
        allowed = (
            "the rules allow it, but it cannot be requested in this chat."
            if signed_in
            else "can be requested."
        )
        return (
            f"Order {order.id}: {order.item}, {dollars(order.total_cents)}. "
            f"Status: {order.status}{delivered}. "
            f"Refund: {problem or allowed}"
        )


def request_refund(
    shop_id: str, session_id: UUID, order_id: int, email: str, reason: str
) -> RefundRequestOut | str:
    """Create a pending request, or say why not. Never refunds anything."""
    with shop_session(shop_id) as session:
        order = _find_order(session, shop_id, order_id, email)
        if order is None:
            return NO_REQUEST + NO_MATCH
        if problem := refund_problem(order, _today(session)):
            return NO_REQUEST + problem
        # A chat that waits for a decision takes no messages, so a request that
        # is still pending here belongs to a chat that broke off. Close it.
        session.execute(
            update(RefundRequest)
            .where(
                RefundRequest.shop_id == shop_id,
                RefundRequest.session_id == session_id,
                RefundRequest.status == "pending",
            )
            .values(status="rejected")
        )
        request = RefundRequest(
            shop_id=shop_id, order_id=order.id, session_id=session_id, reason=reason
        )
        session.add(request)
        session.flush()  # fills in the id and the status
        return _public(request, order)


def all_requests(shop_id: str) -> list[RefundRequestOut]:
    """Every request of the shop, for its staff. The ones that wait come first."""
    with shop_session(shop_id) as session:
        rows = session.execute(
            select(RefundRequest, Order)
            .join(
                Order,
                (Order.shop_id == RefundRequest.shop_id)
                & (Order.id == RefundRequest.order_id),
            )
            .where(RefundRequest.shop_id == shop_id)
            .order_by(RefundRequest.status != "pending", Order.id)
        )
        return [_public(request, order) for request, order in rows]


def decide(
    shop_id: str,
    request_id: UUID,
    session_id: UUID,
    decision: Literal["approve", "reject"],
) -> Decision | None:
    """Settle a request of this session. None if the session has no such request.

    A request is settled once. Later calls return the first result.
    """
    with shop_session(shop_id) as session:
        # The locks make a second decision, and another session that wants the
        # same order, wait until this transaction is finished.
        request = session.scalar(
            select(RefundRequest)
            .where(
                RefundRequest.shop_id == shop_id,
                RefundRequest.id == request_id,
                RefundRequest.session_id == session_id,
            )
            .with_for_update()
        )
        if request is None:
            return None
        order = session.get_one(
            Order, (shop_id, request.order_id), with_for_update=True
        )
        problem = refund_problem(order, _today(session))

        if request.status == "pending":
            if decision == "approve" and problem is None:
                request.status = "approved"
                order.status = "refunded"
            else:
                request.status = "rejected"

        if request.status == "approved":
            message = (
                f"A staff member approved the refund of {dollars(order.total_cents)} "
                f"for order {order.id}."
            )
        else:
            message = "The refund was not made. " + (
                problem or "A staff member rejected the request and gave no reason."
            )
        return Decision(_public(request, order), message)
