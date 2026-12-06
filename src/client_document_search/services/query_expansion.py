"""KYC concept expansion for document search (docs/decisions.md, decision 2).

Advisors search by what a document proves ("address proof"), while documents name
what they are ("utility bill"). That link is domain knowledge, not word similarity:
on the sample data, each model2vec model compared ranks the utility bill 5th to
7th of 10 for "address proof". So a query that names a known concept is widened
with the document types that satisfy it.

The list is short and reviewed on purpose: every entry is a claim about KYC
practice, and a wrong one adds noise to every matching search.
"""

import re
import unicodedata
from dataclasses import dataclass

# `Concept.source` for the concepts on the list below.
CONCEPT_LIST = "concept list"


@dataclass(frozen=True)
class Concept:
    name: str
    # The concept applies when every word of any one trigger appears in the query.
    triggers: tuple[frozenset[str], ...]
    # Phrases that a document satisfying the concept typically contains.
    expansions: tuple[str, ...]
    # Where it came from: this list, or the model that suggested it (query_expander.py).
    source: str = CONCEPT_LIST


def _triggers(*phrases: str) -> tuple[frozenset[str], ...]:
    return tuple(frozenset(_stem(word) for word in phrase.split()) for phrase in phrases)


def _stem(word: str) -> str:
    # Enough to treat "proofs" like "proof"; applied to triggers and queries alike.
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


CONCEPTS = (
    Concept(
        name="proof of address",
        triggers=_triggers("address proof", "proof residence", "address verification", "poa"),
        expansions=(
            "utility bill",
            "electricity bill",
            "gas bill",
            "water bill",
            "council tax",
            "bank statement",
            "tenancy agreement",
        ),
    ),
    Concept(
        name="proof of identity",
        triggers=_triggers("identity proof", "id proof", "identity verification", "id document"),
        expansions=(
            "passport",
            "identity card",
            "national id",
            "driving licence",
            "driver license",
        ),
    ),
    Concept(
        name="source of wealth",
        triggers=_triggers("source wealth", "source funds", "sow", "sof"),
        expansions=(
            "sale of business",
            "inheritance",
            "dividend",
            "salary",
            "employment income",
            "property sale",
        ),
    ),
)


def query_words(query: str) -> frozenset[str]:
    """Case-folded words with accents removed and a trailing plural `s` dropped.

    Words are runs of letters or digits in any script: the triggers are English, but
    the model's cache is keyed on these too, and `паспорт` must not key like `遺言`.
    """
    decomposed = unicodedata.normalize("NFKD", query.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return frozenset(_stem(word) for word in re.findall(r"[^\W_]+", plain))


def concepts_for(query: str) -> list[Concept]:
    """Concepts whose trigger words all appear in the query, in `CONCEPTS` order."""
    words = query_words(query)
    return [c for c in CONCEPTS if any(trigger <= words for trigger in c.triggers)]
