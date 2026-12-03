"""Retrieval metrics over one query's results: ids in ranked order, and the relevant set."""

from collections.abc import Sequence, Set


def recall(results: Sequence[str], relevant: Set[str]) -> float:
    """Share of the relevant documents that were returned at all."""
    return len(relevant & set(results)) / len(relevant)


def reciprocal_rank(results: Sequence[str], relevant: Set[str]) -> float:
    """1 / the rank of the first relevant result, or 0 if none was returned."""
    for rank, result in enumerate(results, start=1):
        if result in relevant:
            return 1 / rank
    return 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0
