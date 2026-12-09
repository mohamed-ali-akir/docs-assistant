"""Réponse à une question : recherche, prompt, génération en flux, vérification des citations.

La recherche (qui a besoin de la base) se fait d'abord ; la génération en flux ensuite,
sans session ouverte, pour que la connexion ne reste pas prise pendant que le modèle écrit.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

from sqlalchemy.orm import Session

from docs_assistant.core.citations import check_answer, contains_not_found
from docs_assistant.core.prompt import NOT_FOUND, Passage, build_messages, refusal_message
from docs_assistant.providers.embeddings import Embedder
from docs_assistant.providers.llm import LLM
from docs_assistant.services.retrieval import SearchHit, search


@dataclass(frozen=True)
class Citation:
    n: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    filename: str
    page: int | None
    section: str | None
    location: str
    excerpt: str


@dataclass(frozen=True)
class Token:
    text: str


@dataclass(frozen=True)
class Done:
    answer: str
    citations: list[Citation]
    refused: bool


Event = Token | Done


# Nombre de passages donnés au modèle : assez pour une réponse qui croise deux sections,
# assez peu pour que le contexte reste court pour un modèle 7B.
ANSWER_K = 6


def retrieve(
    session: Session, embedder: Embedder, question: str, k: int = ANSWER_K
) -> list[SearchHit]:
    return search(session, embedder, question, k=k)


def _citation(n: int, hit: SearchHit) -> Citation:
    return Citation(
        n=n,
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        document_title=hit.document_title,
        filename=hit.filename,
        page=hit.page,
        section=hit.section,
        location=hit.location,
        excerpt=hit.content,
    )


# Les derniers caractères reçus ne sont envoyés qu'avec ce retard : assez pour qu'un
# « **NOT_FOUND** » soit reconnu en entier avant que son début ne parte vers l'écran.
_HOLDBACK = len(NOT_FOUND) + 6


def generate(question: str, hits: list[SearchHit], llm: LLM) -> Iterator[Event]:
    """Flux d'événements : des Token pendant l'écriture, puis un Done vérifié.

    Contrat avec le client : le texte de Done fait foi et remplace le texte reçu en flux
    (citations inventées retirées, ou refus si la réponse n'est pas ancrée dans les sources).
    """
    refusal = refusal_message(question)
    if not hits:
        yield Token(refusal)
        yield Done(answer=refusal, citations=[], refused=True)
        return

    passages = [
        Passage(n=i, document_title=h.document_title, location=h.location, content=h.content)
        for i, h in enumerate(hits, start=1)
    ]
    full, sent = "", 0
    for piece in llm.stream(build_messages(question, passages)):
        full += piece
        if contains_not_found(full):
            break  # refus : plus rien ne part vers l'écran
        if len(full) - sent > _HOLDBACK:
            yield Token(full[sent : len(full) - _HOLDBACK])
            sent = len(full) - _HOLDBACK

    checked = check_answer(full, len(passages))
    if checked.refused:
        if sent == 0:
            yield Token(refusal)
        yield Done(answer=refusal, citations=[], refused=True)
        return
    if sent < len(full):
        yield Token(full[sent:])
    citations = [_citation(n, hits[n - 1]) for n in checked.cited]
    yield Done(answer=checked.text, citations=citations, refused=False)
