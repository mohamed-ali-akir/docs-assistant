"""Ingestion : fichier -> texte localisé -> passages -> base.

Un document est identifié par sa source (chemin absolu du fichier, ou identifiant d'upload).
Son empreinte SHA-256 décide du travail à faire : identique = rien ; différente = passages
remplacés ; même contenu déjà présent sous une autre source = doublon ignoré.
"""

import hashlib
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm import Session

from docs_assistant.core.chunking import chunk_document
from docs_assistant.core.parsing import SUPPORTED_SUFFIXES, DocumentTooLargeError, parse
from docs_assistant.providers.embeddings import Embedder, EmbeddingError
from docs_assistant.services.retrieval import check_embedder
from docs_assistant.storage.models import Chunk, Document

# Environ 1 500 pages de texte : au-delà, un seul fichier monopoliserait le GPU des heures.
MAX_CHUNKS_PER_DOCUMENT = 5000


class EmptyDocumentError(ValueError):
    """Document dont aucun texte n'a pu être extrait (PDF scanné, page vide...)."""


class Outcome(StrEnum):
    ADDED = "added"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    DUPLICATE = "duplicate"
    FAILED = "failed"


@dataclass
class IngestReport:
    counts: dict[Outcome, int] = field(default_factory=lambda: dict.fromkeys(Outcome, 0))
    errors: list[str] = field(default_factory=list)
    chunks_written: int = 0

    def record(self, outcome: Outcome) -> None:
        self.counts[outcome] += 1


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ingest_file(
    session: Session, path: Path, source: str, embedder: Embedder
) -> tuple[Outcome, int]:
    """Indexe un fichier sous le nom `source`. Renvoie le résultat et le nombre de passages écrits.

    Ne fait pas de commit : l'appelant décide de la transaction.
    """
    data = path.read_bytes()
    digest = sha256(data)
    existing = session.scalar(select(Document).where(Document.source == source))
    if existing is not None and existing.content_hash == digest:
        return Outcome.UNCHANGED, 0
    twin = session.scalar(
        select(Document.id)
        .where(Document.content_hash == digest, Document.source != source)
        .limit(1)
    )
    if twin is not None:
        if existing is not None:
            session.delete(existing)  # son nouveau contenu existe déjà ailleurs
        return Outcome.DUPLICATE, 0

    parsed = parse(path)
    chunks = chunk_document(parsed)
    if not chunks:
        raise EmptyDocumentError("aucun texte n'a pu être extrait du document")
    if len(chunks) > MAX_CHUNKS_PER_DOCUMENT:
        raise DocumentTooLargeError(
            f"{len(chunks)} passages, plus que la limite de {MAX_CHUNKS_PER_DOCUMENT} par document"
        )
    # Embeddings calculés avant toute écriture : si Ollama échoue, la base n'est pas touchée.
    vectors = embedder.embed([c.embedding_text(parsed.title) for c in chunks])
    if existing is None:
        doc = Document(source=source)
        session.add(doc)
        outcome = Outcome.ADDED
    else:
        doc = existing
        doc.chunks.clear()
        session.flush()  # supprime les anciens passages avant d'insérer les nouveaux ordinaux
        outcome = Outcome.UPDATED
    doc.title = parsed.title[:512]
    doc.fmt = path.suffix.lower().lstrip(".")
    doc.content_hash = digest
    doc.size_bytes = len(data)
    doc.chunks = [
        Chunk(
            ordinal=c.ordinal,
            content=c.content,
            page=c.page,
            section=c.section[:512] if c.section else None,
            context=c.context(doc.title),
            embedding=vector,
        )
        for c, vector in zip(chunks, vectors, strict=True)
    ]
    session.flush()
    return outcome, len(chunks)


@dataclass(frozen=True)
class DeletedDocument:
    title: str
    leftover_file: Path | None  # fichier déposé qu'on n'a pas pu effacer (verrouillé, droits)


def delete_document(
    session: Session, document_id: uuid.UUID, upload_dir: Path
) -> DeletedDocument | None:
    """Efface un document et ses passages ; None s'il n'existe pas.

    Le fichier n'est supprimé que s'il a été envoyé par l'interface (rangé sous `upload_dir`) :
    un dossier ingéré appartient à son propriétaire, on n'y touche pas.
    """
    doc = session.get(Document, document_id)
    if doc is None:
        return None
    title, source = doc.title, Path(doc.source)
    session.delete(doc)
    session.commit()
    if not source.resolve().is_relative_to(upload_dir.resolve()):
        return DeletedDocument(title, leftover_file=None)
    try:
        source.unlink(missing_ok=True)
    except OSError:
        return DeletedDocument(title, leftover_file=source)
    with suppress(OSError):
        source.parent.rmdir()  # dossier de l'empreinte, s'il est vide
    return DeletedDocument(title, leftover_file=None)


def iter_supported_files(folder: Path) -> list[Path]:
    """Fichiers pris en charge du dossier, sans suivre un lien qui mène hors du dossier."""
    root = folder.resolve()
    return sorted(
        p
        for p in folder.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_SUFFIXES
        and p.resolve().is_relative_to(root)
    )


def ingest_folder(session: Session, folder: Path, embedder: Embedder) -> IngestReport:
    """Indexe tous les fichiers pris en charge du dossier ; un fichier illisible n'arrête rien."""
    check_embedder(embedder)
    report = IngestReport()
    for path in iter_supported_files(folder):
        source = path.resolve().as_posix()
        try:
            outcome, written = ingest_file(session, path, source, embedder)
            session.commit()  # un commit par fichier : une erreur ne perd pas le travail fait
        except (OperationalError, InterfaceError, EmbeddingError):
            raise  # base ou modèle injoignable : inutile d'essayer les fichiers suivants
        except Exception as exc:
            session.rollback()
            report.record(Outcome.FAILED)
            report.errors.append(f"{source} : {type(exc).__name__}: {exc}")
            continue
        report.record(outcome)
        report.chunks_written += written
    return report
