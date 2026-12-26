"""Load docs_seed/ into the database, for the first demo shop. Run on the laptop,
never on Render, and after app.library_tables:

uv run --group ingest python -m app.ingest
"""

from html import unescape
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from llama_index.core.node_parser import MarkdownNodeParser
from llama_index.core.schema import BaseNode, Document, MetadataMode

from app.retrieval import admin_vector_store, embed, only
from app.shops import KETTLE

DOCS_DIR = Path(__file__).parent.parent / "docs_seed"


def to_markdown(paths: list[Path]) -> dict[str, str]:
    # Our PDFs contain real text, so OCR is not needed.
    pdf = PdfFormatOption(pipeline_options=PdfPipelineOptions(do_ocr=False))
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
        format_options={InputFormat.PDF: pdf},
    )
    return {
        # Docling writes "&" as "&amp;", which would show up in citations.
        path.name: unescape(converter.convert(path).document.export_to_markdown())
        for path in paths
    }


def split(file_name: str, markdown: str) -> list[BaseNode]:
    """Make one chunk per heading. Skip headings with no text below them."""
    document = Document(text=markdown, metadata={"file_name": file_name})
    chunks = []
    for node in MarkdownNodeParser().get_nodes_from_documents([document]):
        first_line, _, body = node.text.partition("\n")
        if body.strip():
            node.metadata["heading"] = first_line.lstrip("# ")
            chunks.append(node)
    return chunks


def ingest(shop_id: str) -> int:
    paths = sorted(p for p in DOCS_DIR.iterdir() if p.suffix in {".pdf", ".docx"})
    chunks = [
        chunk
        for file_name, markdown in to_markdown(paths).items()
        for chunk in split(file_name, markdown)
    ]
    # Embed the file name and headings too: they say what the text is about.
    texts = [chunk.get_content(MetadataMode.EMBED) for chunk in chunks]
    for chunk, vector in zip(chunks, embed(texts), strict=True):
        chunk.embedding = vector
        chunk.metadata["shop_id"] = shop_id  # after embedding: it is not content
    # Everything is ready, so replace the old chunks of this shop.
    store = admin_vector_store()
    store.delete_nodes(filters=only(shop_id))
    store.add(chunks)
    return len(chunks)


if __name__ == "__main__":
    print(f"Stored {ingest(KETTLE)} chunks")
