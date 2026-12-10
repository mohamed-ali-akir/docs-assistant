"""Banc d'évaluation : passe chaque question du jeu de référence dans le vrai pipeline.

Même chemin que l'API : recherche hybride, puis génération et vérification des citations
sur les ANSWER_K premiers passages. Les métriques sont calculées par `core.evaluation`.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from docs_assistant.core.evaluation import (
    Case,
    CaseResult,
    Metrics,
    compute_metrics,
    parse_reference,
)
from docs_assistant.providers.embeddings import Embedder
from docs_assistant.providers.llm import LLM
from docs_assistant.services.answering import ANSWER_K, Done, generate
from docs_assistant.services.retrieval import SearchMode, search


@dataclass(frozen=True)
class EvalRun:
    metrics: Metrics
    results: list[CaseResult]
    seconds: float


def load_reference(path: Path) -> list[Case]:
    return parse_reference(path.read_text(encoding="utf-8"))


def run_case(
    session: Session,
    embedder: Embedder,
    llm: LLM | None,
    case: Case,
    k: int,
    mode: SearchMode = SearchMode.HYBRID,
) -> CaseResult:
    """Une question : passages trouvés, puis réponse vérifiée si un LLM est fourni."""
    start = time.perf_counter()
    wanted = max(k, ANSWER_K)
    hits = search(session, embedder, case.question, k=wanted, candidates=max(30, wanted), mode=mode)
    retrieved = tuple(hit.filename for hit in hits)
    if llm is None:
        return CaseResult(case, retrieved, seconds=time.perf_counter() - start)
    done = None
    for event in generate(case.question, hits[:ANSWER_K], llm):
        if isinstance(event, Done):
            done = event
    if done is None:
        raise RuntimeError("la génération s'est arrêtée sans réponse finale")
    return CaseResult(
        case,
        retrieved,
        answer=done.answer,
        refused=done.refused,
        cited=tuple(c.filename for c in done.citations),
        seconds=time.perf_counter() - start,
    )


def evaluate(
    session: Session,
    embedder: Embedder,
    llm: LLM | None,
    cases: Sequence[Case],
    k: int = 5,
    on_result: Callable[[int, CaseResult], None] | None = None,
    mode: SearchMode = SearchMode.HYBRID,
) -> EvalRun:
    """Évalue toutes les questions ; `llm=None` mesure la recherche seule."""
    if k < 1:
        raise ValueError("k doit être >= 1")
    start = time.perf_counter()
    results = []
    for i, case in enumerate(cases, start=1):
        result = run_case(session, embedder, llm, case, k, mode)
        results.append(result)
        if on_result is not None:
            on_result(i, result)
    return EvalRun(compute_metrics(results, k), results, time.perf_counter() - start)
