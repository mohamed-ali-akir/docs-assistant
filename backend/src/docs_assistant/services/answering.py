"""Réponse à une question : recherche, prompt, génération en flux, vérification des citations.

La recherche (qui a besoin de la base) se fait d'abord ; la génération en flux ensuite,
sans session ouverte, pour que la connexion ne reste pas prise pendant que le modèle écrit.
"""

import logging
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from docs_assistant.core.answer_checks import (
    AnswerWarning,
    mask_contacts,
    review_answer,
    stream_cut,
)
from docs_assistant.core.citations import check_answer, contains_not_found
from docs_assistant.core.prompt import (
    NOT_FOUND,
    Passage,
    blocked_message,
    build_messages,
    looks_french,
    refusal_message,
)
from docs_assistant.providers.embeddings import Embedder
from docs_assistant.providers.llm import LLM, LLMBlockedError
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
    warnings: list[AnswerWarning] = field(default_factory=list)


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


def generate(
    question: str, hits: list[SearchHit], llm: LLM, trusted_domains: Sequence[str] = ()
) -> Iterator[Event]:
    """Flux d'événements : des Token pendant l'écriture, puis un Done vérifié.

    Contrat avec le client : le texte de Done fait foi et remplace le texte reçu en flux
    (citations inventées retirées, ou refus si la réponse n'est pas ancrée dans les sources).
    Un contact absent des sources est masqué dès le flux : le texte n'est envoyé que coupé
    entre deux mots, pour qu'une adresse parte entière, donc reconnue.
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
    sources = [p.content for p in passages]
    placeholder = "[contact retiré]" if looks_french(question) else "[contact removed]"

    def masked(text: str) -> str:
        return mask_contacts(text, sources, trusted_domains, placeholder)[0]

    full, shown = "", ""
    try:
        for piece in llm.stream(build_messages(question, passages)):
            full += piece
            if contains_not_found(full):
                break  # refus : plus rien ne part vers l'écran
            ready = masked(full[: stream_cut(full, len(full) - _HOLDBACK)])
            if len(ready) > len(shown) and ready.startswith(shown):
                yield Token(ready[len(shown) :])
                shown = ready
    except LLMBlockedError as exc:
        logging.getLogger(__name__).warning(
            "requête ou sortie bloquée par le pare-feu amont (reason=%s, request_id=%s)",
            exc.reason,
            exc.request_id or "-",
        )
        blocked = blocked_message(question)
        if not shown:
            yield Token(blocked)
        yield Done(
            answer=blocked,
            citations=[],
            refused=True,
            warnings=[AnswerWarning("blocked", exc.reason)],
        )
        return

    checked = check_answer(full, len(passages))
    if checked.refused:
        if not shown:
            yield Token(refusal)
        yield Done(answer=refusal, citations=[], refused=True)
        return
    if len(rest := masked(full)) > len(shown) and rest.startswith(shown):
        yield Token(rest[len(shown) :])
    cited = {n: passages[n - 1].content for n in checked.cited}
    text, warnings = review_answer(checked.text, cited, sources, trusted_domains, placeholder)
    citations = [_citation(n, hits[n - 1]) for n in checked.cited]
    yield Done(answer=text, citations=citations, refused=False, warnings=warnings)
