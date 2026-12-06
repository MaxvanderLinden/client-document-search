"""Deterministic fakes for the app's external dependencies."""

import hashlib
import math
import re
from collections.abc import Sequence

from client_document_search import schemas
from client_document_search.embeddings import EMBEDDING_DIMENSIONS
from client_document_search.errors import SummaryGenerationError
from client_document_search.services.query_expansion import Concept

# Words the fake treats as one meaning, to stand in for what a real model learns.
# Chosen so they share no word stem, so only the embedding can link them.
SYNONYMS = {
    "home": "dwelling",
    "house": "dwelling",
    "residence": "dwelling",
    "property": "dwelling",
    "heir": "inherit",
    "bequest": "inherit",
}
STOPWORDS = frozenset({"a", "an", "and", "for", "in", "of", "on", "the", "to"})


class FakeEmbedder:
    """Bag of words hashed into a vector: texts sharing words (or synonyms) are close.

    Texts with no words in common have similarity 0, so they never pass the
    threshold, unlike a real model's background similarity.
    """

    model_name = "fake-bag-of-words"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        words: list[str] = re.findall(r"[a-z]+", text.lower())
        for word in words:
            if word not in STOPWORDS:
                vector[self._bucket(SYNONYMS.get(word, word))] += 1.0
        norm = math.sqrt(sum(x * x for x in vector))
        # Dimension 0 is kept free of words, so a text without any is not all zeros.
        return [x / norm for x in vector] if norm else [1.0, *vector[1:]]

    @staticmethod
    def _bucket(word: str) -> int:
        # md5, not hash(): str hashes change between Python processes.
        digest = hashlib.md5(word.encode(), usedforsecurity=False).digest()
        return 1 + int.from_bytes(digest[:4]) % (EMBEDDING_DIMENSIONS - 1)


class FakeSummariser:
    """Facts read off the title and content, and a count of calls.

    The count tells a stored summary (no call) from a new one. With `fail`, every
    call fails the way the real one does when the model is down.
    """

    model_name = "fake-summariser"

    def __init__(self, *, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    async def summarise(self, title: str, content: str) -> schemas.DocumentFacts:
        self.calls += 1
        if self.fail:
            raise SummaryGenerationError("fake failure")
        return schemas.DocumentFacts(
            document_type=title.lower(),
            issuer=None,
            dates=[],
            person=None,
            address=None,
            amounts=[],
            description=content.split(". ")[0],
        )


class FakeQueryExpander:
    """Expands only the queries in `phrases`, and records every query it is asked.

    The record tells a model call from none: listed concepts must never reach it.
    """

    model_name = "fake-expander"

    def __init__(self, phrases: dict[str, tuple[str, ...]] | None = None) -> None:
        self.phrases = phrases if phrases is not None else {"inheritance": ("grant of probate",)}
        self.queries: list[str] = []

    async def expand(self, query: str) -> Concept | None:
        self.queries.append(query)
        phrases = self.phrases.get(query.lower())
        if not phrases:
            return None
        return Concept(
            name=f"{query} documents", triggers=(), expansions=phrases, source=self.model_name
        )
