import pytest
from pydantic import ValidationError

from client_document_search.schemas import (
    MAX_CONTENT_CHARS,
    MAX_DESCRIPTION_CHARS,
    MAX_NAME_CHARS,
    MAX_SOCIAL_LINKS,
    ClientCreate,
    DocumentCreate,
)

VALID_CLIENT = {"first_name": "John", "last_name": "Doe", "email": "john.doe@neviswealth.com"}
VALID_DOCUMENT = {"title": "Utility bill", "content": "Electricity bill for March."}


def test_client_create_lowercases_email() -> None:
    client = ClientCreate.model_validate({**VALID_CLIENT, "email": "John.Doe@NevisWealth.com"})

    assert client.email == "john.doe@neviswealth.com"


def test_client_create_strips_whitespace_and_defaults_optional_fields() -> None:
    client = ClientCreate.model_validate({**VALID_CLIENT, "first_name": "  John  "})

    assert client.model_dump() == {
        "first_name": "John",
        "last_name": "Doe",
        "email": "john.doe@neviswealth.com",
        "description": None,
        "social_links": [],
    }


@pytest.mark.parametrize(
    "overrides",
    [
        {"first_name": "   "},
        {"last_name": "x" * (MAX_NAME_CHARS + 1)},
        {"email": "not-an-email"},
        {"email": "john@"},
        {"description": "x" * (MAX_DESCRIPTION_CHARS + 1)},
        {"social_links": ["https://example.com"] * (MAX_SOCIAL_LINKS + 1)},
        {"social_links": ["  "]},
        {"social_links": "https://example.com"},
        {"first_name": "Jo\x00hn"},
        {"description": "Private \x00banking"},
        {"social_links": ["https://example.com/\x00"]},
    ],
    ids=[
        "blank-first-name",
        "long-last-name",
        "invalid-email",
        "email-without-domain",
        "long-description",
        "too-many-social-links",
        "blank-social-link",
        "social-links-not-a-list",
        "nul-in-name",
        "nul-in-description",
        "nul-in-social-link",
    ],
)
def test_client_create_rejects_invalid_input(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ClientCreate.model_validate({**VALID_CLIENT, **overrides})


@pytest.mark.parametrize("field", ["first_name", "last_name", "email"])
def test_client_create_requires_field(field: str) -> None:
    payload = {key: value for key, value in VALID_CLIENT.items() if key != field}

    with pytest.raises(ValidationError):
        ClientCreate.model_validate(payload)


def test_document_create_accepts_content_at_limit() -> None:
    document = DocumentCreate.model_validate({**VALID_DOCUMENT, "content": "x" * MAX_CONTENT_CHARS})

    assert len(document.content) == MAX_CONTENT_CHARS


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": ""},
        {"title": " \n\t "},
        {"content": "   "},
        {"content": "x" * (MAX_CONTENT_CHARS + 1)},
        {"title": "Utility\x00bill"},
        {"content": "Electricity\x00bill"},
    ],
    ids=[
        "empty-title",
        "blank-title",
        "blank-content",
        "content-over-limit",
        "nul-in-title",
        "nul-in-content",
    ],
)
def test_document_create_rejects_invalid_input(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DocumentCreate.model_validate({**VALID_DOCUMENT, **overrides})
