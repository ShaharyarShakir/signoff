"""Read the uploaded documents and store their chunks. Run on the laptop, never on
Render. It empties the queue and stops:

uv run --env-file .env --group ingest python -m app.worker

The queue is the table documents: every row with the status "pending".

1. Claim the oldest one: note the time, count the attempt, and commit at once.
2. Parse, split and embed it, without holding a lock. This takes long.
3. Lock the row again. If it is still ours, replace its chunks and set it "ready".

A worker that crashes leaves its claim behind. After 15 minutes another run takes over,
and after 3 attempts the document has failed. So does a document with any other error.
A file that cannot be read fails at once. When a service is down, the claim is taken
back: an outage uses up no attempts.
"""

import json
import logging
import os
import resource
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx2
from llama_index.core.schema import TextNode
from llama_index.core.vector_stores.types import MetadataFilter, MetadataFilters
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, undefer

from app.config import cloudflare_setting
from app.db import admin_engine
from app.ingest import add_vectors, docling_converter, split, to_markdown
from app.models import Document
from app.retrieval import EmbeddingsUnavailable, admin_vector_store, only

# Not __name__: that is "__main__" here.
logger = logging.getLogger("app.worker")
# At DEBUG, LlamaIndex logs the text of each chunk.
logging.getLogger("llama_index").setLevel(logging.WARNING)

LEASE = timedelta(minutes=15)
MAX_ATTEMPTS = 3

# Parsing and splitting run in their own process: a bad file can then only use this much.
PARSER = [sys.executable, "-m", "app.worker", "parse"]
PARSE_SECONDS = 10 * 60  # less than the lease, which also has to cover embedding
MEMORY_LIMIT = 4 * 1024**3
MAX_OUTPUT = 30 * 1024**2  # bytes of chunks, as JSON
# One upload must not use up the free embeddings of a day, which search needs too.
MAX_CHUNKS = 5000
# All that the parser gets from our environment. Nothing secret is in here.
PARSER_ENVIRONMENT = (
    "PATH",
    "HOME",
    "LANG",
    "LD_LIBRARY_PATH",
    "TMPDIR",
    "HF_HOME",
    "XDG_CACHE_HOME",
)
# Exit codes of the parser
UNREADABLE = 4
NOT_READY = 3


class Unreadable(Exception):
    """The file is the problem, so another attempt would fail too."""


class ParserNotReady(Exception):
    """Docling could not start, for example while it cannot download its models."""


# Nothing is wrong with the document, so these do not count as an attempt.
OUTAGES = (ParserNotReady, EmbeddingsUnavailable, httpx2.TransportError, OperationalError)


@dataclass
class Job:
    id: UUID
    shop_id: str
    file_name: str
    content: bytes
    # Together they say whose turn it is. Another claim changes them.
    attempts: int
    claimed_at: datetime


# The queue


def claim(skip: set[UUID]) -> Job | None:
    expired = Document.claimed_at < func.now() - LEASE
    pending = Document.status == "pending"
    with Session(admin_engine()) as session, session.begin():
        # A worker crashed on the last attempt, so nobody else reported it.
        session.execute(
            update(Document)
            .where(pending, Document.attempts >= MAX_ATTEMPTS, expired)
            .values(status="failed")
        )
        oldest = (
            select(Document)
            .options(undefer(Document.content))
            .where(
                pending,
                or_(Document.claimed_at.is_(None), expired),
                Document.id.not_in(skip),
            )
            .order_by(Document.uploaded_at, Document.id)
            .limit(1)
            # Two workers at once take two different rows.
            .with_for_update(skip_locked=True)
        )
        document = session.scalars(oldest).first()
        if document is None:
            return None
        document.attempts += 1
        document.claimed_at = func.now()
        session.flush()
        session.refresh(document, ["claimed_at"])
        return Job(
            document.id,
            document.shop_id,
            document.file_name,
            document.content,
            document.attempts,
            document.claimed_at,
        )


@contextmanager
def still_ours(job: Job) -> Iterator[Document | None]:
    """Lock the row, in a transaction that ends with the block.

    Yields None if the document is deleted, or another worker has taken over. A delete
    that comes now waits for the lock, and then removes the new chunks too.
    """
    with Session(admin_engine()) as session, session.begin():
        document = session.get(Document, job.id, with_for_update=True)
        ours = document is not None and (
            document.status,
            document.attempts,
            document.claimed_at,
        ) == ("pending", job.attempts, job.claimed_at)
        yield document if ours else None


def store(job: Job, chunks: list) -> bool:
    """Replace the chunks of this upload. False if the job is no longer ours."""
    mine = MetadataFilters(
        filters=[*only(job.shop_id).filters, MetadataFilter(key="upload_id", value=str(job.id))]
    )
    with still_ours(job) as document:
        if document is None:
            return False
        vectors = admin_vector_store()
        vectors.delete_nodes(filters=mine)  # of an attempt that broke off
        vectors.add(chunks)
        document.status = "ready"
    return True


def fail(job: Job) -> None:
    with still_ours(job) as document:
        if document is not None:
            document.status = "failed"


def release(job: Job) -> None:
    """Take the claim back. A service that is down must not use up the attempts."""
    with still_ours(job) as document:
        if document is not None:
            document.attempts -= 1
            document.claimed_at = None


# Parsing


def limit_memory(size: int = MEMORY_LIMIT) -> None:
    resource.setrlimit(resource.RLIMIT_DATA, (size, size))


def parse_in_child(source: Path, target: Path, file_name: str) -> int:
    """Runs in the parser's process: file to chunks, written as JSON.

    Its output is thrown away: it may quote the file.
    """
    limit_memory()
    try:
        split("a.md", "a")  # loads the tokenizer
        if source.suffix != ".md":
            from docling.datamodel.base_models import InputFormat

            converter = docling_converter()
            formats = {".pdf": InputFormat.PDF, ".docx": InputFormat.DOCX}
            converter.initialize_pipeline(formats[source.suffix])  # loads the models
    except Exception:
        return NOT_READY
    try:
        if source.suffix == ".md":
            markdown = source.read_text(encoding="utf-8-sig")
        else:
            markdown = to_markdown(converter, source)
        # The name only matters for text without a heading. Postgres cannot store NUL.
        chunks = split(file_name, markdown.replace("\0", ""))
        # None at all, for example, in a scan: there is no OCR.
        if not 0 < len(chunks) <= MAX_CHUNKS:
            return UNREADABLE
        output = json.dumps([{"text": c.text, "metadata": c.metadata} for c in chunks])
        if len(output) > MAX_OUTPUT:  # ASCII, so characters are bytes
            return UNREADABLE
        target.write_text(output)
    except Exception:  # including MemoryError
        return UNREADABLE
    return 0


def parse(file_name: str, content: bytes) -> list[TextNode]:
    """The chunks of a file."""
    suffix = "." + file_name.rsplit(".", 1)[1].lower()
    environment = {name: os.environ[name] for name in PARSER_ENVIRONMENT if name in os.environ}
    with TemporaryDirectory(prefix="signoff-parse-") as folder:
        # Our own name, so no path ever comes from the name of the upload.
        source = Path(folder, "upload" + suffix)
        target = Path(folder, "chunks.json")
        source.write_bytes(content)
        try:
            code = subprocess.run(
                [*PARSER, str(source), str(target), file_name],
                cwd=Path(__file__).parent.parent,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=PARSE_SECONDS,
            ).returncode
        except subprocess.TimeoutExpired:
            raise Unreadable from None
        # A negative code is a signal: the file crashed the parser.
        if code == UNREADABLE or code < 0:
            raise Unreadable
        if code != 0:
            raise ParserNotReady
        if target.stat().st_size > MAX_OUTPUT:
            raise Unreadable
        return [TextNode(**chunk) for chunk in json.loads(target.read_text())]


def chunks_of(job: Job) -> list[TextNode]:
    chunks = parse(job.file_name, job.content)
    add_vectors(chunks, job.shop_id, upload_id=str(job.id))
    return chunks


def run() -> int:
    """Empty the queue. Returns how many documents have to wait for another run.

    Logs only ids and types of errors: a message can quote the file or its name.
    """
    waiting: set[UUID] = set()
    while job := claim(waiting):
        try:
            if store(job, chunks_of(job)):
                logger.info("Document %s is ready", job.id)
            else:
                logger.info("Document %s was deleted or taken over", job.id)
        except Unreadable:
            fail(job)
            logger.warning("Document %s cannot be read, so it has failed", job.id)
        except OUTAGES as error:
            release(job)
            waiting.add(job.id)
            logger.error("Document %s stays pending: %s", job.id, type(error).__name__)
        except Exception as error:
            # Keep the claim: after 15 minutes it is tried again, and after 3 attempts
            # it has failed.
            waiting.add(job.id)
            logger.error("Document %s hit an error: %s", job.id, type(error).__name__)
    return len(waiting)


def main() -> int:
    logging.basicConfig(format="%(message)s")
    logger.setLevel(logging.INFO)
    # Without these, every upload would fail. So check before claiming one.
    if find_spec("docling") is None:
        logger.error("Docling is missing. Run with: uv run --group ingest")
        return 1
    try:
        cloudflare_setting("CLOUDFLARE_ACCOUNT_ID")
        cloudflare_setting("CLOUDFLARE_API_TOKEN")
        waiting = run()
    except Exception as error:
        logger.error("The worker stopped: %s", type(error).__name__)
        return 1
    logger.info("The queue is done")
    return 1 if waiting else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["parse"]:
        sys.exit(parse_in_child(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]))
    sys.exit(main())
