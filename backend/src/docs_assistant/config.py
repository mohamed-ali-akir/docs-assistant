"""Configuration lue dans l'environnement (préfixe DA_) ou dans le fichier .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DA_", env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://docs:docs@localhost:5433/docs_assistant"

    ollama_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b"
    embedding_model: str = "bge-m3"
    embedding_dim: int = 1024

    # "ollama" en usage réel, "fake" pour les tests et la CI (déterministe, sans GPU).
    provider: str = "ollama"


@lru_cache
def get_settings() -> Settings:
    return Settings()
