"""Saves the state of every chat in Postgres, so a paused one survives a restart.

Create its tables, once per database: uv run python -m app.checkpoints
"""

from functools import lru_cache

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import database_url


@lru_cache
def checkpointer() -> PostgresSaver:
    pool = ConnectionPool(
        database_url(),
        min_size=1,
        max_size=5,
        # What PostgresSaver.from_conn_string sets for its own connection.
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        # Neon closes idle connections, so test each one before using it.
        check=ConnectionPool.check_connection,
        open=True,
    )
    return PostgresSaver(pool)


if __name__ == "__main__":
    saver = checkpointer()
    saver.setup()
    saver.conn.close()
    print("Chat state tables are ready")
