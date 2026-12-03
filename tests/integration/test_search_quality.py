"""Search quality on the labelled set in evaluation/, with the real embedding model.

Slow: loads the model. `uv run pytest -m slow`. The floors are the shipped search's
scores when the set was written, rounded down. They catch a change that makes search
worse; raise them when a change makes it better. `uv run python -m evaluation` prints
the full comparison.
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from client_document_search.config import Settings
from client_document_search.embeddings import Model2VecEmbedder
from evaluation.run import SHIPPED, evaluate, load_corpus

pytestmark = [pytest.mark.integration, pytest.mark.slow]

MIN_RECALL = 0.69
MIN_PRECISION = 0.64
MIN_MRR = 0.80


@pytest.fixture(scope="module")
def embedder() -> Model2VecEmbedder:
    return Model2VecEmbedder(Settings().embedding_model)


async def test_shipped_search_keeps_its_measured_quality(
    db_session: AsyncSession, embedder: Model2VecEmbedder, settings: Settings
) -> None:
    keys = await load_corpus(db_session, embedder)

    score = await evaluate(
        db_session, embedder, keys, SHIPPED, settings.document_similarity_threshold
    )

    assert round(score.recall(), 2) >= MIN_RECALL
    assert round(score.precision(), 2) >= MIN_PRECISION
    assert round(score.mrr(), 2) >= MIN_MRR
    unrelated_empty, unrelated = score.unrelated_empty()
    assert unrelated_empty == unrelated
