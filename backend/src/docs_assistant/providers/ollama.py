"""Vérification de disponibilité d'Ollama et d'un éventuel proxy LLM (ex. LLM-Shield)."""

import httpx

from docs_assistant.config import Settings, get_settings


def _check_ollama_models(
    base_url: str, required_models: tuple[str, ...], client: httpx.Client
) -> str:
    try:
        response = client.get(f"{base_url.rstrip('/')}/api/tags")
        response.raise_for_status()
    except httpx.HTTPError as exc:
        return f"erreur : {type(exc).__name__}"
    installed = {m["name"].removesuffix(":latest") for m in response.json().get("models", [])}
    missing = [m for m in required_models if m.removesuffix(":latest") not in installed]
    if missing:
        return f"modèles manquants : {', '.join(missing)} (ollama pull <modèle>)"
    return "ok"


def _check_llm_proxy(base_url: str, api_key: str, client: httpx.Client) -> str:
    """Sonde un proxy amont (LLM-Shield `/health`, sinon `/v1/models`)."""
    root = base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        resp = client.get(f"{root}/health", headers=headers)
        if resp.status_code == 200:
            return "ok (proxy)"
        if resp.status_code != 404:
            resp.raise_for_status()
        models_url = f"{root}/models" if root.endswith("/v1") else f"{root}/v1/models"
        models_resp = client.get(models_url, headers=headers)
        models_resp.raise_for_status()
        return "ok (proxy)"
    except httpx.HTTPError as exc:
        return f"erreur proxy : {type(exc).__name__}"


def ollama_status(
    settings: Settings | None = None,
    client: httpx.Client | None = None,
) -> str:
    """Renvoie "ok" (ou "ok (proxy)") si Ollama et l'éventuel proxy LLM répondent."""
    cfg = settings or get_settings()
    http = client or httpx.Client(timeout=3.0, follow_redirects=False)
    owns = client is None
    try:
        if cfg.uses_external_llm_proxy or cfg.provider == "openai":
            emb_status = _check_ollama_models(cfg.ollama_url, (cfg.embedding_model,), http)
            if emb_status != "ok":
                return emb_status
            return _check_llm_proxy(
                cfg.effective_llm_base_url,
                cfg.llm_api_key.get_secret_value().strip(),
                http,
            )
        return _check_ollama_models(cfg.ollama_url, (cfg.llm_model, cfg.embedding_model), http)
    finally:
        if owns:
            http.close()
