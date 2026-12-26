"""Saves the state of every chat in Postgres, so a paused one survives a restart.

app/library_tables.py creates the tables.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import database_url
from app.db import SET_SHOP, check_app_role


class ShopPool(ConnectionPool):
    """Gives out connections that see only the chats of one shop."""

    def __init__(self, shop_id: str, **settings) -> None:
        self.shop_id = shop_id
        super().__init__(database_url(), **settings)

    @contextmanager
    def connection(self, timeout: float | None = None) -> Iterator[Connection]:
        with super().connection(timeout) as connection, connection.transaction():
            connection.execute(SET_SHOP, (self.shop_id,))
            yield connection


@lru_cache
def checkpointer(shop_id: str) -> PostgresSaver:
    check_app_role()
    pool = ShopPool(
        shop_id,
        min_size=1,
        max_size=5,
        # What PostgresSaver.from_conn_string sets for its own connection.
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        # Neon closes idle connections, so test each one before using it.
        check=ConnectionPool.check_connection,
        open=True,
    )
    return PostgresSaver(pool)
