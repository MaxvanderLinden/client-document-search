from typing import Annotated, Self

from fastapi import Depends, Request
from pydantic import Field, SecretStr, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# SHA-256 of an API key, as lower-case hex (scripts/new_api_key.py prints one).
ApiKeyHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Local-only default matching docker-compose; deployments must override it.
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    # Postgres cancels any statement of the app that runs longer, so one slow search
    # can't hold a pooled connection for minutes. A search that hits it returns 503.
    # Searches take milliseconds to about a second at the sizes the README assumes;
    # this is the backstop for the day they don't. Migrations set their own limit.
    statement_timeout_seconds: float = Field(default=5, gt=0)

    # Lowest pg_trgm word_similarity between the query and a client's full name or
    # email that still counts as a typo match. Measured: 0.5 keeps "jon doe" (0.55)
    # and "neviswelth" (0.64) but drops near-miss names like "joan" for "john doe"
    # (0.40) and "john smith" for "john doe" (0.45). See docs/decisions.md.
    client_fuzzy_threshold: float = Field(default=0.5, ge=0, le=1)

    # Local static embedding model for documents (docs/decisions.md, decision 2).
    # Changing it needs every document re-embedded; until then the old vectors are
    # ignored, and those documents are found by full-text search only.
    embedding_model: str = "minishlab/potion-retrieval-32M"

    # Lowest cosine similarity between query and document embeddings that counts as
    # a match. Set on two small sets, where relevant documents scored 0.25 and up and
    # unrelated ones at most 0.21. On the labelled evaluation set some unrelated ones
    # pass it, but lower values let more through (decisions 4 and 8).
    document_similarity_threshold: float = Field(default=0.25, ge=-1, le=1)

    # Document summaries (docs/decisions.md, decision 6). Without a key they return 503
    # and nothing else changes. With one, each summarised document is sent to Anthropic.
    anthropic_api_key: SecretStr | None = None
    summary_model: str = "claude-haiku-5-5"
    # The whole call, retries included: past it, the request returns 503. Below common
    # proxy timeouts (60 s), so the caller gets the 503 and not a gateway error.
    summary_timeout_seconds: float = Field(default=30, gt=0)

    # Query expansion by a language model (docs/decisions.md, decision 9), for queries
    # the KYC concept list doesn't know and no client matches by name or email. Off
    # unless set: with it on, the text of those queries is sent to Anthropic. Needs
    # `anthropic_api_key`.
    query_expansion: bool = False
    query_expansion_model: str = "claude-haiku-5-5"
    # The whole call, with no retry. Past it, search goes on without expansion.
    query_expansion_timeout_seconds: float = Field(default=2, gt=0)

    # API keys (docs/decisions.md, decision 7): each holder's name, mapped to the
    # SHA-256 of their key. Empty turns authentication off, for local use.
    api_key_hashes: dict[str, ApiKeyHash] = {}
    # compose.prod.yml sets it, so a deployment can't start with authentication off.
    require_api_keys: bool = False

    @model_validator(mode="after")
    def _keys_present_when_required(self) -> Self:
        if self.require_api_keys and not self.api_key_hashes:
            raise ValueError("REQUIRE_API_KEYS is set, but API_KEY_HASHES has no keys")
        if self.query_expansion and not self.anthropic_api_key:
            raise ValueError("QUERY_EXPANSION is set, but ANTHROPIC_API_KEY is not")
        return self


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
