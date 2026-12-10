"""Application FastAPI : santé, disponibilité, chat en flux (SSE), documents et passages."""

import hmac
import importlib.metadata
import json
import logging
import re
import tempfile
import threading
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from docs_assistant.api.guards import (
    BodySizeLimit,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    TrustedOriginForWrites,
)
from docs_assistant.config import Settings, get_settings
from docs_assistant.core.parsing import SUPPORTED_SUFFIXES, DocumentTooLargeError
from docs_assistant.providers.embeddings import EmbeddingError
from docs_assistant.providers.factory import get_embedder, get_llm
from docs_assistant.providers.llm import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    reset_request_id,
    set_request_id,
)
from docs_assistant.providers.ollama import ollama_status
from docs_assistant.services.answering import Done, Event, Token, generate, retrieve
from docs_assistant.services.ingestion import (
    EmptyDocumentError,
    Outcome,
    delete_document,
    ingest_file,
    sha256,
)
from docs_assistant.storage.db import database_status, get_session, session_factory
from docs_assistant.storage.models import Chunk, Document

SessionDep = Annotated[Session, Depends(get_session)]
logger = logging.getLogger(__name__)

# Message montré à l'utilisateur quand Ollama ne répond pas ; le détail va dans les journaux.
UNAVAILABLE = "Le service est momentanément saturé ou indisponible. Réessayez dans une minute."


def _constant_time_bearer_ok(authorization: str | None, expected_secret: str) -> bool:
    if not expected_secret:
        return True
    if not authorization:
        return False
    expected = f"Bearer {expected_secret}"
    return hmac.compare_digest(authorization.encode("utf-8"), expected.encode("utf-8"))


class Health(BaseModel):
    status: str
    database: str
    llm: str


class Readiness(BaseModel):
    status: str
    database: str
    embeddings: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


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


class ChunkOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    content: str
    page: int | None
    section: str | None
    document: DocumentOut


class UploadResult(BaseModel):
    filename: str
    outcome: Outcome
    chunks: int


class DeleteResult(BaseModel):
    id: uuid.UUID
    title: str
    deleted: bool


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _event_stream(
    events: Iterator[Event],
    request_id: str,
    release: threading.BoundedSemaphore | None = None,
) -> Iterator[str]:
    try:
        while True:
            # ContextVar posé et restauré dans le même thread (jamais à travers un yield,
            # car Starlette itère les générateurs synchrones dans un pool de threads).
            token = set_request_id(request_id)
            try:
                event = next(events)
            except StopIteration:
                break
            finally:
                reset_request_id(token)
            if isinstance(event, Token):
                yield _sse("token", {"text": event.text})
            elif isinstance(event, Done):
                yield _sse("done", asdict(event))
    except LLMAuthError:
        logger.exception("authentification refusée par le fournisseur LLM")
        yield _sse("error", {"message": "Erreur de configuration du service de réponse."})
    except LLMRateLimitError:
        logger.warning("limite de débit atteinte côté fournisseur LLM")
        yield _sse(
            "error",
            {"message": "Trop de requêtes en cours. Réessayez dans quelques instants."},
        )
    except LLMError:
        logger.exception("le modèle de génération ne répond pas")
        yield _sse("error", {"message": "Le service de réponse est saturé ou indisponible."})
    except Exception:
        # La réponse HTTP est déjà partie (200) : on ne peut plus que prévenir le client.
        logger.exception("échec pendant la génération")
        yield _sse("error", {"message": "Erreur interne pendant la génération."})
    finally:
        if release is not None:
            release.release()


def _safe_filename(name: str) -> str:
    base = Path(name).name  # retire tout chemin envoyé par le client
    cleaned = re.sub(r"[^\w.\- ]", "_", base).strip(" .")
    return cleaned[:150] or "document"


def _app_version() -> str:
    try:
        return importlib.metadata.version("docs-assistant")
    except importlib.metadata.PackageNotFoundError:
        return "0.2.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fabrique l'application FastAPI durcie (docs désactivés en production)."""
    cfg_override = settings

    def current_settings() -> Settings:
        return cfg_override if cfg_override is not None else get_settings()

    initial = current_settings()
    is_prod = initial.env == "production"

    application = FastAPI(
        title="DocsAssistant",
        version=_app_version(),
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    rate_limiter = SlidingWindowRateLimiter(
        max_per_minute=lambda: current_settings().rate_limit_per_minute
    )
    chat_semaphore = threading.BoundedSemaphore(max(1, initial.max_concurrent_chats))
    application.state.rate_limiter = rate_limiter

    # Ordre LIFO : CORSMiddleware le plus externe, puis SecurityHeaders (ajoute X-Request-ID,
    # en-têtes OWASP et 429 sur toutes les réponses, y compris 403 et 413).
    application.add_middleware(
        BodySizeLimit, max_bytes=lambda: (current_settings().max_upload_mb + 1) * 1024 * 1024
    )
    application.add_middleware(
        TrustedOriginForWrites, allowed=lambda: current_settings().cors_origins
    )
    application.add_middleware(
        SecurityHeadersMiddleware,
        rate_limiter=rate_limiter,
        trusted_proxies=lambda: current_settings().trusted_proxies,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=initial.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    def verify_api_key(authorization: Annotated[str | None, Header()] = None) -> None:
        secret = current_settings().api_key.get_secret_value().strip()
        if not _constant_time_bearer_ok(authorization, secret):
            raise HTTPException(
                status_code=401,
                detail="Clé API manquante ou invalide",
                headers={"WWW-Authenticate": "Bearer"},
            )

    def verify_admin_key(authorization: Annotated[str | None, Header()] = None) -> None:
        secret = current_settings().effective_admin_key()
        if not _constant_time_bearer_ok(authorization, secret):
            raise HTTPException(
                status_code=401,
                detail="Clé administrateur manquante ou invalide",
                headers={"WWW-Authenticate": "Bearer"},
            )

    @application.get("/health")
    def health() -> Health:
        cfg = current_settings()
        database = database_status()
        llm = "ok (fake)" if cfg.provider == "fake" else ollama_status(cfg)
        status = "ok" if database == "ok" and llm.startswith("ok") else "degraded"
        return Health(status=status, database=database, llm=llm)

    @application.get("/ready", response_model=Readiness)
    def ready() -> JSONResponse:
        """Sonde de disponibilité réelle (base + calcul d'un embedding de test)."""
        database = database_status()
        embeddings = "ok"
        try:
            get_embedder().embed(["ping"])
        except Exception as exc:
            logger.warning("sonde /ready embeddings en échec : %s", type(exc).__name__)
            embeddings = f"erreur : {type(exc).__name__}"
        ok = database == "ok" and embeddings == "ok"
        payload = Readiness(
            status="ready" if ok else "not_ready",
            database=database,
            embeddings=embeddings,
        )
        return JSONResponse(payload.model_dump(), status_code=200 if ok else 503)

    @application.post("/chat", dependencies=[Depends(verify_api_key)])
    def chat(request: ChatRequest, http_request: Request) -> StreamingResponse:
        """Répond en flux SSE : `token`, puis `done` (réponse vérifiée + citations)."""
        question = request.question.strip()
        if not question:
            raise HTTPException(422, "question vide")
        if not chat_semaphore.acquire(blocking=False):
            raise HTTPException(
                status_code=503,
                detail=UNAVAILABLE,
                headers={"Retry-After": "5"},
            )
        # La recherche se fait ici, avant le flux : la session est fermée pendant la génération.
        try:
            with session_factory()() as session:
                hits = retrieve(session, get_embedder(), question)
        except EmbeddingError as exc:
            chat_semaphore.release()
            logger.exception("recherche impossible")
            raise HTTPException(503, UNAVAILABLE) from exc
        except Exception:
            chat_semaphore.release()
            raise
        req_id = str(getattr(http_request.state, "request_id", ""))
        return StreamingResponse(
            _event_stream(
                generate(question, hits, get_llm(), current_settings().trusted_domains),
                request_id=req_id,
                release=chat_semaphore,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @application.get("/documents", dependencies=[Depends(verify_api_key)])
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

    @application.get("/documents/{document_id}/file", dependencies=[Depends(verify_api_key)])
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

    @application.delete("/documents/{document_id}", dependencies=[Depends(verify_admin_key)])
    def remove_document(document_id: uuid.UUID, session: SessionDep) -> DeleteResult:
        """Efface un document, ses passages et son fichier déposé."""
        deleted = delete_document(session, document_id, current_settings().upload_dir)
        if deleted is None:
            raise HTTPException(404, "document inconnu")
        if deleted.leftover_file is not None:
            logger.warning("fichier déposé non supprimé : %s", deleted.leftover_file.name)
        return DeleteResult(id=document_id, title=deleted.title, deleted=True)

    @application.get("/chunks/{chunk_id}", dependencies=[Depends(verify_api_key)])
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

    @application.post("/documents", status_code=201, dependencies=[Depends(verify_admin_key)])
    def upload_document(file: UploadFile, request: Request, session: SessionDep) -> UploadResult:
        cfg = current_settings()
        # Le corps est déjà borné par BodySizeLimit ; ce refus évite de parser un envoi annoncé
        # trop gros.
        raw_cl = request.headers.get("content-length")
        if raw_cl is not None:
            try:
                announced = int(raw_cl)
            except ValueError as exc:
                raise HTTPException(400, "en-tête Content-Length invalide") from exc
            if announced > (cfg.max_upload_mb + 1) * 1024 * 1024:
                raise HTTPException(413, f"fichier trop gros (max {cfg.max_upload_mb} Mo)")
        filename = _safe_filename(file.filename or "")
        if Path(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
            raise HTTPException(415, f"formats acceptés : {', '.join(SUPPORTED_SUFFIXES)}")
        data = file.file.read(cfg.max_upload_mb * 1024 * 1024 + 1)
        if len(data) > cfg.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"fichier trop gros (max {cfg.max_upload_mb} Mo)")
        if not data:
            raise HTTPException(422, "fichier vide")

        # Rangé sous son empreinte : renvoyer le même fichier ne crée pas de doublon.
        folder = cfg.upload_dir / sha256(data)[:16]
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

    return application


app = create_app()
