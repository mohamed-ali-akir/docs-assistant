"""Choix des fournisseurs selon la configuration (DA_PROVIDER)."""

from functools import lru_cache

from docs_assistant.config import EMBEDDING_DIM, get_settings
from docs_assistant.providers.embeddings import Embedder, FakeEmbedder, OllamaEmbedder
from docs_assistant.providers.llm import LLM, FakeLLM, OllamaLLM


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.provider == "fake":
        return FakeEmbedder(EMBEDDING_DIM)
    if settings.provider == "ollama":
        return OllamaEmbedder(settings.ollama_url, settings.embedding_model, EMBEDDING_DIM)
    raise ValueError(f"DA_PROVIDER inconnu : {settings.provider} (ollama ou fake)")


@lru_cache
def get_llm() -> LLM:
    settings = get_settings()
    if settings.provider == "fake":
        return FakeLLM()
    if settings.provider == "ollama":
        return OllamaLLM(settings.ollama_url, settings.llm_model)
    raise ValueError(f"DA_PROVIDER inconnu : {settings.provider} (ollama ou fake)")
