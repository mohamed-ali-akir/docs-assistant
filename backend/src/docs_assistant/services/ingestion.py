"""Ingestion : fichier -> texte localisé -> passages -> base.

Un document est identifié par sa source (chemin absolu du fichier, ou identifiant d'upload).
Son empreinte SHA-256 décide du travail à faire : identique = rien ; différente = passages
remplacés ; même contenu déjà présent sous une autre source = doublon ignoré.
"""

import hashlib
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm import Session

from docs_assistant.core.chunking import chunk_document
from docs_assistant.core.parsing import SUPPORTED_SUFFIXES, parse
from docs_assistant.providers.embeddings import Embedder, EmbeddingError
from docs_assistant.services.retrieval import check_embedder
from docs_assistant.storage.models import Chunk, Document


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
    # Embeddings calculés avant toute écriture : si Ollama échoue, la base n'est pas touchée.
    vectors = embedder.embed([c.embedding_text(parsed.title) for c in chunks]) if chunks else []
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


def iter_supported_files(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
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
