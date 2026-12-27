"""Splitting Markdown into chunks, and loading docs_seed/."""

from llama_index.core.schema import TextNode
from llama_index.core.utils import get_tokenizer
from sqlalchemy import text

from app import ingest, library_tables, retrieval
from app.db import admin_engine
from app.shops import FERN, KETTLE


def headings_and_texts(markdown: str) -> list[tuple[str, str]]:
    return [(c.metadata["heading"], c.text) for c in ingest.split("a.md", markdown)]


def test_one_chunk_per_heading_with_text():
    assert headings_and_texts("# Shop\n## Prices\nFive.\n## Empty\n## Days\nNine.") == [
        ("Prices", "## Prices\nFive."),
        ("Days", "## Days\nNine."),
    ]


def test_text_without_a_heading_gets_the_file_name():
    assert headings_and_texts("Only one line.") == [("a.md", "Only one line.")]
    assert headings_and_texts("First line.\nSecond.\n# H\nBody.") == [
        ("a.md", "First line.\nSecond."),
        ("H", "# H\nBody."),
    ]


def test_a_very_long_heading_is_text():
    [chunk] = ingest.split("a.md", "# " + "long " * 60)
    assert chunk.metadata["heading"] == "a.md"
    assert "long long" in chunk.text


def test_a_long_section_is_cut_into_small_chunks_without_loss():
    words = [f"w{i}" for i in range(2000)]
    chunks = ingest.split("a.md", "# Long\n" + " ".join(words))
    assert len(chunks) > 5
    tokens = get_tokenizer()
    assert all(len(tokens(c.text)) <= ingest.CHUNK_TOKENS for c in chunks)
    assert {c.metadata["heading"] for c in chunks} == {"Long"}
    assert set(words) <= {word for c in chunks for word in c.text.split()}
    assert len({c.node_id for c in chunks}) == len(chunks)


def test_text_without_spaces_is_cut_too():
    chunks = ingest.split("a.md", "x" * 20000)
    assert len(chunks) > 1
    assert all(len(get_tokenizer()(c.text)) <= ingest.CHUNK_TOKENS for c in chunks)


def test_loading_the_seed_documents_keeps_the_uploads(database, monkeypatch):
    library_tables.set_up()

    def chunk(words: str, shop: str, **more: str) -> TextNode:
        metadata = {"shop_id": shop, **more}
        return TextNode(text=words, metadata=metadata, embedding=[1.0] * retrieval.EMBED_DIM)

    store = retrieval.admin_vector_store()
    with admin_engine().begin() as connection:
        connection.execute(text("DELETE FROM data_chunks"))
    store.add(
        [
            chunk("old seed", KETTLE),
            chunk("uploaded", KETTLE, upload_id="0b6f4c1e-0000-4000-8000-000000000000"),
            chunk("other shop", FERN),
        ]
    )
    monkeypatch.setattr(ingest, "docling_converter", lambda: None)
    monkeypatch.setattr(ingest, "to_markdown", lambda converter, path: f"# A\n{path.name}")
    monkeypatch.setattr(ingest, "embed", lambda texts: [[1.0] * retrieval.EMBED_DIM for _ in texts])
    assert ingest.ingest(KETTLE) == 4
    with admin_engine().connect() as connection:
        left = set(connection.scalars(text("SELECT text FROM data_chunks")))
    assert {"uploaded", "other shop"} <= left
    assert "old seed" not in left and len(left) == 6
