"""Choix des fournisseurs selon la configuration (DA_PROVIDER, DA_LLM_PROTOCOL)."""

from functools import lru_cache

from docs_assistant.config import EMBEDDING_DIM, get_settings
from docs_assistant.providers.embeddings import Embedder, FakeEmbedder, OllamaEmbedder
from docs_assistant.providers.llm import LLM, FakeLLM, OllamaLLM, OpenAICompatibleLLM


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.provider == "fake":
        return FakeEmbedder(EMBEDDING_DIM)
    if settings.provider in ("ollama", "openai"):
        return OllamaEmbedder(settings.ollama_url, settings.embedding_model, EMBEDDING_DIM)
    raise ValueError(f"DA_PROVIDER inconnu : {settings.provider} (ollama, openai ou fake)")


@lru_cache
def get_llm() -> LLM:
    settings = get_settings()
    if settings.provider == "fake":
        return FakeLLM()
    api_key = settings.llm_api_key.get_secret_value().strip()
    if settings.provider == "openai" or (
        settings.provider == "ollama" and settings.llm_protocol == "openai"
    ):
        return OpenAICompatibleLLM(
            settings.effective_llm_base_url,
            settings.llm_model,
            api_key=api_key,
        )
    if settings.provider == "ollama":
        return OllamaLLM(
            settings.effective_llm_base_url,
            settings.llm_model,
            api_key=api_key,
        )
    raise ValueError(f"DA_PROVIDER inconnu : {settings.provider} (ollama, openai ou fake)")
