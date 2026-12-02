"""The real embedding model against the similarity threshold in Settings.

Slow: loads the model (and downloads it on first run). `uv run pytest -m slow`.
"""

import math

import pytest

from client_document_search.config import Settings
from client_document_search.embeddings import Model2VecEmbedder

pytestmark = pytest.mark.slow

UTILITY_BILL = "EWZ invoice. Utility bill for electricity at Seestrasse 1, Zurich."


@pytest.fixture(scope="module")
def embedder() -> Model2VecEmbedder:
    return Model2VecEmbedder(Settings().embedding_model)


def similarity(embedder: Model2VecEmbedder, a: str, b: str) -> float:
    x, y = embedder.embed([a, b])
    return sum(p * q for p, q in zip(x, y, strict=True)) / (math.hypot(*x) * math.hypot(*y))


@pytest.mark.parametrize("query", ["electricity invoice", "utility bill"])
def test_related_query_passes_the_threshold(embedder: Model2VecEmbedder, query: str) -> None:
    assert similarity(embedder, query, UTILITY_BILL) >= Settings().document_similarity_threshold


@pytest.mark.parametrize("query", ["pizza", "John Doe", "neviswealth"])
def test_unrelated_query_stays_below_the_threshold(embedder: Model2VecEmbedder, query: str) -> None:
    assert similarity(embedder, query, UTILITY_BILL) < Settings().document_similarity_threshold


def test_long_document_is_not_truncated(embedder: Model2VecEmbedder) -> None:
    filler = "The portfolio was rebalanced after the quarterly review. " * 200
    short, long = embedder.embed([filler, f"{filler} Passport attached."])

    assert short != long


def test_proof_of_address_query_does_not_match_an_identity_card(
    embedder: Model2VecEmbedder,
) -> None:
    # The closest wrong match measured (0.21); it set the threshold above 0.2.
    identity_card = "Identity card\n\nCopy of the French national identity card, valid until 2033."

    assert similarity(embedder, "address proof", identity_card) < (
        Settings().document_similarity_threshold
    )
