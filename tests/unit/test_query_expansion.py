import pytest

from client_document_search.services.query_expansion import concepts_for


def names(query: str) -> list[str]:
    return [concept.name for concept in concepts_for(query)]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("address proof", ["proof of address"]),
        ("Proof of Address", ["proof of address"]),
        ("proofs of residence", ["proof of address"]),
        ("POA", ["proof of address"]),
        ("proof of identity", ["proof of identity"]),
        ("source of funds", ["source of wealth"]),
        ("address proof and ID proof", ["proof of address", "proof of identity"]),
        ("address proof Москва", ["proof of address"]),
    ],
)
def test_concepts_for_query_naming_a_concept(query: str, expected: list[str]) -> None:
    assert names(query) == expected


@pytest.mark.parametrize("query", ["address", "proof", "passport", "utility bill", ""])
def test_concepts_for_query_without_every_trigger_word_is_empty(query: str) -> None:
    assert names(query) == []
