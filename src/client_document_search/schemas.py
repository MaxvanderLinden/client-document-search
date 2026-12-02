from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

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


def _text(max_length: int, *, required: bool = True) -> StringConstraints:
    """Strip surrounding whitespace, then enforce length; required text can't be blank."""
    return StringConstraints(
        strip_whitespace=True, min_length=1 if required else 0, max_length=max_length
    )


Name = Annotated[str, _text(MAX_NAME_CHARS)]
Description = Annotated[str, _text(MAX_DESCRIPTION_CHARS, required=False)]
Link = Annotated[str, _text(MAX_LINK_CHARS)]
Title = Annotated[str, _text(MAX_TITLE_CHARS)]
Content = Annotated[str, _text(MAX_CONTENT_CHARS)]
SearchQuery = Annotated[str, _text(MAX_QUERY_CHARS)]


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ClientCreate(BaseModel):
    first_name: Name
    last_name: Name
    email: Annotated[EmailStr, Field(max_length=MAX_EMAIL_CHARS)]
    description: Description | None = None
    social_links: Annotated[list[Link], Field(max_length=MAX_SOCIAL_LINKS)] = Field(
        default_factory=list
    )

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, email: str) -> str:
        # Emails are unique case-insensitively; the database stores them lower-case.
        return email.lower()


class Client(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    first_name: str
    last_name: str
    email: str
    description: str | None
    social_links: list[str]
    created_at: datetime


class DocumentCreate(BaseModel):
    title: Title
    content: Content


class Document(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    title: str
    content: str
    created_at: datetime


class ClientSummary(BaseModel):
    """The client a document belongs to, so a document result needs no second request."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    first_name: str
    last_name: str


ClientField = Literal["first_name", "last_name", "email", "description"]


class ClientResult(BaseModel):
    type: Literal["client"] = "client"
    client: Client
    matched_on: list[ClientField] = Field(
        description=(
            "Fields that contain a query word. For a typo match, also the fields the "
            "query was close to."
        ),
        examples=[["email"]],
    )


class DocumentResult(BaseModel):
    type: Literal["document"] = "document"
    document: Document
    client: ClientSummary


# `type` tells callers (and /docs) which of the two shapes an item has.
SearchResult = Annotated[ClientResult | DocumentResult, Field(discriminator="type")]
