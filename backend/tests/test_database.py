from datetime import date
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Document, Order, RefundRequest, WidgetSettings
from app.seed import seed
from app.shops import FERN, KETTLE
from tests.conftest import ALEMBIC


def save(database, row) -> None:
    with Session(database) as session, session.begin():
        session.add(row)


def order(**changes) -> Order:
    fields = {
        "shop_id": KETTLE,
        "id": 1,
        "email": "a@example.com",
        "item": "Pan",
        "total_cents": 100,
        "is_sale_item": False,
        "status": "delivered",
        "delivered_on": date(2026, 1, 1),
    }
    return Order(**fields | changes)


def refund(**changes) -> RefundRequest:
    fields = {
        "shop_id": KETTLE,
        "order_id": 1001,
        "session_id": uuid4(),
        "reason": "Changed my mind",
    }
    return RefundRequest(**fields | changes)


def test_migration_can_be_undone_and_repeated(database):
    command.downgrade(ALEMBIC, "base")
    assert "orders" not in inspect(database).get_table_names()
    command.upgrade(ALEMBIC, "head")
    assert {"orders", "refund_requests"} <= set(inspect(database).get_table_names())


def test_models_match_the_migration_and_other_tables_are_ignored(database):
    with database.begin() as connection:
        connection.execute(text("CREATE TABLE library_table (id integer)"))
    try:
        command.check(ALEMBIC)  # raises if a new migration would be needed
    finally:
        with database.begin() as connection:
            connection.execute(text("DROP TABLE library_table"))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"total_cents": -1}, "ck_orders_total_not_negative"),
        ({"status": "lost"}, "ck_orders_status"),
        ({"delivered_on": None}, "ck_orders_delivered_has_date"),
        ({"shop_id": "no-such-shop"}, "fk_orders_shop_id"),
    ],
)
def test_bad_orders_are_refused(database, changes, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        save(database, order(**changes))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"status": "maybe"}, "ck_refund_requests_status"),
        ({"order_id": 9999}, "fk_refund_requests_order"),
        # Order 1002 exists, but in the other shop.
        ({"shop_id": FERN, "order_id": 1002}, "fk_refund_requests_order"),
    ],
)
def test_bad_refund_requests_are_refused(database, changes, constraint):
    seed()
    with pytest.raises(IntegrityError, match=constraint):
        save(database, refund(**changes))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"size_bytes": 2}, "ck_documents_size"),
        ({"size_bytes": 0, "content": b""}, "ck_documents_size"),
        ({"size_bytes": 5242881, "content": b"a" * 5242881}, "ck_documents_size"),
        ({"file_name": "a.exe"}, "ck_documents_file_name"),
        ({"file_name": "a" * 253 + ".md"}, "ck_documents_file_name"),
        ({"status": "busy"}, "ck_documents_status"),
    ],
)
def test_bad_documents_are_refused(database, changes, constraint):
    fields = {"shop_id": KETTLE, "file_name": "a.PDF", "size_bytes": 1, "content": b"a"}
    save(database, Document(**fields))  # this one is fine
    with pytest.raises(IntegrityError, match=constraint):
        save(database, Document(**fields | changes))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"site_key": "guess"}, "ck_widget_settings_site_key"),
        ({"allowed_domains": ["https://a.example"] * 21}, "ck_widget_settings_domains"),
        ({"customer_token_secret": "not encrypted"}, "ck_widget_settings_secret_encrypted"),
    ],
)
def test_bad_widget_settings_are_refused(database, changes, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        with Session(database) as session, session.begin():
            settings = session.get(WidgetSettings, KETTLE)
            for name, value in changes.items():
                setattr(settings, name, value)


def test_a_session_has_one_pending_request_at_most(database):
    seed()
    session_id = uuid4()
    save(database, refund(session_id=session_id))
    with pytest.raises(IntegrityError, match="uq_refund_requests_pending_session"):
        save(database, refund(session_id=session_id, order_id=1002))


def test_another_session_can_request_the_same_order(database):
    seed()
    save(database, refund())
    save(database, refund())


def test_a_session_can_ask_again_after_a_rejection(database):
    seed()
    session_id = uuid4()
    save(database, refund(session_id=session_id, status="rejected"))
    save(database, refund(session_id=session_id))


def test_seed_resets_orders_and_refund_requests(database):
    seed()
    save(database, refund())
    seed()
    with Session(database) as session:
        assert session.scalar(select(func.count()).select_from(RefundRequest)) == 0
        days = {o.id: o.delivered_on for o in session.scalars(select(Order).where(Order.shop_id == KETTLE))}
        today = session.scalar(select(func.current_date()))
        fern = select(Order.id).where(Order.shop_id == FERN)
        assert set(session.scalars(fern)) == {1001, 2001}
    assert {i: d and (today - d).days for i, d in days.items()} == {
        1001: 10,
        1002: 45,
        1003: 5,
        1004: None,
        1005: None,
    }
