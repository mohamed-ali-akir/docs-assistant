"""Modèles d'embedding : texte -> vecteur normalisé.

`OllamaEmbedder` appelle le modèle local (bge-m3 par défaut). `FakeEmbedder` sert aux tests :
déterministe, sans réseau, et sensible aux mots communs (hachage des mots), pour que les
tests de recherche aient un sens.
"""

import hashlib
import math
import re
from typing import Protocol

import httpx


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class FakeEmbedder:
    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dim
            for word in re.findall(r"\w+", text.lower()):
                digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
                vector[int.from_bytes(digest) % self.dim] += 1.0
            vectors.append(_normalize(vector))
        return vectors


class EmbeddingError(RuntimeError):
    pass


class OllamaEmbedder:
    def __init__(
        self,
        base_url: str,
        model: str,
        dim: int,
        batch_size: int = 32,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.dim = dim
        self.batch_size = batch_size
        self._client = client or httpx.Client(timeout=120, follow_redirects=False)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            try:
                response = self._client.post(
                    f"{self.base_url}/api/embed", json={"model": self.model, "input": batch}
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise EmbeddingError(f"Ollama ({self.model}) : {exc}") from exc
            embeddings: list[list[float]] = response.json()["embeddings"]
            wrong = next((len(e) for e in embeddings if len(e) != self.dim), None)
            if wrong is not None:
                raise EmbeddingError(
                    f"{self.model} : vecteurs de taille {wrong}, la base attend {self.dim}"
                )
            vectors.extend(_normalize(e) for e in embeddings)
        return vectors
