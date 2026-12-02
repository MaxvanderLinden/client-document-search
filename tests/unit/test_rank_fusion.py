from client_document_search.services.document_search import reciprocal_rank_fusion


def test_rrf_item_in_both_rankings_beats_items_in_one() -> None:
    by_words = ["a", "b", "c"]
    by_meaning = ["d", "c"]

    assert reciprocal_rank_fusion([by_words, by_meaning])[0] == "c"


def test_rrf_ties_keep_the_order_first_seen() -> None:
    # "a" and "x" are both first in one ranking; the earlier ranking wins.
    assert reciprocal_rank_fusion([["a", "b"], ["x", "y"]]) == ["a", "x", "b", "y"]


def test_rrf_with_one_ranking_keeps_its_order() -> None:
    assert reciprocal_rank_fusion([["c", "a", "b"], []]) == ["c", "a", "b"]


def test_rrf_with_no_items_is_empty() -> None:
    assert reciprocal_rank_fusion([[], []]) == []
