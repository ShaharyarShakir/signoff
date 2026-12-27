import json
import os

import httpx2
import pytest

from app import retrieval
from app.retrieval import embed, fuse, search
from app.shops import KETTLE


def test_fuse_prefers_ids_found_by_both_searches():
    assert fuse([["a", "b"], ["b", "c"]])[0] == "b"


def test_fuse_with_one_empty_search_keeps_the_order():
    assert fuse([["a", "b"], []]) == ["a", "b"]


@pytest.fixture
def cloudflare(monkeypatch):
    """Answer the embedding requests here. Returns a function to set the reply."""
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "account-123")

    def reply_with(handler):
        client = httpx2.Client(transport=httpx2.MockTransport(handler))
        monkeypatch.setattr(retrieval, "embedding_client", lambda: client)

    return reply_with


def test_embed_asks_for_cls_pooling_and_keeps_the_order(cloudflare):
    def handler(request):
        body = json.loads(request.content)
        assert body == {"text": ["a", "b"], "pooling": "cls"}
        return httpx2.Response(200, json={"result": {"data": [[1.0], [2.0]]}})

    cloudflare(handler)
    assert embed(["a", "b"]) == [[1.0], [2.0]]


def test_embed_error_has_the_status_but_not_the_account_id(cloudflare):
    cloudflare(lambda request: httpx2.Response(429))
    with pytest.raises(RuntimeError, match="429") as error:
        embed(["a"])
    assert "account-123" not in str(error.value)


@pytest.mark.parametrize(
    ("status", "outage"),
    [(400, False), (413, False), (401, True), (403, True), (408, True), (429, True), (500, True), (503, True)],
)
def test_embed_tells_an_outage_from_a_bad_request(cloudflare, status, outage):
    cloudflare(lambda request: httpx2.Response(status))
    with pytest.raises(RuntimeError) as error:
        embed(["a"])
    assert isinstance(error.value, retrieval.EmbeddingsUnavailable) is outage


def test_embed_sends_many_texts_in_batches(cloudflare):
    sizes = []

    def handler(request):
        texts = json.loads(request.content)["text"]
        sizes.append(len(texts))
        return httpx2.Response(200, json={"result": {"data": [[float(t)] for t in texts]}})

    cloudflare(handler)
    texts = [str(i) for i in range(120)]
    assert embed(texts) == [[float(i)] for i in range(120)]
    assert sizes == [50, 50, 20]


@pytest.mark.skipif(
    not all(
        os.environ.get(name)
        for name in ("DATABASE_URL", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
    ),
    reason="needs an ingested database and Cloudflare",
)
@pytest.mark.parametrize(
    ("question", "file_name", "fact"),
    [
        ("How long do I have to return something?", "returns-and-refunds.docx", "30 days"),
        ("Can I send back a sale item?", "returns-and-refunds.docx", "cannot be returned"),
        ("When will I get my money back?", "returns-and-refunds.docx", "5 to 7 business days"),
        ("How will I get my money back?", "returns-and-refunds.docx", "original payment method"),
        ("What does express shipping cost?", "shipping.pdf", "$15"),
        ("When is shipping free?", "shipping.pdf", "$50"),
        ("Is my toaster under warranty?", "warranty.docx", "1 year"),
        ("Does a pan have a warranty?", "warranty.docx", "no warranty"),
        ("My kettle arrived broken, how soon must I tell you?", "damaged-items.docx", "7 days"),
    ],
)
def test_search_finds_the_right_chunk(question, file_name, fact):
    assert any(c.file_name == file_name and fact in c.text for c in search(KETTLE, question))
