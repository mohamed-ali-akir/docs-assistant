"""Tests de durcissement sécurité, production fail-closed, RBAC, débit, SSRF et DELETE API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docs_assistant.api import app as api_app
from docs_assistant.api.app import create_app
from docs_assistant.config import Settings, validate_upstream_url
from docs_assistant.core.prompt import looks_french
from docs_assistant.providers.embeddings import EmbeddingError
from docs_assistant.storage.models import Chunk, Document

# --- SSRF validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "gopher://127.0.0.1:11434",
        "http://user:pass@localhost:11434",
        "http://169.254.169.254/latest/meta-data",
        "http://[::ffff:169.254.169.254]/latest",
        "http://0.0.0.0:11434",
        "http://224.0.0.1:11434",
        "http://10.0.0.5:11434",
        "http://example.com:11434",
    ],
)
def test_validate_upstream_url_blocks_unsafe_targets(url: str) -> None:
    with pytest.raises(ValueError, match=r"URL amont|HTTP en clair"):
        validate_upstream_url(url)


def test_validate_upstream_url_allows_local_https_and_explicit_private() -> None:
    assert validate_upstream_url("http://localhost:11434/") == "http://localhost:11434"
    assert validate_upstream_url("http://127.0.0.1:8001") == "http://127.0.0.1:8001"
    assert validate_upstream_url("https://api.openai.com/v1/") == "https://api.openai.com/v1"
    assert (
        validate_upstream_url("http://llm-shield:8000", allow_private=True)
        == "http://llm-shield:8000"
    )
    assert (
        validate_upstream_url("http://10.0.0.5:11434", allow_private=True)
        == "http://10.0.0.5:11434"
    )
    # Link-local metadata stays blocked even when allow_private=True.
    with pytest.raises(ValueError, match="plage IP interdite"):
        validate_upstream_url("http://169.254.169.254", allow_private=True)


# --- Production fail-closed settings ------------------------------------------------------


def test_production_mode_enforces_fail_closed_keys_and_db_credentials() -> None:
    with pytest.raises(ValueError, match="DA_API_KEY"):
        Settings(env="production", database_url="postgresql+psycopg://app:strong@db:5432/da")

    with pytest.raises(ValueError, match="DA_ADMIN_API_KEY"):
        Settings(
            env="production",
            api_key=SecretStr("reader-secret"),
            database_url="postgresql+psycopg://app:strong@db:5432/da",
        )

    with pytest.raises(ValueError, match="distinct"):
        Settings(
            env="production",
            api_key=SecretStr("same-secret"),
            admin_api_key=SecretStr("same-secret"),
            database_url="postgresql+psycopg://app:strong@db:5432/da",
        )

    with pytest.raises(ValueError, match="docs:docs"):
        Settings(
            env="production",
            api_key=SecretStr("reader-secret"),
            admin_api_key=SecretStr("admin-secret"),
        )

    valid = Settings(
        env="production",
        api_key=SecretStr("reader-secret"),
        admin_api_key=SecretStr("admin-secret"),
        database_url="postgresql+psycopg://app:strong@db:5432/da",
    )
    prod_app = create_app(valid)
    prod_client = TestClient(prod_app)
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/openapi.json").status_code == 404


# --- Security headers, X-Request-ID, RBAC auth, rate limit, /ready, DELETE ----------------


@pytest.mark.db
def test_security_headers_and_request_id_sanitization(db_session: Session) -> None:
    client = TestClient(create_app(Settings(provider="fake")))
    res = client.get("/health", headers={"X-Request-ID": "valid-req_1.2"})
    assert res.status_code == 200
    assert res.headers["x-request-id"] == "valid-req_1.2"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]

    bad_id = client.get("/health", headers={"X-Request-ID": "bad id; <script>"})
    assert bad_id.headers["x-request-id"] != "bad id; <script>"
    assert len(bad_id.headers["x-request-id"]) == 16


@pytest.mark.db
def test_rbac_api_keys_protect_read_and_admin_routes(db_session: Session, tmp_path: Path) -> None:
    cfg = Settings(
        provider="fake",
        api_key=SecretStr("reader-token"),
        admin_api_key=SecretStr("admin-token"),
        upload_dir=tmp_path,
    )
    client = TestClient(create_app(cfg))
    assert client.get("/documents").status_code == 401
    assert client.get("/documents", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert (
        client.get("/documents", headers={"Authorization": "Bearer reader-token"}).status_code
        == 200
    )

    files = {"file": ("doc.md", b"# Doc\n\nContent here.\n", "text/markdown")}
    # Reader key cannot upload or delete.
    assert (
        client.post(
            "/documents", files=files, headers={"Authorization": "Bearer reader-token"}
        ).status_code
        == 401
    )
    # Admin key can upload and delete.
    uploaded = client.post(
        "/documents", files=files, headers={"Authorization": "Bearer admin-token"}
    )
    assert uploaded.status_code == 201
    doc_id = db_session.scalar(select(Document.id))
    assert doc_id is not None

    assert (
        client.delete(
            f"/documents/{doc_id}", headers={"Authorization": "Bearer reader-token"}
        ).status_code
        == 401
    )
    deleted = client.delete(f"/documents/{doc_id}", headers={"Authorization": "Bearer admin-token"})
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    db_session.expire_all()
    assert db_session.scalar(select(func.count(Document.id))) == 0
    assert db_session.scalar(select(func.count(Chunk.id))) == 0
    assert (
        client.delete(
            f"/documents/{doc_id}", headers={"Authorization": "Bearer admin-token"}
        ).status_code
        == 404
    )


@pytest.mark.db
def test_rate_limiting_returns_429_with_security_headers(db_session: Session) -> None:
    cfg = Settings(provider="fake", rate_limit_per_minute=2)
    client = TestClient(create_app(cfg))
    assert client.get("/documents").status_code == 200
    assert client.get("/documents").status_code == 200
    limited = client.get("/documents")
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"
    assert limited.headers["x-content-type-options"] == "nosniff"
    assert limited.headers["x-frame-options"] == "DENY"


@pytest.mark.db
def test_invalid_content_length_returns_400_not_500(db_session: Session, tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(provider="fake", upload_dir=tmp_path)))
    res = client.post(
        "/documents",
        content=b"abc",
        headers={"Content-Type": "text/plain", "Content-Length": "not-a-number"},
    )
    assert res.status_code == 400


@pytest.mark.db
def test_ready_endpoint_reports_ready_and_not_ready(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(create_app(Settings(provider="fake")))
    ok = client.get("/ready")
    assert ok.status_code == 200
    assert ok.json()["status"] == "ready"

    class _BrokenEmb:
        dim = 1024

        def embed(self, texts: list[str]) -> list[list[float]]:
            raise EmbeddingError("down")

    monkeypatch.setattr(api_app, "get_embedder", _BrokenEmb)
    down = client.get("/ready")
    assert down.status_code == 503
    assert down.json()["status"] == "not_ready"


def test_validate_upstream_url_blocks_dns_resolving_to_metadata_or_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    def fake_metadata(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_metadata)
    with pytest.raises(ValueError, match="plage IP interdite"):
        validate_upstream_url("https://metadata.evil.example")

    def fake_private(*_args: object, **_kwargs: object) -> list[tuple[object, ...]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.42", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_private)
    with pytest.raises(ValueError, match="IP privée"):
        validate_upstream_url("https://internal.evil.example")
    assert (
        validate_upstream_url("https://internal.corp.example", allow_private=True)
        == "https://internal.corp.example"
    )


@pytest.mark.db
def test_rate_limiter_honors_x_forwarded_for_only_from_trusted_proxies(
    db_session: Session,
) -> None:
    # Sans trusted_proxies, X-Forwarded-For est ignoré (anti-spoofing).
    untrusted = TestClient(create_app(Settings(provider="fake", rate_limit_per_minute=1)))
    assert untrusted.get("/documents", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert untrusted.get("/documents", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429

    # Avec trusted_proxies=["testclient"], chaque client derrière proxy a son propre quota.
    trusted = TestClient(
        create_app(
            Settings(provider="fake", rate_limit_per_minute=1, trusted_proxies=["testclient"])
        )
    )
    assert trusted.get("/documents", headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 200
    assert trusted.get("/documents", headers={"X-Forwarded-For": "198.51.100.2"}).status_code == 200
    assert trusted.get("/documents", headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 429


# --- Language detection regression (AUDIT.md QUA-7) ---------------------------------------


def test_looks_french_does_not_misclassify_english_with_french_place_name() -> None:
    assert looks_french("What are the opening hours of the Le Mans store?") is False
    assert looks_french("What is our refund policy?") is False
    assert looks_french("Combien de jours de télétravail par semaine ?") is True
    assert looks_french("Quel est le delai de remboursement ?") is True
