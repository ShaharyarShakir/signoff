"""Our database tables. After a change, add a migration (see backend/CLAUDE.md).

Every row belongs to a shop. The migrations add row-level security, which Alembic does
not compare with this file.

Two libraries create their own tables, which are not listed here: LlamaIndex
("data_chunks") and LangGraph (its checkpoints). See app/library_tables.py.
"""

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {str: Text}
    # Predictable constraint names, so later migrations can refer to them.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Shop(Base):
    __tablename__ = "shops"
    __table_args__ = (CheckConstraint("id ~ '^[a-z0-9-]+$'", name="id_format"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total_cents >= 0", name="total_not_negative"),
        CheckConstraint("status IN ('shipped', 'delivered', 'refunded')", name="status"),
        CheckConstraint(
            "status <> 'delivered' OR delivered_on IS NOT NULL", name="delivered_has_date"
        ),
    )

    # Each shop numbers its own orders, so two shops can have the same number.
    shop_id: Mapped[str] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    email: Mapped[str]
    item: Mapped[str]
    total_cents: Mapped[int]
    is_sale_item: Mapped[bool]
    status: Mapped[str]
    delivered_on: Mapped[date | None]


class RefundRequest(Base):
    __tablename__ = "refund_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        # Both columns, so a request can never point at another shop's order.
        ForeignKeyConstraint(
            ["shop_id", "order_id"],
            ["orders.shop_id", "orders.id"],
            name="fk_refund_requests_order",
        ),
        # A paused chat waits for one decision, so a session has one pending
        # request at most. The limit is not per order: a visitor who leaves
        # would then block that order for everyone else.
        Index(
            "uq_refund_requests_pending_session",
            "shop_id",
            "session_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_id: Mapped[str]
    order_id: Mapped[int]
    session_id: Mapped[UUID]
    reason: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
