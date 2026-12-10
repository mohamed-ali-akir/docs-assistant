"""Modèles de langage : messages -> réponse en flux de morceaux de texte.

`OllamaLLM` appelle le modèle local en streaming. `FakeLLM` sert aux tests : il reprend la
première phrase de la source la plus pertinente et la cite, ou répond NOT_FOUND si aucune
source ne partage de mot avec la question.
"""

import json
import re
from collections.abc import Iterator
from typing import Protocol

import httpx

from docs_assistant.core.prompt import NOT_FOUND


class LLM(Protocol):
    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]: ...


class LLMError(RuntimeError):
    pass


class OllamaLLM:
    def __init__(self, base_url: str, model: str, temperature: float = 0.1) -> None:
        self.base_url = base_url
        self.model = model
        self.temperature = temperature

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": self.temperature, "num_ctx": 8192},
        }
        try:
            with httpx.stream(
                "POST", f"{self.base_url}/api/chat", json=body, timeout=300
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise LLMError(f"Ollama ({self.model}) : {data['error']}")
                    if piece := data.get("message", {}).get("content", ""):
                        yield piece
                    if data.get("done"):
                        return
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama ({self.model}) : {exc}") from exc


_STOPWORDS = {
    "what", "whats", "our", "the", "is", "are", "a", "an", "of", "for", "to", "in", "do", "we",
    "how", "many", "much", "can", "i", "my", "on", "and", "or", "le", "la", "les", "de", "des",
    "du", "un", "une", "est", "quel", "quelle", "combien", "nous", "notre", "par",
}  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if w not in _STOPWORDS and len(w) > 2}


class FakeLLM:
    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        user = messages[-1]["content"]
        sources_part, _, question = user.rpartition("Question:")
        sources = re.findall(r"<source n=(\d+)> [^\n]*\n([^\n]+)", sources_part)
        wanted = _words(question)
        best = max(sources, key=lambda s: len(wanted & _words(s[1])), default=None)
        if best is None or not wanted & _words(best[1]):
            yield NOT_FOUND
            return
        first_sentence = re.split(r"(?<=[.!?])\s", best[1].strip())[0].rstrip(".")
        for word in f"{first_sentence} [{best[0]}].".split(" "):
            yield word + " "
