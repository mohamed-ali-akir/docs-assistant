"""Configuration lue dans l'environnement (préfixe DA_) ou dans le fichier .env."""

import ipaddress
import socket
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Taille des vecteurs de bge-m3, fixée dans le schéma de la base (migration 0003).
# Changer de modèle d'embedding demande une migration et une réindexation complète.
EMBEDDING_DIM = 1024

_LOCAL_HTTP_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


def _check_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address, host: str, allow_private: bool
) -> None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise ValueError(f"URL amont sur une plage IP interdite : {host}")
    if ip.is_private and not ip.is_loopback and not allow_private:
        raise ValueError(
            f"URL amont vers une IP privée ({host}) : "
            "activez DA_ALLOW_PRIVATE_UPSTREAM=true si le réseau interne est voulu."
        )


def validate_upstream_url(url: str, *, allow_private: bool = False) -> str:
    """Valide une URL amont (Ollama ou proxy LLM-Shield) contre les abus SSRF (IP + DNS)."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"URL amont invalide (http ou https attendu) : {url}")
    if parsed.username or parsed.password:
        raise ValueError("L'URL amont ne doit pas contenir d'identifiants intégrés")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError(f"URL amont sans nom d'hôte : {url}")

    if parsed.scheme == "http" and host not in _LOCAL_HTTP_HOSTS and not allow_private:
        allowed = sorted(_LOCAL_HTTP_HOSTS)
        raise ValueError(f"HTTP en clair autorisé uniquement en local ({allowed}), reçu : {host}")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        _check_ip(ip, host, allow_private)
    elif host not in _LOCAL_HTTP_HOSTS:
        try:
            infos = socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
        except socket.gaierror:
            infos = []
        for info in infos:
            addr = info[4][0]
            if isinstance(addr, str):
                _check_ip(ipaddress.ip_address(addr), host, allow_private)

    return url.rstrip("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DA_", env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    env: Literal["development", "production"] = "development"
    database_url: str = "postgresql+psycopg://docs:docs@localhost:5433/docs_assistant"

    # Serveur Ollama local (embeddings /api/embed, santé /api/tags, et chat par défaut).
    ollama_url: str = "http://localhost:11434"
    # Proxy LLM optionnel (ex. LLM-Shield : http://localhost:8001) ; par défaut, utilise ollama_url.
    llm_base_url: str | None = None
    # Protocole LLM : "ollama" (/api/chat NDJSON) ou "openai" (/v1/chat/completions SSE).
    llm_protocol: Literal["ollama", "openai"] = "ollama"
    # Clé Bearer optionnelle envoyée au proxy LLM (ex. LLM_SHIELD_API_KEY).
    llm_api_key: SecretStr = SecretStr("")
    allow_private_upstream: bool = False

    llm_model: str = "qwen2.5:7b"
    embedding_model: str = "bge-m3"

    # Authentification optionnelle en développement, obligatoire (fail-closed) en production.
    api_key: SecretStr = SecretStr("")
    admin_api_key: SecretStr = SecretStr("")

    # Limites opérationnelles par défaut.
    rate_limit_per_minute: int = 120
    max_concurrent_chats: int = 4
    # Reverse proxies de confiance autorisés à transmettre X-Forwarded-For (ex. ["127.0.0.1"]).
    trusted_proxies: list[str] = []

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

    # "ollama" en usage réel, "openai" pour un proxy OpenAI, "fake" pour les tests et la CI.
    provider: str = "ollama"

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        self.ollama_url = validate_upstream_url(
            self.ollama_url, allow_private=self.allow_private_upstream
        )
        if self.llm_base_url:
            self.llm_base_url = validate_upstream_url(
                self.llm_base_url, allow_private=self.allow_private_upstream
            )
        if self.env == "production":
            proxy_key = self.api_key.get_secret_value().strip()
            admin_key = self.admin_api_key.get_secret_value().strip()
            if not proxy_key:
                raise ValueError(
                    "DA_API_KEY doit être défini lorsque DA_ENV=production (fail-closed)."
                )
            if not admin_key:
                raise ValueError(
                    "DA_ADMIN_API_KEY doit être défini séparément en production (RBAC)."
                )
            if proxy_key == admin_key:
                raise ValueError("DA_ADMIN_API_KEY doit être distinct de DA_API_KEY.")
            if "://docs:docs@" in self.database_url:
                raise ValueError(
                    "Les identifiants Postgres par défaut (docs:docs) sont interdits en production."
                )
        return self

    @property
    def effective_llm_base_url(self) -> str:
        """URL effectivement utilisée pour la génération LLM (proxy LLM-Shield ou Ollama)."""
        return (self.llm_base_url or self.ollama_url).rstrip("/")

    @property
    def uses_external_llm_proxy(self) -> bool:
        """Vrai si les appels chat passent par un proxy distinct d'Ollama (ex. LLM-Shield)."""
        return bool(self.llm_base_url) and self.effective_llm_base_url != self.ollama_url.rstrip(
            "/"
        )

    def effective_admin_key(self) -> str:
        """Clé admin (en développement, retombe sur api_key si admin_api_key n'est pas défini)."""
        admin = self.admin_api_key.get_secret_value().strip()
        return admin or self.api_key.get_secret_value().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
