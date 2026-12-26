"""Database connections.

The app connects as a role that Postgres limits to one shop: the row-level security
policies compare each row with the setting app.shop_id. Without it, no row matches.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine, event, make_url, text
from sqlalchemy.orm import Session

from app.config import admin_database_url, database_url

# The "true" ends the setting with the transaction. Neon's pooler hands a connection
# to another client after each transaction, so a longer setting would reach them.
SET_SHOP = "SELECT set_config('app.shop_id', %s, true)"


def _create(url: str) -> Engine:
    # Neon closes idle connections, so test each one before using it.
    # hide_parameters keeps emails and session ids out of error messages.
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        pool_pre_ping=True,
        hide_parameters=True,
    )


@lru_cache
def engine() -> Engine:
    created = _create(database_url())

    @event.listens_for(created, "begin")
    def set_shop(connection: Connection) -> None:
        shop_id = connection.get_execution_options().get("shop_id", "")
        connection.exec_driver_sql(SET_SHOP, (shop_id,))

    return created


def shop_engine(shop_id: str) -> Engine:
    """The app's engine, limited to one shop. All shops share its connections."""
    return engine().execution_options(shop_id=shop_id)


@contextmanager
def shop_session(shop_id: str) -> Iterator[Session]:
    """One transaction that sees and changes only the rows of this shop."""
    with Session(shop_engine(shop_id)) as session, session.begin():
        yield session


@lru_cache
def admin_engine() -> Engine:
    """Sees every shop. For migrations and setup commands, never for a request."""
    return _create(admin_database_url())


def check_app_role() -> None:
    """Stop if DATABASE_URL has a role that row-level security does not limit."""
    with engine().connect() as connection:
        unlimited = connection.scalar(
            text(
                "SELECT r.rolsuper OR r.rolbypassrls OR EXISTS ("
                "  SELECT FROM pg_tables t WHERE t.schemaname = 'public'"
                "  AND pg_has_role(current_user, t.tableowner, 'MEMBER'))"
                " FROM pg_roles r WHERE r.rolname = current_user"
            )
        )
    if unlimited:
        raise RuntimeError("DATABASE_URL must use the signoff_app role")
