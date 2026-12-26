"""shops and row-level security

The data of version 1 goes to the first demo shop.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FIRST_SHOP = "kettle-and-co"
PENDING_INDEX = "uq_refund_requests_pending_session"


def upgrade() -> None:
    op.create_table(
        "shops",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shops")),
        sa.CheckConstraint("id ~ '^[a-z0-9-]+$'", name=op.f("ck_shops_id_format")),
    )
    op.execute(
        "INSERT INTO shops (id, name) VALUES"
        f" ('{FIRST_SHOP}', 'Kettle & Co'), ('fern-and-field', 'Fern & Field')"
    )

    # The default fills the existing rows. It is removed at once, so that new code
    # cannot forget the shop.
    for table in ("orders", "refund_requests"):
        op.add_column(
            table,
            sa.Column("shop_id", sa.Text(), nullable=False, server_default=FIRST_SHOP),
        )
        op.alter_column(table, "shop_id", server_default=None)

    op.drop_constraint(op.f("fk_refund_requests_order_id"), "refund_requests")
    op.drop_constraint(op.f("pk_orders"), "orders")
    op.create_primary_key(op.f("pk_orders"), "orders", ["shop_id", "id"])
    op.create_foreign_key(op.f("fk_orders_shop_id"), "orders", "shops", ["shop_id"], ["id"])
    op.create_foreign_key(
        op.f("fk_refund_requests_order"),
        "refund_requests",
        "orders",
        ["shop_id", "order_id"],
        ["shop_id", "id"],
    )
    op.drop_index(PENDING_INDEX, "refund_requests")
    op.create_index(
        PENDING_INDEX,
        "refund_requests",
        ["shop_id", "session_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # The role of the app. It cannot log in until the owner gives it a password (see
    # docs/deploy.md). Roles belong to the whole server, so it may exist already.
    op.execute(
        "DO $$ BEGIN"
        " IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'signoff_app') THEN"
        " CREATE ROLE signoff_app NOLOGIN; END IF; END $$"
    )
    # A policy decides which rows, a grant decides which actions. Without the setting,
    # current_setting gives NULL and no row matches. The rule also covers new rows.
    for table, column in (("shops", "id"), ("orders", "shop_id"), ("refund_requests", "shop_id")):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY one_shop ON {table}"
            f" USING ({column} = current_setting('app.shop_id', true))"
        )
    op.execute("GRANT SELECT ON shops TO signoff_app")
    op.execute("GRANT SELECT, UPDATE (status) ON orders TO signoff_app")
    op.execute("GRANT SELECT, INSERT, UPDATE (status) ON refund_requests TO signoff_app")


def downgrade() -> None:
    """Deletes the orders and refund requests of all other shops.

    The role stays: it may have a password, and rights on the library tables.
    """
    op.execute(f"DELETE FROM refund_requests WHERE shop_id <> '{FIRST_SHOP}'")
    op.execute(f"DELETE FROM orders WHERE shop_id <> '{FIRST_SHOP}'")
    for table in ("orders", "refund_requests"):
        op.execute(f"REVOKE ALL ON {table} FROM signoff_app")
        op.execute(f"DROP POLICY one_shop ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.drop_constraint(op.f("fk_refund_requests_order"), "refund_requests")
    op.drop_constraint(op.f("fk_orders_shop_id"), "orders")
    op.drop_constraint(op.f("pk_orders"), "orders")
    op.create_primary_key(op.f("pk_orders"), "orders", ["id"])
    op.create_foreign_key(
        op.f("fk_refund_requests_order_id"), "refund_requests", "orders", ["order_id"], ["id"]
    )
    op.drop_index(PENDING_INDEX, "refund_requests")
    op.create_index(
        PENDING_INDEX,
        "refund_requests",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    for table in ("orders", "refund_requests"):
        op.drop_column(table, "shop_id")
    op.drop_table("shops")
