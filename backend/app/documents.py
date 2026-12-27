"""The documents a shop uploads (docs/v2/api.md). Importing this file in app/main.py
registers the endpoints on shop_router.

An upload is only stored here. app/worker.py reads it later, on the laptop.
"""

import re
import zipfile
from io import BytesIO
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from sqlalchemy import delete, insert, select
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.db import shop_session
from app.models import Document
from app.schemas import DocumentOut
from app.staff import StaffShop, shop_router

MAX_SIZE = 5 * 1024 * 1024
# The body also has the boundaries and headers of the form around the file.
MAX_BODY = MAX_SIZE + 16 * 1024
# A DOCX is a zip file, and a small zip can unpack to gigabytes.
MAX_UNZIPPED = 50 * 1024 * 1024
MAX_NAME = 255

TOO_BIG = "The file is larger than 5 MB."
WRONG_TYPE = "Upload a PDF, DOCX or MD file."
# The columns that the app may read. It may not read the content.
SHOWN = (
    Document.id,
    Document.file_name,
    Document.size_bytes,
    Document.status,
    Document.uploaded_at,
)


def invalid_body(message: str) -> RequestValidationError:
    """422 with a list as detail, like every other invalid body."""
    return RequestValidationError([{"type": "value_error", "loc": ["body"], "msg": message}])


async def read_file(request: Request) -> tuple[str, bytes]:
    """The name and content of the field "file".

    This counts the bytes while they arrive and stops at the limit. It does not trust
    Content-Length, which a caller can leave out or fake.
    """
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise invalid_body("Send the file as multipart/form-data.")

    async def limited():
        size = 0
        async for part in request.stream():
            size += len(part)
            if size > MAX_BODY:
                raise HTTPException(413, TOO_BIG)
            yield part

    try:
        form = await MultiPartParser(
            request.headers, limited(), max_files=1, max_fields=0
        ).parse()
    except MultiPartException:
        raise invalid_body("Send one file, in the field named file.") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise invalid_body("Send one file, in the field named file.")
        return file.filename or "", await file.read()
    finally:
        await form.close()


def clean_name(file_name: str) -> str:
    """Without folders or control characters, and short enough for the database."""
    name = re.split(r"[/\\]", file_name)[-1]
    name = "".join(char for char in name if char.isprintable())
    suffix = re.search(r"\.(pdf|docx|md)\Z", name, re.IGNORECASE | re.ASCII)
    if not suffix:
        raise HTTPException(415, WRONG_TYPE)
    return name[: suffix.start()][: MAX_NAME - len(suffix[0])] + suffix[0]


def check_docx(content: bytes) -> None:
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            files = archive.infolist()
    except Exception:  # zipfile raises several types for a broken file
        raise HTTPException(415, WRONG_TYPE) from None
    if not any(file.filename == "word/document.xml" for file in files):
        raise HTTPException(415, WRONG_TYPE)
    # These are the sizes the zip claims. Python never unpacks more than that.
    if sum(file.file_size for file in files) > MAX_UNZIPPED:
        raise HTTPException(413, "The file unpacks to too much data.")


def check_content(file_name: str, content: bytes) -> None:
    """The content must be what the name says."""
    kind = file_name.rsplit(".", 1)[1].lower()
    if kind == "docx":
        check_docx(content)
    elif kind == "pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(415, WRONG_TYPE)
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(415, WRONG_TYPE) from None
        # A small PDF can be valid UTF-8, and zip files have NUL bytes.
        if not text.strip() or "\0" in text or text.startswith("%PDF-"):
            raise HTTPException(415, WRONG_TYPE)


def save(shop_id: str, file_name: str, content: bytes) -> DocumentOut:
    # insert(), not the ORM: the ORM would also send columns the app may not set.
    row = {
        "shop_id": shop_id,
        "file_name": file_name,
        "size_bytes": len(content),
        "content": content,
    }
    with shop_session(shop_id) as session:
        saved = session.execute(insert(Document).values(row).returning(*SHOWN)).one()
        return DocumentOut.model_validate(saved._asdict())


@shop_router.get("/documents")
def list_documents(shop_id: StaffShop) -> list[DocumentOut]:
    newest_first = (
        select(*SHOWN)
        .where(Document.shop_id == shop_id)
        .order_by(Document.uploaded_at.desc(), Document.id)
    )
    with shop_session(shop_id) as session:
        return [DocumentOut.model_validate(row._asdict()) for row in session.execute(newest_first)]


# No body parameter on purpose: FastAPI would read the whole body before it checks the
# role. So anyone could make the server read and store gigabytes.
@shop_router.post("/documents", status_code=202)
async def upload_document(request: Request, shop_id: StaffShop) -> DocumentOut:
    file_name, content = await read_file(request)
    if len(content) > MAX_SIZE:
        raise HTTPException(413, TOO_BIG)
    file_name = clean_name(file_name)
    check_content(file_name, content)
    return await run_in_threadpool(save, shop_id, file_name, content)


@shop_router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, shop_id: StaffShop) -> None:
    """The database deletes the chunks with the row (migration 0004)."""
    statement = (
        delete(Document)
        .where(Document.id == document_id, Document.shop_id == shop_id)
        .returning(Document.id)
    )
    with shop_session(shop_id) as session:
        if session.scalar(statement) is None:
            raise HTTPException(404, "No such document.")
