"""Configuration lue dans l'environnement (préfixe DA_) ou dans le fichier .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Taille des vecteurs de bge-m3, fixée dans le schéma de la base (migration 0003).
# Changer de modèle d'embedding demande une migration et une réindexation complète.
EMBEDDING_DIM = 1024


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DA_", env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://docs:docs@localhost:5433/docs_assistant"

    ollama_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b"
    embedding_model: str = "bge-m3"

    # Dossier où sont rangés les fichiers envoyés par l'interface (data/uploads du dépôt).
    upload_dir: Path = Path(__file__).resolve().parents[3] / "data" / "uploads"
    max_upload_mb: int = 25

    # Origines du front autorisées (CORS, et seules pages web qui peuvent écrire) ;
    # en production : DA_CORS_ORIGINS='["https://docs.exemple.fr"]'.
    cors_origins: list[str] = ["http://localhost:3000"]

    # Domaines admis pour les URL et adresses d'une réponse (sous-domaines compris) ; vide :
    # tout domaine présent dans les sources est admis. DA_TRUSTED_DOMAINS='["acme.com"]'
    # masque l'adresse d'hameçonnage qu'un document piégé ferait recopier au modèle.
    trusted_domains: list[str] = []

    # "ollama" en usage réel, "fake" pour les tests et la CI (déterministe, sans GPU).
    provider: str = "ollama"


@lru_cache
def get_settings() -> Settings:
    return Settings()
