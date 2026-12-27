"""Load docs_seed/ into the database, for the first demo shop. Run on the laptop,
never on Render, and after app.library_tables:

uv run --group ingest python -m app.ingest

app/worker.py uses the same parsing and splitting for the files that shops upload.
"""

import re
from html import unescape
from pathlib import Path

from llama_index.core.node_parser import MarkdownNodeParser, TokenTextSplitter
from llama_index.core.schema import BaseNode, Document, MetadataMode, TextNode
from llama_index.core.vector_stores.types import (
    FilterOperator,
    MetadataFilter,
    MetadataFilters,
)

from app.retrieval import admin_vector_store, embed, only
from app.shops import KETTLE

DOCS_DIR = Path(__file__).parent.parent / "docs_seed"

# The embedding model reads 512 tokens at most and ignores the rest. These are counted
# with another tokenizer, and the file name and headings come on top, so stay below.
CHUNK_TOKENS = 350
CHUNK_OVERLAP = 40
MAX_HEADING = 200  # characters


def docling_converter():
    """Imported here: only the laptop has Docling, and only this needs it."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    # Our PDFs contain real text, so OCR is not needed.
    pdf = PdfFormatOption(pipeline_options=PdfPipelineOptions(do_ocr=False))
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
        format_options={InputFormat.PDF: pdf},
    )


def to_markdown(converter, path: Path) -> str:
    """Raises if Docling cannot read all of the file."""
    result = converter.convert(path)
    if result.status != "success":  # for example, some pages failed
        raise ValueError("Only part of the file could be read")
    # Docling writes "&" as "&amp;", which would show up in citations.
    return unescape(result.document.export_to_markdown())


def split(file_name: str, markdown: str) -> list[BaseNode]:
    """Make one chunk per heading, or several for a long section.

    Skips headings with no text below them. Text without a heading gets the file name.
    """
    document = Document(text=markdown, metadata={"file_name": file_name})
    splitter = TokenTextSplitter(chunk_size=CHUNK_TOKENS, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    for node in MarkdownNodeParser().get_nodes_from_documents([document]):
        first_line, _, body = node.text.partition("\n")
        heading = ""
        # A very long "heading" is text. As a heading, it would not be embedded right.
        if re.match(r"#+\s", first_line) and len(first_line) <= MAX_HEADING:
            if not body.strip():
                continue
            heading = first_line.lstrip("# ")
        else:
            body = node.text
        node.metadata["heading"] = heading or file_name[:MAX_HEADING]
        node.metadata["header_path"] = node.metadata["header_path"][:MAX_HEADING]
        pieces = splitter.split_text(body)
        if len(pieces) == 1:
            chunks.append(node)
        else:
            chunks += [TextNode(text=piece, metadata=dict(node.metadata)) for piece in pieces]
    return chunks


def add_vectors(chunks: list[BaseNode], shop_id: str, **more: str) -> None:
    # Embed the file name and headings too: they say what the text is about.
    texts = [chunk.get_content(MetadataMode.EMBED) for chunk in chunks]
    for chunk, vector in zip(chunks, embed(texts), strict=True):
        chunk.embedding = vector
        # After embedding: these are not content.
        chunk.metadata.update(shop_id=shop_id, **more)


def seeded(shop_id: str) -> MetadataFilters:
    """The chunks of a shop that no upload made."""
    not_uploaded = MetadataFilter(key="upload_id", value=None, operator=FilterOperator.IS_EMPTY)
    return MetadataFilters(filters=[*only(shop_id).filters, not_uploaded])


def ingest(shop_id: str) -> int:
    converter = docling_converter()
    paths = sorted(p for p in DOCS_DIR.iterdir() if p.suffix in {".pdf", ".docx"})
    chunks = [
        chunk for path in paths for chunk in split(path.name, to_markdown(converter, path))
    ]
    add_vectors(chunks, shop_id)
    # Everything is ready, so replace the old chunks. Uploads stay.
    store = admin_vector_store()
    store.delete_nodes(filters=seeded(shop_id))
    store.add(chunks)
    return len(chunks)


if __name__ == "__main__":
    print(f"Stored {ingest(KETTLE)} chunks")
