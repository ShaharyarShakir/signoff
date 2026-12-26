"""The tables of LangGraph (saved chats) and LlamaIndex (document chunks).

Create and protect them, after the migrations. Safe to repeat:
uv run python -m app.library_tables

The libraries create these tables, so Alembic does not manage them. The app gets its
rights on a table together with the policy, so it can never read an unprotected one.
"""

from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import Connection, text

from app.config import admin_database_url
from app.db import admin_engine
from app.retrieval import admin_vector_store
from app.shops import KETTLE

CHAT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def protect(connection: Connection, table: str, shop_of_row: str, rights: str) -> None:
    for statement in (
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"DROP POLICY IF EXISTS one_shop ON {table}",
        f"CREATE POLICY one_shop ON {table}"
        f" USING ({shop_of_row} = current_setting('app.shop_id', true))",
        f"GRANT {rights} ON {table} TO signoff_app",
    ):
        connection.execute(text(statement))


def adopt_version_1(connection: Connection) -> None:
    """Rows of version 1 have no shop. Give them to the first one."""
    shop = {"shop": KETTLE}
    for table in CHAT_TABLES:
        connection.execute(
            text(
                f"UPDATE {table} SET thread_id = :shop || ':' || thread_id"
                " WHERE position(':' in thread_id) = 0"
            ),
            shop,
        )
    connection.execute(
        text(
            "UPDATE data_chunks SET metadata_ = (metadata_::jsonb"
            " || jsonb_build_object('shop_id', CAST(:shop AS text)))::json"
            " WHERE metadata_->>'shop_id' IS NULL"
        ),
        shop,
    )


def set_up() -> None:
    with PostgresSaver.from_conn_string(admin_database_url()) as saver:
        saver.setup()
    admin_vector_store().add([])  # creates the table on first use
    with admin_engine().begin() as connection:
        adopt_version_1(connection)
        for table in CHAT_TABLES:
            protect(
                connection,
                table,
                "split_part(thread_id, ':', 1)",
                "SELECT, INSERT, UPDATE, DELETE",
            )
        protect(connection, "data_chunks", "(metadata_->>'shop_id')", "SELECT")


if __name__ == "__main__":
    set_up()
    print("The tables for chats and document chunks are ready")
