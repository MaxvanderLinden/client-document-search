"""Deterministic fakes for the app's external dependencies."""

import hashlib
import math
import re
from collections.abc import Sequence

from client_document_search.embeddings import EMBEDDING_DIMENSIONS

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
