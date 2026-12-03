"""Labelled queries over corpus.py: what an advisor types, and what they expect back.

Written before the search was run against them, from KYC practice rather than from
what the search returns. Four kinds, because each part of search is meant to serve
one of them:

- `words`: the query's words appear in the documents it should find.
- `concept`: the query names a KYC concept on the reviewed list (query_expansion.py).
- `other`: same meaning, different words, and not on the list.
- `unrelated`: nothing in the corpus is relevant; the right answer is `[]`.
"""

from dataclasses import dataclass
from typing import Literal

type Kind = Literal["words", "concept", "other", "unrelated"]
KINDS: tuple[Kind, ...] = ("words", "concept", "other", "unrelated")


@dataclass(frozen=True)
class EvalQuery:
    text: str
    kind: Kind
    relevant: frozenset[str]


def _q(text: str, kind: Kind, *relevant: str) -> EvalQuery:
    return EvalQuery(text, kind, frozenset(relevant))


PROOF_OF_ADDRESS = (
    "grant_gas_bill",
    "tan_utility",
    "larsen_bank_statement",
    "romero_lease",
    "becker_registration",
    "okafor_council_tax",
)
PROOF_OF_IDENTITY = (
    "grant_passport",
    "tan_identity_card",
    "becker_id_card",
    "dubois_driving_licence",
    "okafor_passport",
)
SOURCE_OF_WEALTH = (
    "grant_sale",
    "larsen_probate",
    "romero_payslips",
    "sato_dividends",
    "alsayed_villa_sale",
)

QUERIES = (
    _q("passport", "words", "grant_passport", "okafor_passport"),
    _q("trust deed", "words", "whitfield_trust_deed"),
    _q("council tax", "words", "okafor_council_tax"),
    _q("mortgage offer", "words", "alsayed_mortgage"),
    _q("Larsen Shipping", "words", "larsen_probate", "larsen_share_register"),
    _q("power of attorney", "words", "dubois_power_of_attorney"),
    _q("marriage certificate", "words", "dubois_marriage"),
    _q("tax residency", "words", "tan_tax_residence"),
    _q("income tax", "words", "grant_tax_return", "becker_tax_assessment"),
    # Meant as `other`, but the valuation says "holiday home" and "appraisal".
    _q("home appraisal", "words", "romero_valuation"),
    # The brief's example.
    _q("address proof", "concept", *PROOF_OF_ADDRESS),
    _q("proof of residence", "concept", *PROOF_OF_ADDRESS),
    _q("identity verification", "concept", *PROOF_OF_IDENTITY),
    _q("ID document", "concept", *PROOF_OF_IDENTITY),
    _q("source of wealth", "concept", *SOURCE_OF_WEALTH),
    _q("source of funds", "concept", *SOURCE_OF_WEALTH),
    _q("company ownership", "other", "larsen_share_register", "okafor_beneficial_owner"),
    _q("retirement savings", "other", "whitfield_pension"),
    _q("investment risk appetite", "other", "tan_risk_profile"),
    _q("inheritance", "other", "larsen_probate"),
    _q("tenancy", "other", "romero_lease"),
    _q("wedding", "other", "dubois_marriage"),
    _q("driver's license", "other", "dubois_driving_licence"),
    _q("employment income", "other", "romero_payslips"),
    _q("offshore trust", "other", "whitfield_trust_deed", "whitfield_letter_of_wishes"),
    _q("pizza", "unrelated"),
    _q("football results", "unrelated"),
    _q("car insurance claim", "unrelated"),
    _q("holiday photos", "unrelated"),
)
