"""Requêtes de recherche : par similarité de vecteurs et en plein texte."""

import uuid

from sqlalchemy import Float, case, cast, func, literal, select, text
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from docs_assistant.core.lexical import idf
from docs_assistant.storage.models import Chunk


def vector_search(session: Session, query_vector: list[float], limit: int) -> list[uuid.UUID]:
    """Passages les plus proches du vecteur (distance cosinus, index HNSW)."""
    distance = Chunk.embedding.cosine_distance(query_vector)
    stmt = select(Chunk.id).where(Chunk.embedding.is_not(None)).order_by(distance).limit(limit)
    return list(session.scalars(stmt))


def _quote_lexeme(lexeme: str) -> str:
    escaped = lexeme.replace("\\", "\\\\").replace("'", "''")
    return f"'{escaped}'"


# Chaque lexème coûte un comptage sur toute la table : une question de 1 000 caractères en
# donnerait près de 200. Au-delà de 32 mots distincts, les suivants n'apportent presque rien.
MAX_QUERY_LEXEMES = 32


def query_lexemes(session: Session, query: str) -> list[str]:
    """Lexèmes distincts de la question, racinisés par Postgres (« expenses » -> « expens »),
    dans l'ordre de leur première apparition (un tsvector les range par ordre alphabétique)."""
    lexemes = session.scalars(
        text(
            "SELECT lexeme FROM unnest(to_tsvector('english', :query))"
            " ORDER BY positions[1] LIMIT :limit"
        ),
        {"query": query, "limit": MAX_QUERY_LEXEMES},
    ).all()
    return list(lexemes)


def keyword_search(
    session: Session, query: str, limit: int, idf_weighting: bool = True
) -> list[uuid.UUID]:
    """Passages qui contiennent les mots de la question, classés par la somme des IDF
    des mots trouvés, puis par ts_rank_cd à égalité.

    Les mots sont combinés en OU : une question en langage naturel contient rarement
    tous ses mots dans un même passage. L'IDF (voir core/lexical.py) fait passer le
    passage qui contient le mot rare devant ceux qui répètent les mots courants.
    `idf_weighting=False` classe par ts_rank_cd seul : c'est le point de comparaison
    de l'ablation (`docs-assistant ablation`).
    """
    lexemes = query_lexemes(session, query)
    if not lexemes:
        return []
    or_query = cast(" | ".join(_quote_lexeme(lex) for lex in lexemes), TSQUERY)
    rank = func.ts_rank_cd(Chunk.search_vector, or_query)
    stmt = select(Chunk.id).where(Chunk.search_vector.op("@@")(or_query)).limit(limit)
    if not idf_weighting:
        return list(session.scalars(stmt.order_by(rank.desc(), Chunk.id)))
    # Chaque lexème est cité ('...') puis converti tel quel en tsquery : pas de seconde
    # racinisation, et les caractères spéciaux d'un lexème (& d'une URL) restent du texte.
    matches = [Chunk.search_vector.op("@@")(cast(_quote_lexeme(lex), TSQUERY)) for lex in lexemes]
    # Fréquence de chaque lexème en une seule passe sur la table. À des millions de
    # passages, on lirait plutôt une table de statistiques tenue à jour (ts_stat).
    total, *frequencies = session.execute(
        select(func.count(), *(func.count().filter(match) for match in matches))
    ).one()
    score = sum(
        (
            case((match, literal(idf(total, df), Float)), else_=literal(0.0, Float))
            for match, df in zip(matches, frequencies, strict=True)
        ),
        start=literal(0.0, Float),
    )
    return list(session.scalars(stmt.order_by(score.desc(), rank.desc(), Chunk.id)))
