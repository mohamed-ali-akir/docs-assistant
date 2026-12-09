"""Requêtes de recherche : par similarité de vecteurs et en plein texte."""

import uuid

from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from docs_assistant.storage.models import Chunk


def vector_search(session: Session, query_vector: list[float], limit: int) -> list[uuid.UUID]:
    """Passages les plus proches du vecteur (distance cosinus, index HNSW)."""
    distance = Chunk.embedding.cosine_distance(query_vector)
    stmt = select(Chunk.id).where(Chunk.embedding.is_not(None)).order_by(distance).limit(limit)
    return list(session.scalars(stmt))


def _quote_lexeme(lexeme: str) -> str:
    escaped = lexeme.replace("\\", "\\\\").replace("'", "''")
    return f"'{escaped}'"


def keyword_search(session: Session, query: str, limit: int) -> list[uuid.UUID]:
    """Passages qui contiennent les mots de la question, classés par ts_rank_cd.

    Les mots sont combinés en OU : une question en langage naturel contient rarement
    tous ses mots dans un même passage.
    """
    # Lexèmes de la question, racinisés une fois par Postgres (« expenses » -> « expens »).
    lexemes = session.scalars(
        select(func.unnest(func.tsvector_to_array(func.to_tsvector("english", query))))
    ).all()
    if not lexemes:
        return []
    # Chaque lexème est cité ('...') puis converti tel quel en tsquery : pas de seconde
    # racinisation, et les caractères spéciaux d'un lexème (& d'une URL) restent du texte.
    or_text = " | ".join(_quote_lexeme(lex) for lex in lexemes)
    or_query = cast(or_text, TSQUERY)
    rank = func.ts_rank_cd(Chunk.search_vector, or_query)
    stmt = (
        select(Chunk.id)
        .where(Chunk.search_vector.op("@@")(or_query))
        .order_by(rank.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))
