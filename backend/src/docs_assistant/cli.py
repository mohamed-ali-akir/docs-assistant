"""Ligne de commande : docs-assistant --help."""

from pathlib import Path

import typer
import uvicorn

from docs_assistant.services.ingestion import ingest_folder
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
    with session_factory()() as session:
        report = ingest_folder(session, folder)
    counts = ", ".join(f"{k.value} {v}" for k, v in report.counts.items())
    print(f"Documents : {counts}")
    print(f"Passages écrits : {report.chunks_written}")
    for error in report.errors:
        print(f"  échec : {error}")
    if report.errors:
        raise typer.Exit(1)
