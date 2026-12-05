from typing import Annotated

from fastapi import Depends, Request
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Local-only default matching docker-compose; deployments must override it.
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"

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
    # Per attempt. The SDK retries twice (429, 5xx, timeouts), so a summary request
    # waits at most about three times this before it returns 503.
    summary_timeout_seconds: float = Field(default=20, gt=0)


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
