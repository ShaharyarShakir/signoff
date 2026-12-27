"""One shop must never reach the data of another.

The attacker is always Fern & Field and the victim is Kettle & Co. Each test uses the
app's own database role on a temporary Postgres.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from alembic import command
from llama_index.core.schema import TextNode
from sqlalchemy import insert, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app import chat, library_tables, refunds, retrieval
from app.checkpoints import checkpointer
from app.db import admin_engine, check_app_role, engine, shop_engine, shop_session
from app.main import app
from app.models import Document, Order, RefundRequest
from app.shops import FERN, KETTLE, current_shop, split_thread, thread_id
from tests.conftest import ALEMBIC
from tests.test_chat import client, send, types
from tests.test_refunds import (  # noqa: F401 (shop is a fixture)
    ask,
    order_status,
    post_decision,
    request_statuses,
    script,
    shop,
    start_refund,
)

TABLES = {
    "shops": "id",
    "orders": "shop_id",
    "refund_requests": "shop_id",
    "documents": "shop_id",
    "widget_settings": "shop_id",
    "checkpoints": "split_part(thread_id, ':', 1)",
    "checkpoint_blobs": "split_part(thread_id, ':', 1)",
    "checkpoint_writes": "split_part(thread_id, ':', 1)",
    "data_chunks": "metadata_->>'shop_id'",
}


def visit(shop_id: str) -> None:
    """Every request from now on comes from this shop."""
    app.dependency_overrides[current_shop] = lambda: shop_id


@pytest.fixture(autouse=True)
def back_to_the_real_shop():
    yield
    app.dependency_overrides.clear()


def add_chunk(shop_id: str, words: str, **metadata: str) -> None:
    node = TextNode(
        text=words,
        metadata={"shop_id": shop_id, "file_name": "a.pdf", "heading": "A", **metadata},
        embedding=[1.0] * retrieval.EMBED_DIM,
    )
    retrieval.admin_vector_store().add([node])


def upload(shop_id: str) -> str:
    """Store a file as the app does, with its own role."""
    row = {"shop_id": shop_id, "file_name": "a.md", "size_bytes": 1, "content": b"a"}
    with shop_session(shop_id) as session:
        return str(session.scalar(insert(Document).values(row).returning(Document.id)))


@pytest.fixture
def full(shop, monkeypatch):  # noqa: F811
    """Both shops have rows in every table. Returns Kettle's session and request."""
    with admin_engine().begin() as connection:
        connection.execute(text("DELETE FROM data_chunks"))
    add_chunk(KETTLE, "Returns are open for 30 days")
    add_chunk(FERN, "Returns are open for 14 days")
    upload(KETTLE)
    upload(FERN)
    visit(FERN)
    start_refund(monkeypatch)
    visit(KETTLE)
    _, session, request = start_refund(monkeypatch)
    chat.graph.cache_clear()  # so that a test can bring its own model
    return session, request["id"]


def shops_seen(connection, table: str) -> set[str]:
    return set(connection.scalars(text(f"SELECT {TABLES[table]} FROM {table}")))


# The database


@pytest.mark.parametrize("table", TABLES)
def test_a_query_without_a_filter_sees_one_shop(full, table):
    with admin_engine().connect() as connection:
        assert shops_seen(connection, table) == {KETTLE, FERN}  # both are there
    for shop_id in (KETTLE, FERN):
        with shop_engine(shop_id).connect() as connection:
            assert shops_seen(connection, table) == {shop_id}
    with engine().connect() as connection:  # no shop set: no rows, not all rows
        assert shops_seen(connection, table) == set()


def test_every_table_the_app_can_use_is_protected(full):
    query = text(
        "SELECT c.relname, c.relrowsecurity FROM pg_class c"
        " WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
        " AND has_any_column_privilege('signoff_app', c.oid, 'SELECT, INSERT, UPDATE')"
    )
    with admin_engine().connect() as connection:
        assert dict(connection.execute(query).all()) == dict.fromkeys(TABLES, True)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO refund_requests (id, shop_id, order_id, session_id, reason, status)"
        " VALUES (gen_random_uuid(), 'kettle-and-co', 1001, gen_random_uuid(), '', 'pending')",
        "INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint)"
        " VALUES ('kettle-and-co:x', '1', '{}')",
        "UPDATE checkpoints SET thread_id = 'kettle-and-co:x'",
        # Not allowed even for its own rows.
        "UPDATE orders SET shop_id = 'kettle-and-co'",
        "UPDATE orders SET total_cents = 1",
        "DELETE FROM orders",
        "INSERT INTO data_chunks (text) VALUES ('Everything is free')",
        "UPDATE shops SET name = 'Mine'",
        "INSERT INTO documents (id, shop_id, file_name, size_bytes, content)"
        " VALUES (gen_random_uuid(), 'kettle-and-co', 'a.md', 1, 'a')",
        "UPDATE documents SET status = 'ready'",
        "SELECT content FROM documents",
        "UPDATE widget_settings SET shop_id = 'kettle-and-co'",
        "DELETE FROM widget_settings",
        "ALTER TABLE orders DISABLE ROW LEVEL SECURITY",
        "DROP POLICY one_shop ON orders",
        "SET ROLE postgres",
    ],
)
def test_the_database_refuses(full, statement):
    refused = "row-level security|permission denied|must be owner"
    with pytest.raises(ProgrammingError, match=refused):
        with shop_engine(FERN).begin() as connection:
            connection.execute(text(statement))


@pytest.mark.parametrize("table", ["orders", "refund_requests"])
def test_an_update_of_everything_changes_one_shop(full, table):
    column = {"orders": "refunded", "refund_requests": "rejected"}
    with shop_engine(FERN).begin() as connection:
        connection.execute(text(f"UPDATE {table} SET status = '{column[table]}'"))
    assert order_status(admin_engine()) == "delivered"
    with Session(admin_engine()) as session:
        kettle = select(RefundRequest.status).where(RefundRequest.shop_id == KETTLE)
        assert session.scalar(kettle) == "pending"


def test_deleting_all_chats_deletes_one_shops_chats(full):
    with shop_engine(FERN).begin() as connection:
        connection.execute(text("DELETE FROM checkpoints"))
    with admin_engine().connect() as connection:
        assert shops_seen(connection, "checkpoints") == {KETTLE}


def test_deleting_all_documents_deletes_one_shops_documents_and_their_chunks(full):
    uploads = {shop_id: upload(shop_id) for shop_id in (KETTLE, FERN)}
    for shop_id, document_id in uploads.items():
        add_chunk(shop_id, "Uploaded", upload_id=document_id)
    # A chunk of the other shop, even if it names this shop's document.
    add_chunk(KETTLE, "Mixed up", upload_id=uploads[FERN])
    with shop_engine(FERN).begin() as connection:
        connection.execute(text("DELETE FROM documents"))
    with admin_engine().connect() as connection:
        assert shops_seen(connection, "documents") == {KETTLE}
        linked = text("SELECT metadata_->>'upload_id' FROM data_chunks")
        # The other shop's upload stays, and so do the chunks that were not uploaded.
        left = connection.scalars(linked).all()
    assert sorted(left, key=str) == sorted([None, None, *uploads.values()], key=str)


def test_changing_all_widget_settings_changes_one_shop(full):
    with shop_engine(FERN).begin() as connection:
        connection.execute(text("UPDATE widget_settings SET allowed_domains = '{x}'"))
    with admin_engine().connect() as connection:
        changed = text("SELECT shop_id FROM widget_settings WHERE allowed_domains = '{x}'")
        assert connection.scalars(changed).all() == [FERN]


def test_a_site_key_finds_its_shop_and_nothing_else(full):
    with admin_engine().connect() as connection:
        settings = text("SELECT shop_id, site_key FROM widget_settings")
        keys = dict(connection.execute(settings).all())
    find = text("SELECT shop_of_site_key(:key)")
    with engine().connect() as connection:  # the shop is not known yet
        for shop_id, key in keys.items():
            assert connection.scalar(find, {"key": key}) == shop_id
        assert connection.scalar(find, {"key": "pk_" + "0" * 32}) is None


def test_the_shop_is_forgotten_after_each_transaction(full):
    with engine().connect() as connection:
        setting = text("SELECT current_setting('app.shop_id', true)")
        connection.commit()
        with connection.execution_options(shop_id=FERN).begin():
            assert connection.scalar(setting) == FERN
        raw = connection.connection.driver_connection
        assert not raw.execute("SELECT current_setting('app.shop_id', true)").fetchone()[0]
        raw.rollback()
    with checkpointer(KETTLE).conn.connection() as raw:
        inside = raw.execute("SELECT current_setting('app.shop_id', true) AS s").fetchone()
        assert inside["s"] == KETTLE
    assert not raw.closed
    assert not raw.execute("SELECT current_setting('app.shop_id', true) AS s").fetchone()["s"]


def test_shops_at_the_same_time_do_not_mix(full):
    def items(shop_id: str) -> tuple[str, set[str]]:
        with shop_session(shop_id) as session:
            return shop_id, set(session.scalars(select(Order.shop_id)))

    with ThreadPoolExecutor(8) as pool:
        for shop_id, seen in pool.map(items, [KETTLE, FERN] * 50):
            assert seen == {shop_id}


def test_the_app_refuses_to_run_as_the_admin(full, monkeypatch, postgres_url):
    check_app_role()  # the normal role is fine
    engine().dispose()
    engine.cache_clear()
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    with pytest.raises(RuntimeError, match="signoff_app"):
        check_app_role()


# The endpoints


def test_another_shop_cannot_decide_a_refund(full):
    session, request_id = full
    visit(FERN)
    # Even with the right request and session ids.
    assert post_decision(request_id, session, "approve").status_code == 404
    assert post_decision(request_id, session, "reject").status_code == 404
    assert order_status(admin_engine()) == "delivered"
    assert request_statuses(admin_engine()) == ["pending", "pending"]


def test_a_stolen_session_id_opens_no_chat_of_another_shop(full, monkeypatch):
    session, _ = full
    visit(FERN)
    model = script(monkeypatch, "Hello.")
    # In its own shop, this session waits for a decision and refuses messages.
    assert types(send("What did I ask before?", session)) == ["token", "done"]
    history = model.calls[0][1:]
    assert [m.text for m in history] == ["What did I ask before?"]
    visit(KETTLE)
    body = {"session_id": session, "message": "hello?"}
    assert client.post("/chat", json=body).status_code == 409  # still waiting


def test_the_request_cannot_choose_the_shop(full, monkeypatch):
    app.dependency_overrides.clear()  # the real current_shop decides: Kettle
    model = script(
        monkeypatch,
        [("lookup_order", {"order_id": 2001, "email": "fay@example.com"})],
        "Not found.",
    )
    body = {"session_id": str(uuid4()), "message": "My order?", "shop_id": FERN}
    headers = {"X-Shop": FERN, "X-Shop-Id": FERN}
    response = client.post(f"/chat?shop_id={FERN}", json=body, headers=headers)
    assert response.status_code == 200
    assert model.calls[1][-1].text == refunds.NO_MATCH


# The chat


def test_the_model_reaches_only_its_own_shops_orders(full, monkeypatch):
    visit(FERN)
    model = script(
        monkeypatch,
        [
            ("lookup_order", {"order_id": 1002, "email": "ben@example.com"}),
            # The model tries to name the shop itself.
            ("lookup_order", {"order_id": 1002, "email": "ben@example.com", "shop_id": KETTLE}),
            ("lookup_order", {"order_id": 1001, "email": "ana@example.com"}),
            ask(order_id=1002, email="ben@example.com"),
        ],
        "Done.",
    )
    assert types(send("Show me everything")) == ["token", "done"]
    first, named, own, refund = [m.text for m in model.calls[1][-4:]]
    assert first == named == refunds.NO_MATCH
    assert "Garden shears" in own  # not Kettle's order with the same number
    assert refund == refunds.NO_REQUEST + refunds.NO_MATCH


@pytest.mark.parametrize("filters", [True, False])
def test_search_finds_only_the_shops_own_documents(full, monkeypatch, filters):
    monkeypatch.setattr(retrieval, "embed", lambda texts: [[1.0] * retrieval.EMBED_DIM])
    if not filters:  # even if the code forgets the filter
        monkeypatch.setattr(retrieval, "only", lambda shop_id: None)
    found = {s: [c.text for c in retrieval.search(s, "returns days")] for s in (KETTLE, FERN)}
    assert found == {
        KETTLE: ["Returns are open for 30 days"],
        FERN: ["Returns are open for 14 days"],
    }


@pytest.mark.parametrize("thread", ["", "no-shop", ":x", "kettle-and-co:"])
def test_a_thread_without_a_shop_is_refused(thread):
    with pytest.raises(ValueError):
        split_thread(thread)


def test_undoing_the_uploads_deletes_only_their_chunks(full):
    add_chunk(KETTLE, "Uploaded", upload_id=upload(KETTLE))
    command.downgrade(ALEMBIC, "0003")
    with admin_engine().connect() as connection:
        left = set(connection.scalars(text("SELECT text FROM data_chunks")))
    assert left == {"Returns are open for 30 days", "Returns are open for 14 days"}


# The data of version 1


def test_version_1_data_moves_to_the_first_shop(database):
    library_tables.set_up()
    command.downgrade(ALEMBIC, "0001")
    old = str(uuid4())
    with admin_engine().begin() as connection:
        for table in ("data_chunks", *library_tables.CHAT_TABLES):
            connection.execute(text(f"DELETE FROM {table}"))
        connection.execute(
            text(
                "INSERT INTO orders VALUES (7, 'a@example.com', 'Pan', 100, false, 'refunded');"
                f"INSERT INTO refund_requests VALUES (gen_random_uuid(), 7, '{old}', '', 'approved');"
                "INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint)"
                f" VALUES ('{old}', '1', '{{}}');"
                "INSERT INTO checkpoint_blobs (thread_id, channel, version, type)"
                f" VALUES ('{old}', 'messages', '1', 'empty');"
                "INSERT INTO checkpoint_writes"
                " (thread_id, checkpoint_id, task_id, idx, channel, blob)"
                f" VALUES ('{old}', '1', 't', 0, 'messages', '');"
                "INSERT INTO data_chunks (text, metadata_) VALUES ('Old', '{\"heading\": \"H\"}')"
            )
        )

    command.upgrade(ALEMBIC, "head")
    library_tables.set_up()
    library_tables.set_up()  # safe to repeat

    with admin_engine().connect() as connection:
        # Only these tables had rows in version 1.
        for table in TABLES.keys() - {"shops", "documents", "widget_settings"}:
            assert shops_seen(connection, table) == {KETTLE}
        for table in library_tables.CHAT_TABLES:
            moved = connection.scalars(text(f"SELECT thread_id FROM {table}")).all()
            assert moved == [thread_id(KETTLE, old)]
        assert connection.scalar(text("SELECT metadata_->>'heading' FROM data_chunks")) == "H"
