"""Hybrid search over the shop documents.

Try it: uv run python -m app.retrieval "How long do refunds take?"
It searches the documents of the first demo shop.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache

import httpx2
from llama_index.core.vector_stores.types import (
    MetadataFilter,
    MetadataFilters,
    VectorStoreQuery,
    VectorStoreQueryMode,
)
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import cloudflare_setting
from app.db import admin_engine, shop_engine
from app.shops import KETTLE

logger = logging.getLogger(__name__)

EMBED_MODEL = "@cf/baai/bge-small-en-v1.5"
EMBED_DIM = 384
EMBED_BATCH = 50  # Cloudflare takes up to 100 texts in one request
EMBED_URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/run/{}"


class EmbeddingsUnavailable(RuntimeError):
    """Cloudflare cannot answer right now, or refuses our account. The text is fine."""


@lru_cache
def embedding_client() -> httpx2.Client:
    """Shared, so searches close together reuse one connection."""
    token = cloudflare_setting("CLOUDFLARE_API_TOKEN")
    return httpx2.Client(headers={"Authorization": f"Bearer {token}"}, timeout=10)


def embed(texts: list[str]) -> list[list[float]]:
    """Turn each text into a vector, with Cloudflare Workers AI."""
    vectors = []
    for start in range(0, len(texts), EMBED_BATCH):
        vectors += _embed_batch(texts[start : start + EMBED_BATCH])
    return vectors


def _embed_batch(texts: list[str]) -> list[list[float]]:
    response = embedding_client().post(
        EMBED_URL.format(cloudflare_setting("CLOUDFLARE_ACCOUNT_ID"), EMBED_MODEL),
        # "cls" is how this model was trained. Cloudflare's default is "mean", and
        # the two do not mix: documents and questions must use the same one.
        json={"text": texts, "pooling": "cls"},
    )
    if not response.is_success:
        # Not raise_for_status(): its message has the URL, which holds the account
        # id, and LangGraph saves the message in the database.
        message = f"Cloudflare embeddings failed with status {response.status_code}"
        logger.error(message)
        status = response.status_code
        # Any other status, such as 400, is about what we sent.
        if status in (401, 403, 408, 429) or status >= 500:
            raise EmbeddingsUnavailable(message)
        raise RuntimeError(message)
    return response.json()["result"]["data"]


@dataclass
class Chunk:
    text: str
    file_name: str
    heading: str


def _store(engine: Engine, create_table: bool) -> PGVectorStore:
    return PGVectorStore(
        engine=engine,
        # LlamaIndex wants both. We never use this one, so it never connects.
        async_engine=create_async_engine(engine.url.set(drivername="postgresql+asyncpg")),
        table_name="chunks",  # LlamaIndex adds a prefix: "data_chunks"
        embed_dim=EMBED_DIM,
        hybrid_search=True,  # adds the full-text column
        perform_setup=create_table,
    )


@lru_cache
def vector_store(shop_id: str) -> PGVectorStore:
    """For the app: reads the chunks of one shop."""
    return _store(shop_engine(shop_id), create_table=False)


def admin_vector_store() -> PGVectorStore:
    """For ingestion: reads and writes the chunks of every shop."""
    return _store(admin_engine(), create_table=True)


def only(shop_id: str) -> MetadataFilters:
    return MetadataFilters(filters=[MetadataFilter(key="shop_id", value=shop_id)])


def fuse(rankings: list[list[str]]) -> list[str]:
    """Merge ranked id lists with reciprocal rank fusion.

    Vector and full-text scores are on different scales, so only the rank
    counts: each list gives an id 1 / (60 + rank) points. 60 is the usual
    constant. It stops one first place from outweighing everything else.
    """
    points: dict[str, float] = {}
    for ranking in rankings:
        for rank, node_id in enumerate(ranking, start=1):
            points[node_id] = points.get(node_id, 0) + 1 / (60 + rank)
    return sorted(points, key=points.__getitem__, reverse=True)


def search(shop_id: str, question: str, limit: int = 4) -> list[Chunk]:
    candidates = 10
    by_meaning = vector_store(shop_id).query(
        VectorStoreQuery(
            query_embedding=embed([question])[0],
            similarity_top_k=candidates,
            filters=only(shop_id),
        )
    )
    by_words = vector_store(shop_id).query(
        VectorStoreQuery(
            query_str=question,
            sparse_top_k=candidates,
            similarity_top_k=candidates,
            mode=VectorStoreQueryMode.TEXT_SEARCH,
            filters=only(shop_id),
        )
    )
    nodes = {node.node_id: node for node in [*by_meaning.nodes, *by_words.nodes]}
    ranked = fuse([by_meaning.ids, by_words.ids])
    return [
        Chunk(
            text=nodes[node_id].text,
            file_name=nodes[node_id].metadata["file_name"],
            heading=nodes[node_id].metadata["heading"],
        )
        for node_id in ranked[:limit]
    ]


if __name__ == "__main__":
    import resource
    import sys

    for chunk in search(KETTLE, " ".join(sys.argv[1:])):
        print(f"--- {chunk.file_name} > {chunk.heading}\n{chunk.text}\n")
    # Linux reports the peak in KiB.
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"Peak memory: {peak:.0f} MB")
