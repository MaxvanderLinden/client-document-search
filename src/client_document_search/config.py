from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Local-only default matching docker-compose; deployments must override it.
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
