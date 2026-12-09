"""Ligne de commande : docs-assistant --help."""

import typer
import uvicorn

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
