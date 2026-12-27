"""The upload, list and delete endpoints, on a temporary Postgres."""

import asyncio
import logging
import zipfile
from io import BytesIO
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import documents
from app.db import admin_engine
from app.main import app
from app.models import Document
from app.shops import FERN, KETTLE
from tests.test_auth import browser, empty_limit, log_in, staff  # noqa: F401 (fixtures)

PDF = b"%PDF-1.7\nhello"


def docx(*extra: tuple[str, bytes], main: str = "word/document.xml") -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in [(main, b"<xml/>"), *extra]:
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def kettle(staff):  # noqa: F811
    return log_in("kettle@example.com")


@pytest.fixture
def fern(staff):  # noqa: F811
    return log_in("fern@example.com")


def upload(client, name: str, content: bytes):
    return client.post("/shop/documents", files={"file": (name, content)})


def stored() -> list[Document]:
    with Session(admin_engine()) as session:
        return list(session.scalars(select(Document).order_by(Document.uploaded_at)))


@pytest.mark.parametrize(
    ("name", "content"),
    [("a.pdf", PDF), ("b.DOCX", docx()), ("c.md", "\ufeff# Prices: 5 €".encode())],
)
def test_an_upload_is_stored_as_pending(kettle, name, content):
    response = upload(kettle, name, content)
    assert response.status_code == 202
    body = response.json()
    assert (body["file_name"], body["size_bytes"], body["status"]) == (name, len(content), "pending")
    assert set(body) == {"id", "file_name", "size_bytes", "status", "uploaded_at"}
    assert kettle.get("/shop/documents").json() == [body]
    [row] = stored()
    with Session(admin_engine()) as session:
        saved = session.get(Document, row.id)
        assert (saved.shop_id, saved.content, saved.attempts) == (KETTLE, content, 0)


def test_the_newest_document_is_listed_first(kettle):
    upload(kettle, "old.md", b"a")
    upload(kettle, "new.md", b"b")
    assert [d["file_name"] for d in kettle.get("/shop/documents").json()] == ["new.md", "old.md"]


def test_the_name_loses_folders_and_control_characters_and_fits(kettle):
    assert upload(kettle, "../../etc\\x/pri\u200bces.md", b"a").json()["file_name"] == "prices.md"
    long = upload(kettle, "n" * 400 + ".Md", b"a").json()["file_name"]
    assert long == "n" * 252 + ".Md"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("renamed.docx", PDF),
        ("renamed.pdf", docx()),
        ("renamed.md", PDF),  # this PDF is valid UTF-8
        ("renamed.md", docx()),
        ("binary.md", b"\xff\xfe\x00\x01"),
        ("nul.md", b"a\0b"),
        ("empty.md", b""),
        ("blank.md", b" \n"),
        ("other.docx", docx(main="xl/workbook.xml")),
        ("broken.docx", b"PK\x03\x04 not a zip"),
        ("notes.txt", b"hello"),
        ("tool.exe", PDF),
        ("a.pdf.exe", PDF),
    ],
)
def test_a_file_that_is_not_what_its_name_says_is_refused(kettle, name, content):
    response = upload(kettle, name, content)
    assert response.status_code == 415
    assert response.json() == {"detail": documents.WRONG_TYPE}
    assert stored() == []


def test_a_zip_bomb_is_refused(kettle):
    bomb = docx(("word/media/a.bin", b"\0" * (documents.MAX_UNZIPPED + 1)))
    assert len(bomb) < 100_000  # small on the wire, huge when unpacked
    assert upload(kettle, "bomb.docx", bomb).status_code == 413
    assert stored() == []


def test_the_size_limit_is_exact(kettle):
    assert upload(kettle, "a.md", b"a" * documents.MAX_SIZE).status_code == 202
    assert upload(kettle, "b.md", b"a" * (documents.MAX_SIZE + 1)).status_code == 413
    assert [d.file_name for d in stored()] == ["a.md"]


@pytest.mark.parametrize(
    "request_parts",
    [
        {"json": {"file": "a"}},
        {"content": b"x", "headers": {"Content-Type": "multipart/form-data"}},
        {"files": {"other": ("a.md", b"a")}},
        {"files": [("file", ("a.md", b"a")), ("file", ("b.md", b"b"))]},
        {"files": {"file": ("a.md", b"a")}, "data": {"shop_id": FERN}},
        # The body ends before the file does.
        {
            "content": b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.md"'
            b"\r\n\r\nhalf",
            "headers": {"Content-Type": "multipart/form-data; boundary=x"},
        },
    ],
)
def test_a_bad_form_is_refused(kettle, request_parts):
    response = kettle.post("/shop/documents", **request_parts)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert stored() == []


def send_endless_file(cookie: str | None) -> tuple[int, int]:
    """Upload a file that never ends, without Content-Length. Returns the status and
    how many bytes the server read."""
    start = (
        b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.md"\r\n\r\n'
    )
    read = 0
    status = []

    async def receive():
        nonlocal read
        chunk = start if read == 0 else b"a" * 65536
        read += len(chunk)
        assert read < 4 * documents.MAX_SIZE, "the server did not stop reading"
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message):
        if message["type"] == "http.response.start":
            status.append(message["status"])

    headers = [(b"content-type", b"multipart/form-data; boundary=x")]
    if cookie:
        headers.append((b"cookie", f"__Host-staff={cookie}".encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/shop/documents",
        "raw_path": b"/shop/documents",
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "server": ("testserver", 443),
        "client": ("127.0.0.1", 1),
    }
    asyncio.run(app(scope, receive, send))
    return status[0], read


def test_a_body_that_is_too_big_is_cut_off_while_it_arrives(kettle):
    status, read = send_endless_file(kettle.cookies["__Host-staff"])
    assert status == 413
    assert read <= documents.MAX_BODY + 65536
    assert stored() == []


@pytest.mark.parametrize(
    ("email", "status"), [(None, 401), ("platform@example.com", 403)]
)
def test_without_the_right_login_not_one_byte_is_read(staff, email, status):  # noqa: F811
    cookie = log_in(email).cookies["__Host-staff"] if email else None
    assert send_endless_file(cookie) == (status, 0)
    assert stored() == []


def test_an_upload_without_a_login_is_refused(staff):  # noqa: F811
    assert upload(browser(), "a.md", b"a").status_code == 401
    assert stored() == []


def test_another_shop_neither_sees_nor_deletes_a_document(kettle, fern):
    document = upload(kettle, "a.md", b"a").json()
    assert fern.get("/shop/documents").json() == []
    assert fern.get(f"/shop/documents?shop_id={KETTLE}").json() == []
    refused = fern.delete(f"/shop/documents/{document['id']}?shop_id={KETTLE}")
    missing = fern.delete(f"/shop/documents/{uuid4()}")
    assert refused.status_code == missing.status_code == 404
    assert refused.json() == missing.json()
    assert kettle.get("/shop/documents").json() == [document]


def test_a_deleted_document_is_gone(kettle):
    document = upload(kettle, "a.md", b"a").json()
    url = f"/shop/documents/{document['id']}"
    assert kettle.delete(url).status_code == 204
    assert stored() == []
    assert kettle.delete(url).status_code == 404


def test_logs_have_no_file_names_or_text(kettle, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    assert upload(kettle, "secretname.md", b"secretwords").status_code == 202
    assert upload(kettle, "secretname.pdf", b"secretwords").status_code == 415
    assert upload(kettle, "secretname.docx", b"secretwords").status_code == 415
    logged = caplog.text + "".join(capfd.readouterr())
    assert "secretname" not in logged and "secretwords" not in logged
    with admin_engine().connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM documents WHERE shop_id = 'fern-and-field'")) == 0
