"""Modèles de langage : messages -> réponse en flux de morceaux de texte.

`OllamaLLM` appelle `/api/chat` en flux NDJSON (Ollama local ou proxy LLM-Shield).
`OpenAICompatibleLLM` appelle `/v1/chat/completions` en flux SSE (LLM-Shield, OpenAI, vLLM).
`FakeLLM` sert aux tests : il reprend la première phrase de la source la plus pertinente
et la cite, ou répond NOT_FOUND si aucune source ne partage de mot avec la question.
"""

import contextvars
import json
import re
from collections.abc import Iterator
from typing import Protocol

import httpx

from docs_assistant.core.prompt import NOT_FOUND

# Identifiant de requête corrélé entre l'API et un proxy amont (ex. LLM-Shield).
_REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar("da_request_id", default="")

# Préfixe émis par LLM-Shield OutputGuard lorsqu'une sortie est bloquée en cours de flux.
_LLM_SHIELD_OUTPUT_BLOCK_PREFIX = "[LLM-Shield]"


def set_request_id(request_id: str) -> contextvars.Token[str]:
    """Enregistre l'identifiant de requête courant pour le propager en X-Request-ID."""
    return _REQUEST_ID.set(request_id)


def reset_request_id(token: contextvars.Token[str]) -> None:
    _REQUEST_ID.reset(token)


class LLM(Protocol):
    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]: ...


class LLMError(RuntimeError):
    pass


class LLMBlockedError(LLMError):
    """Requête ou sortie bloquée par un pare-feu LLM amont (LLM-Shield 403 / content_filter)."""

    def __init__(self, message: str, *, reason: str = "input", request_id: str = "") -> None:
        super().__init__(message)
        self.reason = reason  # "input" ou "output"
        self.request_id = request_id


class LLMAuthError(LLMError):
    """Clé API absente ou refusée par le fournisseur/proxy LLM (HTTP 401)."""


class LLMRateLimitError(LLMError):
    """Limite de débit atteinte côté fournisseur/proxy LLM (HTTP 429)."""


def _request_headers(api_key: str) -> dict[str, str]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if req_id := _REQUEST_ID.get():
        headers["X-Request-ID"] = req_id
    return headers


def _extract_block_request_id(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    if isinstance(payload, dict):
        if isinstance(payload.get("request_id"), str):
            return str(payload["request_id"])
        err = payload.get("error")
        if isinstance(err, dict) and isinstance(err.get("request_id"), str):
            return str(err["request_id"])
    return ""


def _raise_for_upstream_status(response: httpx.Response, label: str) -> None:
    status = response.status_code
    if status < 400:
        return
    # Lire le corps d'erreur pour extraire un éventuel request_id d'audit LLM-Shield.
    response.read()
    if status == 403:
        rid = _extract_block_request_id(response)
        raise LLMBlockedError(
            f"{label} : requête bloquée par la politique de sécurité (HTTP 403)",
            reason="input",
            request_id=rid,
        )
    if status == 401:
        raise LLMAuthError(f"{label} : authentification refusée (HTTP 401)")
    if status == 429:
        raise LLMRateLimitError(f"{label} : limite de débit atteinte (HTTP 429)")
    response.raise_for_status()


class OllamaLLM:
    def __init__(
        self,
        base_url: str,
        model: str,
        temperature: float = 0.1,
        api_key: str = "",
        timeout: float = 300.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self._api_key = api_key
        self._timeout = timeout
        self._shared_client = client

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": self.temperature, "num_ctx": 8192},
        }
        client = self._shared_client or httpx.Client(timeout=self._timeout, follow_redirects=False)
        owns = self._shared_client is None
        try:
            with client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=body,
                headers=_request_headers(self._api_key),
            ) as response:
                _raise_for_upstream_status(response, f"Ollama ({self.model})")
                for line in response.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise LLMError(f"Ollama ({self.model}) : {data['error']}")
                    if piece := data.get("message", {}).get("content", ""):
                        if piece.lstrip().startswith(_LLM_SHIELD_OUTPUT_BLOCK_PREFIX):
                            raise LLMBlockedError(
                                f"Ollama ({self.model}) : sortie bloquée par le pare-feu",
                                reason="output",
                            )
                        yield piece
                    if data.get("done"):
                        return
        except LLMError:
            raise
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise LLMError(f"Ollama ({self.model}) : {exc}") from exc
        finally:
            if owns:
                client.close()


class OpenAICompatibleLLM:
    """Client SSE compatible `/v1/chat/completions` (LLM-Shield, OpenAI, vLLM)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        temperature: float = 0.1,
        api_key: str = "",
        timeout: float = 300.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self._api_key = api_key
        self._timeout = timeout
        self._shared_client = client

    @property
    def completions_url(self) -> str:
        if self.base_url.endswith("/v1"):
            return f"{self.base_url}/chat/completions"
        return f"{self.base_url}/v1/chat/completions"

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": self.temperature,
        }
        client = self._shared_client or httpx.Client(timeout=self._timeout, follow_redirects=False)
        owns = self._shared_client is None
        try:
            with client.stream(
                "POST",
                self.completions_url,
                json=body,
                headers=_request_headers(self._api_key),
            ) as response:
                _raise_for_upstream_status(response, f"OpenAI ({self.model})")
                for line in response.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if not payload:
                        continue
                    if payload == "[DONE]":
                        return
                    data = json.loads(payload)
                    if "error" in data:
                        raise LLMError(f"OpenAI ({self.model}) : {data['error']}")
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    choice = choices[0]
                    finish_reason = choice.get("finish_reason")
                    piece = choice.get("delta", {}).get("content") or ""
                    if finish_reason == "content_filter" or piece.lstrip().startswith(
                        _LLM_SHIELD_OUTPUT_BLOCK_PREFIX
                    ):
                        raise LLMBlockedError(
                            f"OpenAI ({self.model}) : sortie bloquée par le pare-feu",
                            reason="output",
                        )
                    if piece:
                        yield str(piece)
                    if finish_reason == "stop":
                        return
        except LLMError:
            raise
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise LLMError(f"OpenAI ({self.model}) : {exc}") from exc
        finally:
            if owns:
                client.close()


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
