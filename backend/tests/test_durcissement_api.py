"""Défenses de l'API et de l'ingestion relevées par l'audit de commercialisation (AUDIT.md)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from docs_assistant.api import app as api_app
from docs_assistant.api.app import app
from docs_assistant.cli import app as cli
from docs_assistant.config import get_settings
from docs_assistant.providers.embeddings import EmbeddingError, FakeEmbedder
from docs_assistant.providers.llm import LLMError
from docs_assistant.services import ingestion
from docs_assistant.services.ingestion import Outcome, ingest_folder, iter_supported_files
from docs_assistant.storage.models import Chunk, Document
from docs_assistant.storage.search import query_lexemes

pytestmark = pytest.mark.db

client = TestClient(app)


@pytest.fixture
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "uploads"
    monkeypatch.setattr(get_settings(), "upload_dir", folder)
    return folder


@pytest.mark.usefixtures("db_session", "uploads")
def test_upload_from_a_foreign_web_page_is_refused() -> None:
    files = {"file": ("note.md", b"# Note\n\nHello.\n", "text/markdown")}
    response = client.post("/documents", files=files, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


@pytest.mark.usefixtures("db_session", "uploads")
def test_upload_from_the_app_origin_and_from_scripts_is_accepted() -> None:
    files = {"file": ("note.md", b"# Note\n\nHello there.\n", "text/markdown")}
    allowed = client.post("/documents", files=files, headers={"Origin": "http://localhost:3000"})
    assert allowed.status_code == 201
    files = {"file": ("other.md", b"# Other\n\nAnother text.\n", "text/markdown")}
    assert client.post("/documents", files=files).status_code == 201  # pas d'Origin : curl


@pytest.mark.usefixtures("db_session", "uploads")
def test_streamed_body_beyond_the_limit_is_cut_with_413(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)

    def chunks() -> Iterator[bytes]:  # transfert « chunked », sans Content-Length
        boundary = b"--b\r\n"
        yield boundary + b'Content-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for _ in range(40):
            yield b"x" * 100_000
        yield b"\r\n--b--\r\n"

    headers = {"Content-Type": "multipart/form-data; boundary=b"}
    response = client.post("/documents", content=chunks(), headers=headers)
    assert response.status_code == 413


@pytest.mark.usefixtures("db_session", "uploads")
def test_document_with_too_many_passages_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ingestion, "MAX_CHUNKS_PER_DOCUMENT", 3)
    text = "\n\n".join(f"## Part {i}\n\nParagraph number {i}." for i in range(10))
    files = {"file": ("long.md", f"# Long\n\n{text}\n".encode(), "text/markdown")}
    response = client.post("/documents", files=files)
    assert response.status_code == 413


@pytest.mark.usefixtures("db_session", "uploads")
def test_document_without_text_is_refused() -> None:
    files = {"file": ("empty.html", b"<html><script>x()</script></html>", "text/html")}
    response = client.post("/documents", files=files)
    assert response.status_code == 422
    assert "aucun texte" in response.json()["detail"]


@pytest.mark.usefixtures("db_session")
def test_huge_offset_is_a_client_error_not_a_crash() -> None:
    assert client.get("/documents", params={"offset": 10**20}).status_code == 422


def test_long_questions_are_capped_in_lexemes(db_session: Session) -> None:
    question = " ".join(f"word{i}" for i in range(200))
    assert len(query_lexemes(db_session, question)) == 32


def test_lexeme_cap_keeps_the_first_words_not_the_alphabetical_ones(db_session: Session) -> None:
    question = "zebra warranty " + " ".join(f"apple{i}" for i in range(60))
    lexemes = query_lexemes(db_session, question)
    assert lexemes[:2] == ["zebra", "warranti"]


class _Broken:
    dim = 1024

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("Ollama (bge-m3) : timed out")

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        raise LLMError("Ollama (qwen2.5:7b) : timed out")
        yield ""


@pytest.mark.usefixtures("db_session")
def test_search_outage_shows_a_neutral_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_app, "get_embedder", _Broken)
    response = client.post("/chat", json={"question": "refund?"})
    assert response.status_code == 503
    assert response.json()["detail"] == api_app.UNAVAILABLE


def test_generation_outage_shows_a_neutral_message(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "refund.md").write_text("# Refund\n\nRefunds within 30 days.\n", encoding="utf-8")
    ingest_folder(db_session, tmp_path, FakeEmbedder())
    monkeypatch.setattr(api_app, "get_llm", _Broken)
    text = client.post("/chat", json={"question": "refund days?"}).text
    assert "event: error" in text
    assert "timed out" not in text


def test_delete_reports_a_file_it_could_not_remove(
    db_session: Session, uploads: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"file": ("locked.md", b"# Locked\n\nStill open elsewhere.\n", "text/markdown")}
    assert client.post("/documents", files=files).status_code == 201
    doc_id = db_session.scalar(select(Document.id))

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("file in use")

    monkeypatch.setattr(Path, "unlink", locked)
    result = CliRunner().invoke(cli, ["delete", str(doc_id)])
    assert result.exit_code == 0, result.output
    assert "locked.md" in result.output  # le fichier resté sur le disque est signalé


def test_folder_ingestion_ignores_links_that_leave_the_folder(tmp_path: Path) -> None:
    outside = tmp_path / "secret.md"
    outside.write_text("# Secret\n\nSalaries.\n", encoding="utf-8")
    folder = tmp_path / "corpus"
    folder.mkdir()
    (folder / "ok.md").write_text("# Ok\n\nPublic.\n", encoding="utf-8")
    try:
        os.symlink(outside, folder / "link.md")
    except OSError:
        pytest.skip("liens symboliques non autorisés sur ce système")
    assert [p.name for p in iter_supported_files(folder)] == ["ok.md"]


def test_cli_delete_removes_the_document_and_its_passages(
    db_session: Session, tmp_path: Path
) -> None:
    (tmp_path / "gone.md").write_text("# Gone\n\nTo be erased.\n", encoding="utf-8")
    report = ingest_folder(db_session, tmp_path, FakeEmbedder())
    assert report.counts[Outcome.ADDED] == 1
    doc_id = db_session.scalar(select(Document.id))
    result = CliRunner().invoke(cli, ["delete", str(doc_id)])
    assert result.exit_code == 0, result.output
    db_session.expire_all()
    assert db_session.scalar(select(func.count(Document.id))) == 0
    assert db_session.scalar(select(func.count(Chunk.id))) == 0
    assert CliRunner().invoke(cli, ["delete", str(doc_id)]).exit_code == 1
