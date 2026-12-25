"""Hybrid search over the shop documents.

Try it: uv run python -m app.retrieval "How long do refunds take?"
"""

from dataclasses import dataclass
from functools import lru_cache

from fastembed import TextEmbedding
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.bridge.pydantic import PrivateAttr
from llama_index.core.vector_stores.types import VectorStoreQuery, VectorStoreQueryMode
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import URL, make_url

from app.config import database_url

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384


class FastEmbedEmbedding(BaseEmbedding):
    """Lets LlamaIndex use fastembed.

    LlamaIndex's own adapter package does not support Python 3.13 or later.
    """

    _model: TextEmbedding = PrivateAttr()

    def __init__(self) -> None:
        super().__init__(model_name=EMBED_MODEL)
        self._model = TextEmbedding(EMBED_MODEL)

    def _get_query_embedding(self, query: str) -> list[float]:
        return next(iter(self._model.query_embed(query))).tolist()

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._get_query_embedding(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return next(iter(self._model.embed(text))).tolist()


@dataclass
class Chunk:
    text: str
    file_name: str
    heading: str


@lru_cache
def embedding_model() -> FastEmbedEmbedding:
    return FastEmbedEmbedding()


def _render(url: URL) -> str:
    # str(url) hides the password as "***", so ask for it in full.
    return url.render_as_string(hide_password=False)


@lru_cache
def vector_store() -> PGVectorStore:
    url = make_url(database_url())
    return PGVectorStore.from_params(
        connection_string=_render(url.set(drivername="postgresql+psycopg2")),
        async_connection_string=_render(url.set(drivername="postgresql+asyncpg")),
        table_name="chunks",  # LlamaIndex adds a prefix: "data_chunks"
        embed_dim=EMBED_DIM,
        hybrid_search=True,  # adds the full-text column
        # Neon closes idle connections, so test each one before using it.
        create_engine_kwargs={"pool_pre_ping": True},
    )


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


def search(question: str, limit: int = 3) -> list[Chunk]:
    candidates = 10
    by_meaning = vector_store().query(
        VectorStoreQuery(
            query_embedding=embedding_model().get_query_embedding(question),
            similarity_top_k=candidates,
        )
    )
    by_words = vector_store().query(
        VectorStoreQuery(
            query_str=question,
            sparse_top_k=candidates,
            similarity_top_k=candidates,
            mode=VectorStoreQueryMode.TEXT_SEARCH,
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

    for chunk in search(" ".join(sys.argv[1:])):
        print(f"--- {chunk.file_name} > {chunk.heading}\n{chunk.text}\n")
    # Linux reports the peak in KiB.
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"Peak memory: {peak:.0f} MB")
