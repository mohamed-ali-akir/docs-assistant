"""Accès au serveur Ollama local."""

import httpx

from docs_assistant.config import get_settings


def ollama_status() -> str:
    """Renvoie "ok" si Ollama répond et possède les deux modèles configurés."""
    settings = get_settings()
    try:
        response = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        return f"erreur : {type(exc).__name__}"
    installed = {m["name"].removesuffix(":latest") for m in response.json().get("models", [])}
    missing = [
        m
        for m in (settings.llm_model, settings.embedding_model)
        if m.removesuffix(":latest") not in installed
    ]
    if missing:
        return f"modèles manquants : {', '.join(missing)} (ollama pull <modèle>)"
    return "ok"
