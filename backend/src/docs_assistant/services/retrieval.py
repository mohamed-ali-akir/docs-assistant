"""Recherche hybride : vecteurs + plein texte, fusionnés par RRF."""

import re
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from docs_assistant.config import EMBEDDING_DIM
from docs_assistant.core.fusion import reciprocal_rank_fusion
from docs_assistant.providers.embeddings import Embedder
from docs_assistant.storage.models import Chunk
from docs_assistant.storage.search import keyword_search, vector_search


@dataclass(frozen=True)
class SearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    source: str
    page: int | None
    section: str | None
    content: str
    score: float
    vector_rank: int | None  # rang dans la recherche vectorielle (None : absent)
    keyword_rank: int | None  # rang dans la recherche plein texte (None : absent)

    @property
    def location(self) -> str:
        parts = [f"page {self.page}" if self.page else None, self.section]
        return ", ".join(p for p in parts if p) or "document entier"

    @property
    def filename(self) -> str:
        """Nom du fichier source, sans le chemin du serveur."""
        return PurePosixPath(self.source).name


def check_embedder(embedder: Embedder) -> None:
    if embedder.dim != EMBEDDING_DIM:
        raise ValueError(f"l'embedder produit {embedder.dim} dimensions, la base {EMBEDDING_DIM}")


class SearchMode(StrEnum):
    """Briques de la recherche ; la production utilise HYBRID, les autres servent à
    mesurer l'apport de chacune (`docs-assistant ablation`)."""

    VECTORS = "Vecteurs seuls"
    KEYWORDS_NO_IDF = "Mots seuls, sans IDF"
    KEYWORDS = "Mots seuls"
    HYBRID_NO_IDF = "Hybride sans IDF"
    HYBRID = "Hybride (production)"

    @property
    def uses_vectors(self) -> bool:
        return self in (SearchMode.VECTORS, SearchMode.HYBRID_NO_IDF, SearchMode.HYBRID)

    @property
    def uses_keywords(self) -> bool:
        return self is not SearchMode.VECTORS

    @property
    def idf(self) -> bool:
        return self in (SearchMode.KEYWORDS, SearchMode.HYBRID)


def search(
    session: Session,
    embedder: Embedder,
    query: str,
    k: int = 5,
    candidates: int = 30,
    mode: SearchMode = SearchMode.HYBRID,
) -> list[SearchHit]:
    """Les k passages les plus pertinents pour la question.

    Chaque méthode propose `candidates` passages ; RRF les fusionne. Un passage trouvé
    par les deux méthodes remonte : c'est le cas le plus fiable.
    """
    if k < 1 or candidates < k:
        raise ValueError("il faut 1 <= k <= candidates")
    if not re.search(r"\w", query):
        return []  # rien à chercher : la recherche vectorielle ne rendrait que du bruit
    by_vector: list[uuid.UUID] = []
    if mode.uses_vectors:
        check_embedder(embedder)
        by_vector = vector_search(session, embedder.embed([query])[0], candidates)
    by_keyword: list[uuid.UUID] = []
    if mode.uses_keywords:
        by_keyword = keyword_search(session, query, candidates, idf_weighting=mode.idf)
    fused = reciprocal_rank_fusion([by_vector, by_keyword])[:k]

    ids = [chunk_id for chunk_id, _ in fused]
    chunks = {
        c.id: c
        for c in session.scalars(
            select(Chunk).where(Chunk.id.in_(ids)).options(joinedload(Chunk.document))
        )
    }
    vector_ranks = {cid: i for i, cid in enumerate(by_vector, start=1)}
    keyword_ranks = {cid: i for i, cid in enumerate(by_keyword, start=1)}
    return [
        SearchHit(
            chunk_id=chunk.id,
            document_id=chunk.document_id,
            document_title=chunk.document.title,
            source=chunk.document.source,
            page=chunk.page,
            section=chunk.section,
            content=chunk.content,
            score=score,
            vector_rank=vector_ranks.get(cid),
            keyword_rank=keyword_ranks.get(cid),
        )
        for cid, score in fused
        if (chunk := chunks.get(cid)) is not None
    ]
