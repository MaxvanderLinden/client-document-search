"""The evaluation's metrics, and the consistency of its labelled data."""

import pytest

from evaluation import metrics
from evaluation.corpus import CORPUS
from evaluation.queries import KINDS, QUERIES

CORPUS_KEYS = [document.key for client in CORPUS for document in client.documents]


def test_recall_is_the_share_of_relevant_documents_returned() -> None:
    assert metrics.recall(["a", "x", "b"], {"a", "b", "c", "d"}) == 0.5


def test_reciprocal_rank_uses_the_first_relevant_result() -> None:
    assert metrics.reciprocal_rank(["x", "y", "a", "b"], {"a", "b"}) == pytest.approx(1 / 3)


def test_reciprocal_rank_without_a_relevant_result_is_zero() -> None:
    assert metrics.reciprocal_rank(["x"], {"a"}) == 0.0


def test_mean_of_nothing_is_zero() -> None:
    assert metrics.mean([]) == 0.0


def test_corpus_keys_are_unique() -> None:
    assert len(CORPUS_KEYS) == len(set(CORPUS_KEYS))


def test_every_label_names_a_corpus_document() -> None:
    labelled = {key for query in QUERIES for key in query.relevant}

    assert labelled <= set(CORPUS_KEYS)


def test_only_unrelated_queries_have_no_relevant_documents() -> None:
    for query in QUERIES:
        assert (query.kind == "unrelated") == (not query.relevant), query.text


def test_every_kind_of_query_is_covered() -> None:
    assert {query.kind for query in QUERIES} == set(KINDS)
