from typing import Annotated

from fastapi import Depends, Request
from pydantic import Field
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
    # a match. Measured on a 9-document KYC set: off-topic queries scored at most
    # 0.13, relevant documents at least 0.25. See docs/decisions.md, decision 4.
    document_similarity_threshold: float = Field(default=0.2, ge=-1, le=1)


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
