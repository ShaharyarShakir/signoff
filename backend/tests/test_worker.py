"""The worker and its queue, on a temporary Postgres. The embeddings are made up."""

import logging
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from llama_index.core.schema import TextNode
from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app import documents, ingest, library_tables, retrieval, worker
from app.db import admin_engine, shop_session
from app.models import Document
from app.shops import FERN, KETTLE

VECTOR = [1.0] * retrieval.EMBED_DIM


def fake_embed(texts):
    return [VECTOR for _ in texts]


@pytest.fixture
def queue(database, monkeypatch):
    library_tables.set_up()
    with admin_engine().begin() as connection:
        connection.execute(text("DELETE FROM data_chunks"))
    monkeypatch.setattr(ingest, "embed", fake_embed)
    monkeypatch.setattr(retrieval, "embed", fake_embed)


def upload(content: bytes = b"# A\nReturns take 9 days.", shop=KETTLE, name="a.md"):
    row = {"shop_id": shop, "file_name": name, "size_bytes": len(content), "content": content}
    with shop_session(shop) as session:
        return session.scalar(insert(Document).values(row).returning(Document.id))


def row(document_id) -> Document:
    with Session(admin_engine()) as session:
        return session.get(Document, document_id)


def chunks() -> list[tuple[str, str, str]]:
    query = text(
        "SELECT metadata_->>'upload_id', metadata_->>'shop_id', text FROM data_chunks"
    )
    with admin_engine().connect() as connection:
        return [tuple(found) for found in connection.execute(query)]


def time_passes(minutes: int) -> None:
    with admin_engine().begin() as connection:
        connection.execute(
            text("UPDATE documents SET claimed_at = claimed_at - make_interval(mins => :m)"),
            {"m": minutes},
        )


def new_chunk(words: str, job: worker.Job) -> TextNode:
    metadata = {"shop_id": job.shop_id, "upload_id": str(job.id), "file_name": "a", "heading": "a"}
    return TextNode(text=words, metadata=metadata, embedding=VECTOR)


def test_an_empty_queue_stops(queue):
    assert worker.run() == 0


def test_a_document_answers_only_in_its_shop(queue):
    mine = upload(b"# Returns\nReturns take 9 days.", KETTLE, "kettle.md")
    theirs = upload(b"Returns take 3 days.", FERN, "fern.md")
    assert worker.run() == 0
    assert [row(i).status for i in (mine, theirs)] == ["ready", "ready"]
    assert sorted(chunks()) == sorted(
        [
            (str(mine), KETTLE, "# Returns\nReturns take 9 days."),
            (str(theirs), FERN, "Returns take 3 days."),
        ]
    )
    [found] = retrieval.search(KETTLE, "returns days")
    assert (found.file_name, found.heading) == ("kettle.md", "Returns")
    [found] = retrieval.search(FERN, "returns days")
    assert (found.file_name, found.heading) == ("fern.md", "fern.md")


def test_the_ids_are_not_part_of_the_embedded_text(queue, monkeypatch):
    seen = []
    monkeypatch.setattr(ingest, "embed", lambda texts: seen.extend(texts) or fake_embed(texts))
    document_id = upload()
    worker.run()
    assert "Returns" in seen[0]
    assert str(document_id) not in seen[0] and KETTLE not in seen[0]


def test_the_oldest_document_is_first(queue):
    old, new = upload(), upload()
    assert [worker.claim(set()).id, worker.claim(set()).id] == [old, new]


def test_a_row_that_another_worker_holds_is_skipped(queue):
    old, new = upload(), upload()
    with admin_engine().connect() as other:
        other.execute(select(Document.id).where(Document.id == old).with_for_update())
        found = []
        thread = threading.Thread(target=lambda: found.append(worker.claim(set())), daemon=True)
        thread.start()
        thread.join(5)
        assert not thread.is_alive(), "it waited for the lock"
        assert found[0].id == new


def test_a_claim_lasts_15_minutes_and_there_are_3_attempts(queue):
    document_id = upload()
    for attempt in (1, 2, 3):
        assert worker.claim(set()).attempts == attempt
        time_passes(14)
        assert worker.claim(set()) is None  # still claimed
        assert row(document_id).status == "pending"
        time_passes(2)
    assert worker.claim(set()) is None
    assert (row(document_id).status, row(document_id).attempts) == ("failed", 3)


@pytest.mark.parametrize(
    ("name", "content"),
    [("a.md", b"# Only a heading"), ("a.md", b"\xff"), ("a.md", b"word " * 20)],
)
def test_an_unreadable_file_fails_at_once(queue, monkeypatch, name, content):
    if content.startswith(b"word"):  # too many chunks
        monkeypatch.setattr(worker, "MAX_CHUNKS", 1)
        monkeypatch.setattr(ingest, "CHUNK_TOKENS", 8)
        monkeypatch.setattr(ingest, "CHUNK_OVERLAP", 0)
    document_id = upload(content, name=name)
    assert worker.run() == 0
    assert (row(document_id).status, row(document_id).attempts) == ("failed", 1)
    assert chunks() == []


def test_nul_characters_are_removed(queue, monkeypatch):
    monkeypatch.setattr(worker, "parse", lambda suffix, content: "a\0b")
    upload()
    worker.run()
    assert [words for _, _, words in chunks()] == ["ab"]


def test_when_a_service_is_down_the_file_waits(queue, monkeypatch):
    def down(texts):
        if "secret" in texts[0]:
            raise RuntimeError("Cloudflare embeddings failed with status 503")
        return fake_embed(texts)

    monkeypatch.setattr(ingest, "embed", down)
    broken = upload(b"secret")
    fine = upload(b"fine")
    for _ in range(4):  # more often than there are attempts
        assert worker.run() == 1
    waiting = row(broken)
    assert (waiting.status, waiting.attempts, waiting.claimed_at) == ("pending", 0, None)
    assert row(fine).status == "ready"  # the one behind it was not blocked
    monkeypatch.setattr(ingest, "embed", fake_embed)
    assert worker.run() == 0
    assert row(broken).status == "ready"


def test_a_later_attempt_replaces_the_chunks_of_an_earlier_one(queue):
    other = upload()
    worker.run()
    document_id = upload()
    job = worker.claim(set())
    retrieval.admin_vector_store().add([new_chunk("left by a crash", job)])
    time_passes(16)
    worker.run()
    assert sorted(i for i, _, _ in chunks()) == sorted([str(other), str(document_id)])
    assert "left by a crash" not in [words for _, _, words in chunks()]


def test_a_late_worker_does_not_overwrite_a_newer_one(queue):
    upload()
    late = worker.claim(set())
    time_passes(16)
    newer = worker.claim(set())
    assert worker.store(late, [new_chunk("late", late)]) is False  # newer still works
    assert chunks() == []
    assert worker.store(newer, [new_chunk("newer", newer)]) is True
    assert worker.store(late, [new_chunk("late", late)]) is False
    worker.fail(late)
    worker.release(late)
    assert [words for _, _, words in chunks()] == ["newer"]
    assert (row(late.id).status, row(late.id).attempts) == ("ready", 2)


def test_a_late_worker_is_still_late_after_the_newer_one_gave_up(queue):
    upload()
    late = worker.claim(set())
    time_passes(16)
    worker.release(worker.claim(set()))  # attempts is 1 again, as for the late one
    assert worker.store(late, [new_chunk("late", late)]) is False
    assert chunks() == []


def test_a_document_deleted_while_it_is_parsed_leaves_nothing(queue, monkeypatch):
    document_id = upload()

    def delete_then_embed(texts):
        documents.delete_document(document_id, KETTLE)
        return fake_embed(texts)

    monkeypatch.setattr(ingest, "embed", delete_then_embed)
    assert worker.run() == 0
    assert row(document_id) is None and chunks() == []


def test_a_delete_while_the_chunks_are_stored_removes_them_too(queue, monkeypatch):
    document_id = upload()
    delete = threading.Thread(
        target=documents.delete_document, args=(document_id, KETTLE), daemon=True
    )
    real = retrieval.admin_vector_store
    waited = []

    def slow_store():
        store = real()
        add = store.add

        def add_during_a_delete(nodes):
            delete.start()
            delete.join(1)
            waited.append(delete.is_alive())
            return add(nodes)

        object.__setattr__(store, "add", add_during_a_delete)
        return store

    monkeypatch.setattr(worker, "admin_vector_store", slow_store)
    worker.run()
    delete.join(5)
    assert waited == [True]  # the delete had to wait for the worker
    assert row(document_id) is None and chunks() == []


def test_logs_have_ids_but_no_file_names_or_text(queue, monkeypatch, caplog, capfd):
    caplog.set_level(logging.DEBUG)

    def down(texts):
        raise RuntimeError(f"cannot embed {texts}")

    monkeypatch.setattr(ingest, "embed", down)
    waiting = upload(b"secretwords", name="secretname.md")
    failed = upload(b"# secretwords", name="secretname.md")
    worker.run()
    logged = caplog.text + "".join(capfd.readouterr())
    assert str(waiting) in logged and str(failed) in logged
    assert "secretname" not in logged and "secretwords" not in logged


def test_without_docling_the_worker_claims_nothing(queue, monkeypatch):
    document_id = upload()
    monkeypatch.setattr(worker, "find_spec", lambda name: None)
    assert worker.main() == 1
    assert row(document_id).attempts == 0


# The parser's process


def fake_parser(monkeypatch, code: str) -> None:
    """Runs code instead of the parser. sys.argv[2] is the file for the text."""
    monkeypatch.setattr(worker, "PARSER", [sys.executable, "-c", code])


def test_the_parser_gets_no_secrets_and_not_the_file_name(monkeypatch):
    for name in ("DATABASE_URL", "ADMIN_DATABASE_URL", "CLOUDFLARE_API_TOKEN", "GROQ_API_KEY"):
        monkeypatch.setenv(name, "secretvalue")
    fake_parser(
        monkeypatch,
        "import os, sys; open(sys.argv[2], 'w').write(f'{dict(os.environ)} {sys.argv[1]}')",
    )
    seen = worker.parse(".pdf", b"%PDF-")
    assert "PATH" in seen and seen.endswith("upload.pdf")
    assert "secretvalue" not in seen and "DATABASE_URL" not in seen


@pytest.mark.parametrize(
    ("code", "error"),
    [
        (f"raise SystemExit({worker.UNREADABLE})", worker.Unreadable),
        ("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", worker.Unreadable),
        ("import time; time.sleep(30)", worker.Unreadable),
        (f"raise SystemExit({worker.NOT_READY})", worker.ParserNotReady),
        ("import no_such_module", worker.ParserNotReady),
    ],
)
def test_a_parser_that_fails(monkeypatch, code, error):
    fake_parser(monkeypatch, code)
    monkeypatch.setattr(worker, "PARSE_SECONDS", 2)
    with pytest.raises(error):
        worker.parse(".pdf", b"%PDF-")


def test_text_that_is_too_long_is_refused(monkeypatch):
    monkeypatch.setattr(worker, "MAX_MARKDOWN", 10)
    fake_parser(monkeypatch, "import sys; open(sys.argv[2], 'w').write('a' * 11)")
    with pytest.raises(worker.Unreadable):
        worker.parse(".pdf", b"%PDF-")


def test_the_memory_limit_stops_a_big_allocation():
    code = "from app.worker import limit_memory; limit_memory(1024**3); bytearray(2 * 1024**3)"
    backend = Path(worker.__file__).parent.parent
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True
    )
    assert "MemoryError" in result.stderr


def test_the_parser_limits_its_memory_first(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(worker, "limit_memory", lambda: calls.append("limit"))

    def converter():
        calls.append("docling")
        raise ImportError

    monkeypatch.setattr(worker, "docling_converter", converter)
    assert worker.parse_in_child(tmp_path / "a.pdf", tmp_path / "b") == worker.NOT_READY
    assert calls[0] == "limit"


def test_the_real_parser_reads_a_docx():
    """With the real process, limits and environment. Needs the group "ingest"."""
    pytest.importorskip("docling")
    seed = ingest.DOCS_DIR / "warranty.docx"
    assert "## Electric items" in worker.parse(".docx", seed.read_bytes())
    with pytest.raises(worker.Unreadable):
        worker.parse(".docx", b"PK not a document")
    with pytest.raises(worker.Unreadable):
        worker.parse(".pdf", b"%PDF- not a document")
