"""Our database tables. After a change, add a migration (see backend/CLAUDE.md).

Every row belongs to a shop, except logins: the app reaches those only through the
functions of migration 0003. The migrations also add row-level security. Alembic
compares neither with this file.

Two libraries create their own tables, which are not listed here: LlamaIndex
("data_chunks") and LangGraph (its checkpoints). See app/library_tables.py.
"""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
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


class User(Base):
    """A staff account. A shop admin has one shop, a platform admin has none."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("role IN ('shop_admin', 'platform_admin')", name="role"),
        CheckConstraint(
            "(role = 'shop_admin') = (shop_id IS NOT NULL)", name="shop_admin_has_shop"
        ),
        Index("uq_users_email", "email", unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    shop_id: Mapped[str | None] = mapped_column(ForeignKey("shops.id"))


class LoginSession(Base):
    """One signed-in browser. Holds only a hash, so a leaked table opens no session."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Document(Base):
    """A file that a shop uploaded, and its place in the queue of the worker.

    The app may not read content, claimed_at or attempts, and may not set the status: only
    the worker does. So insert with insert(Document), because the ORM also sends the
    columns that are not set. Deleting a row deletes its chunks too, with a trigger. A
    chunk names its document in the metadata, as upload_id. (LlamaIndex overwrites the
    key document_id.)
    """

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'ready', 'failed')", name="status"),
        CheckConstraint(
            "size_bytes = octet_length(content) AND size_bytes BETWEEN 1 AND 5242880",
            name="size",
        ),
        CheckConstraint(
            r"length(file_name) <= 255 AND file_name ~* '\.(pdf|docx|md)$'", name="file_name"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_id: Mapped[str] = mapped_column(ForeignKey("shops.id"))
    file_name: Mapped[str]
    size_bytes: Mapped[int]
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    status: Mapped[str] = mapped_column(server_default="pending")
    # How often a worker has started on it, and when the last one did. A worker that
    # crashes leaves both behind, so a later one can take over.
    attempts: Mapped[int] = mapped_column(server_default="0")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class WidgetSettings(Base):
    """How a shop's site uses the chat widget. One row per shop.

    The site key is public. The secret, which signs the customer tokens, is encrypted
    before it is stored. No secret yet: customers of this shop cannot sign in.
    """

    __tablename__ = "widget_settings"
    __table_args__ = (
        CheckConstraint("site_key ~ '^pk_[0-9a-f]{32}$'", name="site_key"),
        CheckConstraint(
            "cardinality(allowed_domains) <= 20"
            " AND array_position(allowed_domains, NULL) IS NULL",
            name="domains",
        ),
        # Text encrypted with Fernet always starts like this.
        CheckConstraint(
            "starts_with(customer_token_secret, 'gAAAA')", name="secret_encrypted"
        ),
        Index("uq_widget_settings_site_key", "site_key", unique=True),
    )

    shop_id: Mapped[str] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    site_key: Mapped[str]
    allowed_domains: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    customer_token_secret: Mapped[str | None]
