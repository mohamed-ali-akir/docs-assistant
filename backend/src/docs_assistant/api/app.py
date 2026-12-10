"""Application FastAPI : santé, chat en flux (SSE), documents et passages."""

import json
import logging
import re
import tempfile
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docs_assistant.api.guards import BodySizeLimit, TrustedOriginForWrites
from docs_assistant.config import get_settings
from docs_assistant.core.parsing import SUPPORTED_SUFFIXES, DocumentTooLargeError
from docs_assistant.providers.embeddings import EmbeddingError
from docs_assistant.providers.factory import get_embedder, get_llm
from docs_assistant.providers.llm import LLMError
from docs_assistant.providers.ollama import ollama_status
from docs_assistant.services.answering import Done, Event, Token, generate, retrieve
from docs_assistant.services.ingestion import EmptyDocumentError, Outcome, ingest_file, sha256
from docs_assistant.storage.db import database_status, get_session, session_factory
from docs_assistant.storage.models import Chunk, Document

app = FastAPI(title="DocsAssistant", version="0.1.0")
# Marge d'un Mo au-dessus de la taille d'un fichier : enveloppe multipart et en-têtes.
app.add_middleware(
    BodySizeLimit, max_bytes=lambda: (get_settings().max_upload_mb + 1) * 1024 * 1024
)
app.add_middleware(TrustedOriginForWrites, allowed=lambda: get_settings().cors_origins)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

SessionDep = Annotated[Session, Depends(get_session)]
logger = logging.getLogger(__name__)

# Message montré à l'utilisateur quand Ollama ne répond pas ; le détail va dans les journaux.
UNAVAILABLE = "Le service est momentanément saturé ou indisponible. Réessayez dans une minute."


class Health(BaseModel):
    status: str
    database: str
    llm: str


@app.get("/health")
def health() -> Health:
    database = database_status()
    llm = "ok (fake)" if get_settings().provider == "fake" else ollama_status()
    status = "ok" if database == "ok" and llm.startswith("ok") else "degraded"
    return Health(status=status, database=database, llm=llm)


# --- Chat ---------------------------------------------------------------------------------


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _event_stream(events: Iterator[Event]) -> Iterator[str]:
    try:
        for event in events:
            if isinstance(event, Token):
                yield _sse("token", {"text": event.text})
            elif isinstance(event, Done):
                yield _sse("done", asdict(event))
    except LLMError:
        logger.exception("le modèle de génération ne répond pas")
        yield _sse("error", {"message": "Le service de réponse est saturé ou indisponible."})
    except Exception:
        # La réponse HTTP est déjà partie (200) : on ne peut plus que prévenir le client.
        logger.exception("échec pendant la génération")
        yield _sse("error", {"message": "Erreur interne pendant la génération."})


@app.post("/chat")
def chat(request: ChatRequest) -> StreamingResponse:
    """Répond en flux SSE : des événements `token`, puis `done` (réponse vérifiée + citations)."""
    question = request.question.strip()
    if not question:
        raise HTTPException(422, "question vide")
    # La recherche se fait ici, avant le flux : la session est fermée pendant la génération.
    try:
        with session_factory()() as session:
            hits = retrieve(session, get_embedder(), question)
    except EmbeddingError as exc:
        logger.exception("recherche impossible")
        raise HTTPException(503, UNAVAILABLE) from exc
    return StreamingResponse(
        _event_stream(generate(question, hits, get_llm(), get_settings().trusted_domains)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Documents ----------------------------------------------------------------------------


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    fmt: str
    chunk_count: int
    size_bytes: int
    updated_at: datetime


class DocumentPage(BaseModel):
    total: int
    items: list[DocumentOut]


@app.get("/documents")
def list_documents(
    session: SessionDep,
    q: str = "",
    limit: int = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000_000)] = 0,
) -> DocumentPage:
    limit = max(1, min(limit, 200))
    chunk_count = (
        select(func.count(Chunk.id)).where(Chunk.document_id == Document.id).scalar_subquery()
    )
    query = select(Document, chunk_count.label("chunk_count"))
    total_query = select(func.count(Document.id))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        condition = Document.title.ilike(f"%{escaped}%", escape="\\")
        query, total_query = query.where(condition), total_query.where(condition)
    rows = session.execute(query.order_by(Document.title).limit(limit).offset(offset)).all()
    return DocumentPage(
        total=session.scalar(total_query) or 0,
        items=[
            DocumentOut(
                id=doc.id,
                title=doc.title,
                filename=Path(doc.source).name,
                fmt=doc.fmt,
                chunk_count=count,
                size_bytes=doc.size_bytes,
                updated_at=doc.updated_at,
            )
            for doc, count in rows
        ],
    )


@app.get("/documents/{document_id}/file")
def document_file(document_id: uuid.UUID, session: SessionDep) -> FileResponse:
    """Le fichier d'origine, pour l'ouvrir depuis une citation."""
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "document inconnu")
    path = Path(doc.source)
    if not path.is_file():
        raise HTTPException(410, "le fichier d'origine n'est plus disponible")
    # Un document envoyé peut contenir du HTML ou du script : on ne le laisse jamais
    # s'exécuter sur l'origine de l'API (HTML servi en texte, page en bac à sable).
    is_html = path.suffix.lower() in (".html", ".htm")
    return FileResponse(
        path,
        filename=path.name,
        media_type="text/plain; charset=utf-8" if is_html else None,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


class ChunkOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    content: str
    page: int | None
    section: str | None
    document: DocumentOut


@app.get("/chunks/{chunk_id}")
def get_chunk(chunk_id: uuid.UUID, session: SessionDep) -> ChunkOut:
    chunk = session.get(Chunk, chunk_id)
    if chunk is None:
        raise HTTPException(404, "passage inconnu")
    doc = chunk.document
    return ChunkOut(
        id=chunk.id,
        ordinal=chunk.ordinal,
        content=chunk.content,
        page=chunk.page,
        section=chunk.section,
        document=DocumentOut(
            id=doc.id,
            title=doc.title,
            filename=Path(doc.source).name,
            fmt=doc.fmt,
            chunk_count=session.scalar(
                select(func.count(Chunk.id)).where(Chunk.document_id == doc.id)
            )
            or 0,
            size_bytes=doc.size_bytes,
            updated_at=doc.updated_at,
        ),
    )


class UploadResult(BaseModel):
    filename: str
    outcome: Outcome
    chunks: int


def _safe_filename(name: str) -> str:
    base = Path(name).name  # retire tout chemin envoyé par le client
    cleaned = re.sub(r"[^\w.\- ]", "_", base).strip(" .")
    return cleaned[:150] or "document"


@app.post("/documents", status_code=201)
def upload_document(file: UploadFile, request: Request, session: SessionDep) -> UploadResult:
    settings = get_settings()
    # Le corps est déjà borné par BodySizeLimit ; ce refus évite de parser un envoi annoncé
    # trop gros.
    announced = int(request.headers.get("content-length") or 0)
    if announced > (settings.max_upload_mb + 1) * 1024 * 1024:
        raise HTTPException(413, f"fichier trop gros (max {settings.max_upload_mb} Mo)")
    filename = _safe_filename(file.filename or "")
    if Path(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(415, f"formats acceptés : {', '.join(SUPPORTED_SUFFIXES)}")
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"fichier trop gros (max {settings.max_upload_mb} Mo)")
    if not data:
        raise HTTPException(422, "fichier vide")

    # Rangé sous son empreinte : renvoyer le même fichier ne crée pas de doublon.
    folder = settings.upload_dir / sha256(data)[:16]
    target = folder / filename
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp) / filename
        staged.write_bytes(data)
        try:
            outcome, chunks = ingest_file(session, staged, target.as_posix(), get_embedder())
        except EmbeddingError as exc:
            session.rollback()
            logger.exception("indexation impossible")
            raise HTTPException(503, UNAVAILABLE) from exc
        except DocumentTooLargeError as exc:
            session.rollback()
            raise HTTPException(413, f"document trop volumineux : {exc}") from exc
        except EmptyDocumentError as exc:
            session.rollback()
            raise HTTPException(422, f"{exc} (PDF scanné ou fichier vide ?)") from exc
        except Exception as exc:
            session.rollback()
            raise HTTPException(422, f"fichier illisible : {type(exc).__name__}") from exc
        written = outcome in (Outcome.ADDED, Outcome.UPDATED)
        if written:
            folder.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        try:
            session.commit()
        except Exception:
            if written:
                target.unlink(missing_ok=True)  # pas de fichier orphelin sans document
            raise
    return UploadResult(filename=filename, outcome=outcome, chunks=chunks)
