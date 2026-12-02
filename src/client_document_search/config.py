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


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
