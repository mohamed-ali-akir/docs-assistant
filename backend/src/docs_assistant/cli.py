"""Ligne de commande : docs-assistant --help."""

from pathlib import Path

import typer
import uvicorn

from docs_assistant.providers.embeddings import EmbeddingError
from docs_assistant.providers.factory import get_embedder
from docs_assistant.services.ingestion import ingest_folder
from docs_assistant.services.retrieval import search as hybrid_search
from docs_assistant.storage.db import session_factory

app = typer.Typer(
    no_args_is_help=True, help="DocsAssistant : RAG sur les documents d'une entreprise."
)


@app.command()
def serve(port: int = 8000, reload: bool = False) -> None:
    """Lance l'API sur http://localhost:<port>."""
    uvicorn.run("docs_assistant.api.app:app", port=port, reload=reload)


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
