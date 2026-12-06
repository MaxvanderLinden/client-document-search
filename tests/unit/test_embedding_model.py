"""The real embedding model against the similarity threshold in Settings.

Slow: loads the model (and downloads it on first run). `uv run pytest -m slow`.
"""

import math

import pytest

from client_document_search.config import Settings
from client_document_search.embeddings import Model2VecEmbedder

pytestmark = pytest.mark.slow

UTILITY_BILL = "EWZ invoice. Utility bill for electricity at Seestrasse 1, Zurich."


def similarity(embedder: Model2VecEmbedder, a: str, b: str) -> float:
    x, y = embedder.embed([a, b])
    return sum(p * q for p, q in zip(x, y, strict=True)) / (math.hypot(*x) * math.hypot(*y))


@pytest.mark.parametrize("query", ["electricity invoice", "utility bill"])
def test_related_query_passes_the_threshold(real_embedder: Model2VecEmbedder, query: str) -> None:
    assert (
        similarity(real_embedder, query, UTILITY_BILL) >= Settings().document_similarity_threshold
    )


@pytest.mark.parametrize("query", ["pizza", "John Doe", "neviswealth"])
def test_unrelated_query_stays_below_the_threshold(
    real_embedder: Model2VecEmbedder, query: str
) -> None:
    assert similarity(real_embedder, query, UTILITY_BILL) < Settings().document_similarity_threshold


def test_long_document_is_not_truncated(real_embedder: Model2VecEmbedder) -> None:
    filler = "The portfolio was rebalanced after the quarterly review. " * 200
    short, long = real_embedder.embed([filler, f"{filler} Passport attached."])

    assert short != long


def test_proof_of_address_query_does_not_match_an_identity_card(
    real_embedder: Model2VecEmbedder,
) -> None:
    # The closest wrong match measured (0.21); it set the threshold above 0.2.
    identity_card = "Identity card\n\nCopy of the French national identity card, valid until 2033."

    assert similarity(real_embedder, "address proof", identity_card) < (
        Settings().document_similarity_threshold
    )


# The two cases below are why search keeps a full-text ranking beside the meaning one
# (README, "Search quality"): words find both.


@pytest.mark.parametrize("phrase", ["power of attorney", "trust deed", "POL-4471920"])
def test_phrase_buried_in_a_long_document_falls_below_the_threshold(
    real_embedder: Model2VecEmbedder, phrase: str
) -> None:
    # A static model averages every token, so one sentence in about 1,000 characters
    # is lost among the rest.
    filler = "The portfolio was rebalanced after the quarterly review. " * 9
    sentence = f"Note on file: {phrase}."
    threshold = Settings().document_similarity_threshold

    assert similarity(real_embedder, phrase, sentence) >= threshold
    assert similarity(real_embedder, phrase, f"{filler}{sentence} {filler}") < threshold


@pytest.mark.parametrize(
    ("amount", "document"),
    [
        (
            "486.10",
            "SP Group statement February 2026\n\nMonthly electricity and water charges for "
            "8 Nassim Road, Singapore 258372. Customer: Tan Mei Lin. Total payable: SGD 486.10.",
        ),
        (
            "14.5 million",
            "Sale of villa, Dubai Hills\n\nTitle transfer confirming the sale of a villa in "
            "Dubai Hills Estate by Fatima Al-Sayed for AED 14.5 million on 12 March 2026.",
        ),
    ],
    ids=["amount-due", "sale-price"],
)
def test_exact_amount_in_a_short_document_stays_below_the_threshold(
    real_embedder: Model2VecEmbedder, amount: str, document: str
) -> None:
    assert similarity(real_embedder, amount, document) < Settings().document_similarity_threshold
