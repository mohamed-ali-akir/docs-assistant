"""Ligne de commande : docs-assistant --help."""

import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from sqlalchemy.exc import OperationalError

from docs_assistant.config import get_settings
from docs_assistant.core.evaluation import (
    AblationRow,
    CaseResult,
    failures,
    render_ablation,
    render_report,
)
from docs_assistant.providers.embeddings import EmbeddingError
from docs_assistant.providers.factory import get_embedder, get_llm
from docs_assistant.providers.llm import LLMError
from docs_assistant.services.evaluation import evaluate, load_reference
from docs_assistant.services.ingestion import delete_document, ingest_folder
from docs_assistant.services.retrieval import SearchMode
from docs_assistant.services.retrieval import search as hybrid_search
from docs_assistant.storage.db import session_factory

_BACKEND = Path(__file__).resolve().parents[2]
DEFAULT_REFERENCE = _BACKEND / "eval" / "jeu_reference.jsonl"
DEFAULT_REPORT = _BACKEND.parent / "eval" / "rapport.md"
DEFAULT_ABLATION = _BACKEND.parent / "eval" / "ablation.md"


def _git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_BACKEND.parent,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
        return out.strip() or "inconnu"
    except (OSError, subprocess.SubprocessError):
        return "inconnu"


app = typer.Typer(
    no_args_is_help=True, help="DocsAssistant : RAG sur les documents d'une entreprise."
)


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Lance l'API sur http://<host>:<port>."""
    uvicorn.run("docs_assistant.api.app:app", host=host, port=port, reload=reload)


@app.callback()
def main() -> None:
    """Point d'entrée commun aux sous-commandes."""


@app.command()
def ingest(folder: Path) -> None:
    """Indexe tous les documents d'un dossier (PDF, DOCX, Markdown, HTML, TXT)."""
    if not folder.is_dir():
        raise typer.BadParameter(f"{folder} n'est pas un dossier")
    try:
        with session_factory()() as session:
            report = ingest_folder(session, folder, get_embedder())
    except EmbeddingError as exc:
        print(f"Modèle d'embedding injoignable, ingestion arrêtée : {exc}")
        raise typer.Exit(1) from exc
    counts = ", ".join(f"{k.value} {v}" for k, v in report.counts.items())
    print(f"Documents : {counts}")
    print(f"Passages écrits : {report.chunks_written}")
    for error in report.errors:
        print(f"  échec : {error}")
    if report.errors:
        raise typer.Exit(1)


@app.command()
def delete(document_id: uuid.UUID) -> None:
    """Efface un document et ses passages (identifiant visible dans GET /documents)."""
    with session_factory()() as session:
        deleted = delete_document(session, document_id, get_settings().upload_dir)
    if deleted is None:
        print(f"Aucun document {document_id}")
        raise typer.Exit(1)
    print(f"Document effacé : {deleted.title}")
    if deleted.leftover_file is not None:
        print(f"Fichier resté sur le disque, à effacer à la main : {deleted.leftover_file}")


@app.command()
def search(query: str, k: int = 5) -> None:
    """Affiche les k passages les plus pertinents pour une question (recherche hybride)."""
    try:
        with session_factory()() as session:
            hits = hybrid_search(session, get_embedder(), query, k=k)
    except (EmbeddingError, ValueError) as exc:
        print(f"Recherche impossible : {exc}")
        raise typer.Exit(1) from exc
    for i, hit in enumerate(hits, start=1):
        ranks = f"vecteur #{hit.vector_rank or '-'}, mots #{hit.keyword_rank or '-'}"
        print(f"{i}. {hit.document_title} ({hit.location}) score {hit.score:.4f} [{ranks}]")
        print(f"   {hit.content[:160]}")


@app.command(name="eval")
def eval_command(
    k: Annotated[int, typer.Option(help="Nombre de passages pour hit@k et MRR@k.")] = 5,
    retrieval_only: Annotated[
        bool, typer.Option(help="Mesure la recherche seule, sans appeler le LLM.")
    ] = False,
    report: Annotated[Path, typer.Option(help="Chemin du rapport Markdown.")] = DEFAULT_REPORT,
    reference: Annotated[Path, typer.Option(help="Jeu de référence JSONL.")] = DEFAULT_REFERENCE,
) -> None:
    """Évalue le système sur le jeu de référence et écrit un rapport Markdown.

    Code de sortie 1 si un seuil de « terminé » n'est pas atteint.
    """
    if k < 1:
        raise typer.BadParameter("k doit être >= 1")
    try:
        cases = load_reference(reference)
    except (OSError, ValueError) as exc:
        print(f"Jeu de référence illisible ({reference}) : {exc}")
        raise typer.Exit(1) from exc

    def progress(i: int, result: CaseResult) -> None:
        status = "échec" if failures(result, k) else "ok"
        print(f"[{i}/{len(cases)}] {status} ({result.seconds:.1f} s) {result.case.question}")

    try:
        with session_factory()() as session:
            run = evaluate(
                session,
                get_embedder(),
                None if retrieval_only else get_llm(),
                cases,
                k=k,
                on_result=progress,
            )
    except (EmbeddingError, LLMError, OperationalError) as exc:
        print(f"Évaluation impossible : {exc}")
        raise typer.Exit(1) from exc

    settings = get_settings()
    commit = _git_commit()
    context = [
        ("Date", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Commit", commit),
        ("Mode", "recherche seule" if retrieval_only else "recherche et réponse"),
        ("Fournisseur", settings.provider),
        ("Embeddings", settings.embedding_model),
        ("LLM", "-" if retrieval_only else settings.llm_model),
        ("Jeu de référence", reference.name),
        ("Durée", f"{run.seconds:.0f} s"),
    ]
    report.parent.mkdir(parents=True, exist_ok=True)
    text = render_report(run.metrics, run.results, context)
    report.write_text(text, encoding="utf-8", newline="\n")  # même fichier sous Windows
    m = run.metrics
    for label, value in [
        (f"hit@{k}", m.hit_at_k),
        (f"MRR@{k}", m.mrr),
        ("précision des citations", m.citation_precision),
        ("rappel des faits", m.fact_recall),
        ("refus correct", m.correct_refusal_rate),
        ("faux refus", m.false_refusal_rate),
    ]:
        print(f"{label} : {'n/a' if value is None else f'{value:.2f}'}")
    print(f"Rapport : {report}")
    if failed := m.failed_thresholds():
        print(f"Seuils non atteints : {', '.join(failed)}")
        raise typer.Exit(1)


@app.command()
def ablation(
    k: Annotated[int, typer.Option(help="Nombre de passages pour hit@k et MRR@k.")] = 5,
    report: Annotated[Path, typer.Option(help="Chemin du rapport Markdown.")] = DEFAULT_ABLATION,
    reference: Annotated[Path, typer.Option(help="Jeu de référence JSONL.")] = DEFAULT_REFERENCE,
) -> None:
    """Mesure l'apport de chaque brique de la recherche (vecteurs, mots, IDF, fusion)."""
    if k < 1:
        raise typer.BadParameter("k doit être >= 1")
    try:
        cases = load_reference(reference)
    except (OSError, ValueError) as exc:
        print(f"Jeu de référence illisible ({reference}) : {exc}")
        raise typer.Exit(1) from exc
    rows = []
    try:
        with session_factory()() as session:
            for mode in SearchMode:
                run = evaluate(session, get_embedder(), None, cases, k=k, mode=mode)
                rows.append(AblationRow(mode.value, run.metrics, run.seconds))
    except (EmbeddingError, OperationalError) as exc:
        print(f"Ablation impossible : {exc}")
        raise typer.Exit(1) from exc
    settings = get_settings()
    context = [
        ("Date", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Embeddings", f"{settings.embedding_model} ({settings.provider})"),
        ("Jeu de référence", f"{reference.name}, {len(cases)} questions"),
    ]
    text = render_ablation(rows, context)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(text, encoding="utf-8", newline="\n")
    print(text.split("\n\n", 2)[-1].rstrip())
    print(f"Rapport : {report}")
