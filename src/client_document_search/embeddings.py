"""Text embeddings for document search (docs/decisions.md, decision 2).

The search code only sees the `Embedder` protocol, so tests use the
deterministic fake in tests/fakes.py, and a hosted model could replace the local
one without touching it.
"""

from collections.abc import Sequence
from typing import Annotated, Protocol

from fastapi import Depends, Request
from fastapi.concurrency import run_in_threadpool

# Fixed by the `documents.embedding` column; a model with another size needs a
# migration and a re-embed of every document.
EMBEDDING_DIMENSIONS = 512


class Embedder(Protocol):
    @property
    def model_name(self) -> str:
        """Stored with each embedding, so vectors from different models are never compared."""
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector of `EMBEDDING_DIMENSIONS` floats per text. Blocking."""
        ...


class Model2VecEmbedder:
    """A static embedding model running in-process on the CPU.

    No GPU, no network after the first download, and about 1 ms per query, so
    documents are embedded inside the request that stores them.
    """

    def __init__(self, model_name: str) -> None:
        # Imported here so importing the app doesn't load numpy and tokenizers.
        from model2vec import StaticModel

        self._model = StaticModel.from_pretrained(model_name)
        self._model_name = model_name
        dimensions = self._model.dim
        if dimensions != EMBEDDING_DIMENSIONS:
            msg = f"{model_name} has {dimensions} dimensions, the database {EMBEDDING_DIMENSIONS}"
            raise ValueError(msg)
        # The first encode sets up the tokenizer: about 400 ms, measured, against
        # 0.3 ms after. Paid here at startup, not by the first search.
        self._model.encode(["warm-up"])

    @property
    def model_name(self) -> str:
        return self._model_name

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        # No truncation: a static model averages token vectors, so the whole of a
        # long document costs milliseconds (see decision 4).
        vectors: list[list[float]] = self._model.encode(list(texts), max_length=None).tolist()
        return vectors


async def embed_one(embedder: Embedder, text: str) -> list[float]:
    """Embed off the event loop: the model is CPU-bound."""
    [vector] = await run_in_threadpool(embedder.embed, [text])
    return vector


def get_embedder(request: Request) -> Embedder:
    embedder: Embedder = request.app.state.embedder
    return embedder


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
