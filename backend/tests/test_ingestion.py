from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docs_assistant.providers.embeddings import EmbeddingError, FakeEmbedder
from docs_assistant.services.ingestion import IngestReport, Outcome
from docs_assistant.services.ingestion import ingest_folder as _ingest_folder
from docs_assistant.storage.models import Chunk, Document

pytestmark = pytest.mark.db


def ingest_folder(session: Session, folder: Path) -> IngestReport:
    return _ingest_folder(session, folder, FakeEmbedder())


def _write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _count(session: Session, model: type[Document] | type[Chunk]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_folder_is_indexed_with_locations(db_session: Session, tmp_path: Path) -> None:
    _write(tmp_path, "policies/refund.md", "# Refunds\n\n## Window\n\nWithin 30 days.\n")
    _write(tmp_path, "notes.txt", "NOTES\n\nAgenda\n\nWe talked.\n")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.ADDED] == 2
    source = (tmp_path / "policies/refund.md").resolve().as_posix()
    doc = db_session.scalar(select(Document).where(Document.source == source))
    assert doc is not None
    assert doc.title == "Refunds"
    assert [(c.section, c.content) for c in doc.chunks] == [("Window", "Within 30 days.")]


def test_reingesting_the_same_folder_changes_nothing(db_session: Session, tmp_path: Path) -> None:
    _write(tmp_path, "a.md", "# A\n\nAlpha text.\n")
    ingest_folder(db_session, tmp_path)

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.UNCHANGED] == 1
    assert report.chunks_written == 0
    assert _count(db_session, Document) == 1


def test_modified_file_replaces_its_chunks(db_session: Session, tmp_path: Path) -> None:
    path = _write(tmp_path, "a.md", "# A\n\nOld text.\n")
    ingest_folder(db_session, tmp_path)
    path.write_text("# A\n\nNew text.\n\nMore new text.\n", encoding="utf-8")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.UPDATED] == 1
    contents = db_session.scalars(select(Chunk.content)).all()
    assert contents == ["New text. More new text."]


def test_same_content_under_another_name_is_a_duplicate(
    db_session: Session, tmp_path: Path
) -> None:
    _write(tmp_path, "a.md", "# A\n\nSame.\n")
    _write(tmp_path, "copy/a.md", "# A\n\nSame.\n")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.ADDED] == 1
    assert report.counts[Outcome.DUPLICATE] == 1


def test_broken_file_is_reported_and_others_are_kept(db_session: Session, tmp_path: Path) -> None:
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    _write(tmp_path, "ok.md", "# Ok\n\nFine.\n")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.FAILED] == 1
    assert report.counts[Outcome.ADDED] == 1
    assert "broken.pdf" in report.errors[0]


def test_same_relative_path_in_two_folders_are_two_documents(
    db_session: Session, tmp_path: Path
) -> None:
    _write(tmp_path, "a/README.md", "# HR\n\nHoliday rules.\n")
    _write(tmp_path, "b/README.md", "# Support\n\nRefund rules.\n")

    ingest_folder(db_session, tmp_path / "a")
    report = ingest_folder(db_session, tmp_path / "b")

    assert report.counts[Outcome.ADDED] == 1
    assert _count(db_session, Document) == 2


def test_file_rewritten_as_copy_of_another_becomes_a_duplicate(
    db_session: Session, tmp_path: Path
) -> None:
    a = _write(tmp_path, "a.md", "# A\n\nAlpha.\n")
    _write(tmp_path, "b.md", "# B\n\nBeta.\n")
    ingest_folder(db_session, tmp_path)
    a.write_text("# B\n\nBeta.\n", encoding="utf-8")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.DUPLICATE] == 1
    assert _count(db_session, Document) == 1


def test_very_long_section_title_is_truncated_not_fatal(
    db_session: Session, tmp_path: Path
) -> None:
    _write(tmp_path, "long.md", "# T\n\n## " + "x" * 700 + "\n\nBody.\n")

    report = ingest_folder(db_session, tmp_path)

    assert report.counts[Outcome.ADDED] == 1
    section = db_session.scalar(select(Chunk.section))
    assert section is not None
    assert len(section) == 512


def test_every_chunk_gets_an_embedding(db_session: Session, tmp_path: Path) -> None:
    _write(tmp_path, "a.md", "# A\n\nAlpha.\n\n## S\n\nBeta.\n")
    ingest_folder(db_session, tmp_path)
    vectors = db_session.scalars(select(Chunk.embedding)).all()
    assert len(vectors) == 2
    assert all(v is not None and len(v) == 1024 for v in vectors)


def test_unreachable_embedding_model_stops_ingestion_without_writing(
    db_session: Session, tmp_path: Path
) -> None:
    class BrokenEmbedder(FakeEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            raise EmbeddingError("Ollama down")

    _write(tmp_path, "a.md", "# A\n\nAlpha.\n")
    with pytest.raises(EmbeddingError):
        _ingest_folder(db_session, tmp_path, BrokenEmbedder())
    db_session.rollback()
    assert _count(db_session, Document) == 0
