import os

import pytest

from app.retrieval import fuse, search


def test_fuse_prefers_ids_found_by_both_searches():
    assert fuse([["a", "b"], ["b", "c"]])[0] == "b"


def test_fuse_with_one_empty_search_keeps_the_order():
    assert fuse([["a", "b"], []]) == ["a", "b"]


@pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="needs an ingested database"
)
@pytest.mark.parametrize(
    ("question", "file_name", "fact"),
    [
        ("How long do I have to return something?", "returns-and-refunds.docx", "30 days"),
        ("Can I send back a sale item?", "returns-and-refunds.docx", "cannot be returned"),
        ("When will I get my money back?", "returns-and-refunds.docx", "5 to 7 business days"),
        ("What does express shipping cost?", "shipping.pdf", "$15"),
        ("When is shipping free?", "shipping.pdf", "$50"),
        ("Is my toaster under warranty?", "warranty.docx", "1 year"),
        ("Does a pan have a warranty?", "warranty.docx", "no warranty"),
        ("My kettle arrived broken, how soon must I tell you?", "damaged-items.docx", "7 days"),
    ],
)
def test_search_finds_the_right_chunk(question, file_name, fact):
    assert any(c.file_name == file_name and fact in c.text for c in search(question))
