from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)
from pydantic.config import JsonDict

# Length limits keep one request from storing (and later processing) unbounded text.
MAX_NAME_CHARS = 200
MAX_EMAIL_CHARS = 320  # RFC 5321: 64-char local part + @ + 255-char domain
MAX_DESCRIPTION_CHARS = 5_000
MAX_SOCIAL_LINKS = 20
MAX_LINK_CHARS = 2_048
MAX_TITLE_CHARS = 500
# Roughly 40 pages of text: enough for a long statement or letter.
MAX_CONTENT_CHARS = 100_000
# Room for a natural-language question; bounds the work one search can cause.
MAX_QUERY_CHARS = 500

# Swagger example values: the same records as the README's example queries.
# John Doe's id in the sample data (seed.py), so examples that use it work after seeding.
EXAMPLE_CLIENT_ID = UUID("65f8713f-5f09-4d79-9a41-a65c5719ea6a")
JOHN_ID = str(EXAMPLE_CLIENT_ID)
EXAMPLE_CLIENT: JsonDict = {
    "id": JOHN_ID,
    "first_name": "John",
    "last_name": "Doe",
    "email": "john.doe@neviswealth.com",
    "description": "Long-standing private banking client; prefers quarterly reviews in person.",
    "social_links": ["https://www.linkedin.com/in/john-doe-example"],
    "created_at": "2026-12-03T20:12:12.873271Z",
}
# John Doe's electricity bill in the sample data, so the summary example works too.
EXAMPLE_DOCUMENT_ID = UUID("667c826d-a885-45b4-abfc-12e9e04b1ff8")
EXAMPLE_DOCUMENT: JsonDict = {
    "id": str(EXAMPLE_DOCUMENT_ID),
    "client_id": JOHN_ID,
    "title": "Limmat Energie invoice March 2026",
    "content": (
        "Utility bill for electricity supplied to Seestrasse 12, 8002 Zurich, for 1 to "
        "31 March 2026. Account holder: John Doe. Amount due: CHF 84.20, payable by "
        "30 April 2026."
    ),
    "created_at": "2026-12-03T20:12:12.931743Z",
}
EXAMPLE_DOCUMENT_SUMMARY: JsonDict = {
    "document_id": EXAMPLE_DOCUMENT["id"],
    "facts": {
        "document_type": "utility bill",
        "issuer": "Limmat Energie",
        "dates": [
            {"on": "2026-03-01", "label": "billing period start"},
            {"on": "2026-03-31", "label": "billing period end"},
            {"on": "2026-04-30", "label": "payable by"},
        ],
        "person": "John Doe",
        "address": "Seestrasse 12, 8002 Zurich",
        "amounts": [{"value": "84.20", "currency": "CHF", "label": "amount due"}],
        "description": (
            "Electricity bill for March 2026 addressed to John Doe at Seestrasse 12, "
            "Zurich, which can serve as proof of address."
        ),
    },
    "generated_by": "claude-haiku-5-5",
    "created_at": "2026-12-03T20:15:41.204118Z",
}
EXAMPLE_CLIENT_SUMMARY: JsonDict = {"id": JOHN_ID, "first_name": "John", "last_name": "Doe"}
EXAMPLE_CLIENT_RESULT: JsonDict = {
    "type": "client",
    "client": EXAMPLE_CLIENT,
    "matched_on": ["email"],
}
EXAMPLE_DOCUMENT_RESULT: JsonDict = {
    "type": "document",
    "document": EXAMPLE_DOCUMENT,
    "client": EXAMPLE_CLIENT_SUMMARY,
    "snippet": (
        "**Utility** **bill** for **electricity** supplied to Seestrasse 12, 8002 "
        "Zurich, for 1 to 31 March 2026. Account holder: John Doe. Amount due: CHF "
        "84.20, payable by 30 April"
    ),
    "matched_on": ["content"],
    "expanded_from": ["proof of address"],
    "expanded_by": "concept list",
}


def _text(max_length: int, *, required: bool = True) -> StringConstraints:
    """Strip surrounding whitespace, then enforce length; required text can't be blank."""
    return StringConstraints(
        strip_whitespace=True, min_length=1 if required else 0, max_length=max_length
    )


def _without_nul(value: str) -> str:
    # Postgres text can't hold NUL, so this is a 422 here rather than a 500 there.
    if "\x00" in value:
        msg = "must not contain NUL (\\u0000) characters"
        raise ValueError(msg)
    return value


WithoutNul = AfterValidator(_without_nul)


def _http_url(value: str) -> str:
    # Checked, not parsed into `HttpUrl`: that rewrites what was sent (it adds a trailing
    # slash to a bare host), and the API returns a link exactly as it was stored.
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        msg = "must be an http or https URL"
        raise ValueError(msg)
    return value


HttpLink = AfterValidator(_http_url)

Name = Annotated[str, _text(MAX_NAME_CHARS), WithoutNul]
Description = Annotated[str, _text(MAX_DESCRIPTION_CHARS, required=False), WithoutNul]
Link = Annotated[str, _text(MAX_LINK_CHARS), WithoutNul, HttpLink]
Title = Annotated[str, _text(MAX_TITLE_CHARS), WithoutNul]
Content = Annotated[str, _text(MAX_CONTENT_CHARS), WithoutNul]
SearchQuery = Annotated[str, _text(MAX_QUERY_CHARS), WithoutNul]


class ValidationErrorItem(BaseModel):
    """One problem FastAPI found in the request."""

    type: str
    loc: list[str | int]
    msg: str
    input: object = None
    ctx: dict[str, object] | None = None


class HTTPValidationError(BaseModel):
    """The 422 body: FastAPI's own shape, so `/docs` documents what really comes back."""

    detail: list[ValidationErrorItem]


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ClientCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "first_name": "Emma",
                    "last_name": "Keller",
                    "email": "Emma.Keller@example.ch",
                    "description": "Retired surgeon in Basel; planning a family foundation.",
                    "social_links": ["https://www.linkedin.com/in/emma-keller-example"],
                }
            ]
        }
    )

    first_name: Name
    last_name: Name
    email: Annotated[EmailStr, Field(max_length=MAX_EMAIL_CHARS)]
    description: Description | None = None
    social_links: Annotated[list[Link], Field(max_length=MAX_SOCIAL_LINKS)] | None = Field(
        default_factory=list
    )

    @field_validator("social_links")
    @classmethod
    def null_links_as_none_sent(cls, links: list[str] | None) -> list[str]:
        # Many clients send an optional field with no value as null, like `description`.
        return links or []

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, email: str) -> str:
        # Emails are unique case-insensitively; the database stores them lower-case.
        return email.lower()


class Client(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_extra={"examples": [EXAMPLE_CLIENT]}
    )

    id: UUID
    first_name: str
    last_name: str
    email: str
    description: str | None
    social_links: list[str]
    created_at: datetime


class DocumentCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Water bill Q3 2026",
                    "content": (
                        "Water and wastewater charges for Rheinweg 8, 4058 Basel, July to "
                        "September 2026. Customer: Emma Keller. Amount due: CHF 212.40."
                    ),
                }
            ]
        }
    )

    title: Title
    content: Content


class Document(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_extra={"examples": [EXAMPLE_DOCUMENT]}
    )

    id: UUID
    client_id: UUID
    title: str
    content: str
    created_at: datetime


class ClientSummary(BaseModel):
    """The client a document belongs to, so a document result needs no second request."""

    model_config = ConfigDict(
        from_attributes=True, json_schema_extra={"examples": [EXAMPLE_CLIENT_SUMMARY]}
    )

    id: UUID
    first_name: str
    last_name: str


ClientField = Literal["first_name", "last_name", "email", "description"]


class ClientResult(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_CLIENT_RESULT]})

    type: Literal["client"] = "client"
    client: Client
    matched_on: list[ClientField] = Field(
        description=(
            "Fields that contain a query word. For a typo match, also the fields the "
            "query was close to."
        ),
        examples=[["email"]],
    )


# Where a query word (or a KYC concept's term) was found, or "meaning" when the
# document was found by its embedding.
DocumentMatch = Literal["title", "content", "meaning"]


class DocumentResult(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_DOCUMENT_RESULT]})

    type: Literal["document"] = "document"
    document: Document
    client: ClientSummary
    snippet: str = Field(
        description=(
            "A passage of the content around the matched words, each wrapped in `**`. "
            "Plain text: escape it before rendering it as HTML. Without a word match, "
            "the start of the content."
        ),
        examples=["Proof of address: **utility** **bill** for 1 Main St, Zurich"],
    )
    matched_on: list[DocumentMatch] = Field(
        description=(
            "`title` or `content` when they contain a query word or a term of a "
            "concept in `expanded_from`; `meaning` when the text is close in meaning."
        ),
        examples=[["content", "meaning"]],
    )
    expanded_from: list[str] = Field(
        description=(
            "KYC concepts the query named whose document types this document "
            "contains, such as `proof of address` for a utility bill."
        ),
        examples=[["proof of address"]],
    )
    expanded_by: str | None = Field(
        description=(
            "Where the concepts in `expanded_from` came from: `concept list` for the "
            "reviewed KYC list, or the language model that suggested them for a query "
            "the list doesn't know. Null when `expanded_from` is empty."
        ),
        examples=["concept list"],
    )


# `type` tells callers (and /docs) which of the two shapes an item has.
SearchResult = Annotated[ClientResult | DocumentResult, Field(discriminator="type")]


# Document summaries (docs/decisions.md, decision 6). `DocumentFacts` is also the
# output schema the model fills in, so its field descriptions are instructions to it.


class Amount(BaseModel):
    value: str = Field(description="The number as the document writes it, such as `84.20`.")
    currency: str | None = Field(
        description="ISO 4217 code, such as `CHF`, when the document gives a currency."
    )
    label: str = Field(description="What the amount is, such as `amount due` or `balance`.")


def _calendar_date(value: str) -> str:
    # The pattern allows `2026-13` and `2026-02-30`; these don't exist.
    year, month, day = [*value.split("-"), "01", "01"][:3]
    date(int(year), int(month), int(day))
    return value


# ISO 8601 at the precision the document gives, not a `date`: "valid until 2031" has
# no day, and a padded `2031-01-01` would state one the document doesn't.
PartialDate = Annotated[
    str,
    StringConstraints(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$"),
    AfterValidator(_calendar_date),
]


class LabelledDate(BaseModel):
    on: PartialDate = Field(
        description=(
            "The date as precisely as the document states it: `2031` for a year alone, "
            "`2026-03` for a month, `2026-03-31` for a day. Never add a month or day "
            "the document doesn't give."
        )
    )
    label: str = Field(description="What the date is, such as `issued`, `valid until` or `due`.")


class DocumentFacts(BaseModel):
    """What a document states. `null` or `[]` where it doesn't say."""

    document_type: str | None = Field(
        description="What the document is, such as `utility bill` or `passport copy`."
    )
    issuer: str | None = Field(description="Who issued it, such as a company or an authority.")
    dates: list[LabelledDate] = Field(
        description="Dates the document states, such as when it was issued or expires."
    )
    person: str | None = Field(description="The person the document is about or addressed to.")
    address: str | None = Field(description="The postal address the document states.")
    amounts: list[Amount] = Field(description="Money amounts the document states.")
    description: str = Field(
        description="One sentence: what the document is, and what it can prove for KYC."
    )


class DocumentSummary(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_DOCUMENT_SUMMARY]})

    document_id: UUID
    facts: DocumentFacts
    generated_by: str = Field(
        description=(
            "The model that wrote `facts`. Generated facts can be wrong: check them "
            "against the document before relying on them."
        )
    )
    created_at: datetime
