import pytest

from client_document_search.services.client_search import like_pattern


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("neviswealth", "%neviswealth%"),
        ("%", r"%\%%"),
        ("_", r"%\_%"),
        ("100%_sure", r"%100\%\_sure%"),
        ("back\\slash", r"%back\\slash%"),
    ],
    ids=["plain", "percent", "underscore", "mixed", "backslash"],
)
def test_like_pattern_escapes_wildcards(word: str, expected: str) -> None:
    assert like_pattern(word) == expected
