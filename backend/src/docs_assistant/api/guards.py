"""Middlewares ASGI de protection : taille du corps, origine, en-têtes de sécurité et débit."""

import contextlib
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DOCS_PATHS = {"/docs", "/redoc", "/openapi.json"}
_RATE_LIMITED_PREFIXES = ("/chat", "/documents", "/chunks")

logger = logging.getLogger("docs_assistant.http")


class _BodyTooLarge(Exception):
    pass


class SlidingWindowRateLimiter:
    """Limiteur de débit borné en mémoire, par adresse IP client (fenêtre glissante 60 s)."""

    def __init__(self, max_per_minute: Callable[[], int], max_keys: int = 10_000) -> None:
        self._max_per_minute = max_per_minute
        self._max_keys = max(100, max_keys)
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _evict_stale(self, cutoff: float) -> None:
        stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] < cutoff]
        for key in stale:
            del self._buckets[key]
        if len(self._buckets) >= self._max_keys:
            oldest = sorted(
                self._buckets.items(),
                key=lambda item: item[1][-1] if item[1] else 0.0,
            )
            for key, _ in oldest[: len(self._buckets) - self._max_keys + 1]:
                del self._buckets[key]

    def allow(self, client_ip: str) -> bool:
        limit = self._max_per_minute()
        if limit <= 0:
            return True
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            if client_ip not in self._buckets and len(self._buckets) >= self._max_keys:
                self._evict_stale(cutoff)
            bucket = self._buckets.setdefault(client_ip, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class BodySizeLimit:
    """Coupe une requête dès que son corps dépasse `max_bytes`, Content-Length annoncé ou non.

    Sans lui, un envoi en transfert « chunked » serait lu en entier (et écrit sur le disque
    temporaire) avant que le contrôle de taille de l'upload ne s'applique.
    """

    def __init__(self, app: ASGIApp, max_bytes: Callable[[], int]) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.max_bytes()
        raw_cl = dict(scope.get("headers", [])).get(b"content-length")
        if raw_cl is not None:
            try:
                announced = int(raw_cl.decode("ascii"))
            except ValueError:
                response = JSONResponse({"detail": "en-tête Content-Length invalide"}, 400)
                await response(scope, receive, send)
                return
            if announced < 0:
                response = JSONResponse({"detail": "en-tête Content-Length invalide"}, 400)
                await response(scope, receive, send)
                return
            if announced > limit:
                mb = limit // (1024 * 1024)
                response = JSONResponse({"detail": f"requête trop grosse (max {mb} Mo)"}, 413)
                await response(scope, receive, send)
                return

        received = 0
        exceeded = False
        started = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if exceeded:
                return  # la réponse de l'application (souvent 400) est remplacée par le 413
            started = started or message["type"] == "http.response.start"
            await send(message)

        with contextlib.suppress(_BodyTooLarge):
            await self.app(scope, limited_receive, guarded_send)
        if exceeded and not started:
            mb = limit // (1024 * 1024)
            response = JSONResponse({"detail": f"requête trop grosse (max {mb} Mo)"}, 413)
            await response(scope, receive, send)


class TrustedOriginForWrites:
    """Refuse les écritures envoyées par une page web étrangère.

    CORS empêche seulement de lire la réponse : un formulaire multipart posté depuis un
    autre site arrive quand même au serveur. Un navigateur ajoute toujours l'en-tête
    Origin à ces requêtes ; un script (curl, CLI) n'en met pas et reste accepté.
    """

    def __init__(self, app: ASGIApp, allowed: Callable[[], list[str]]) -> None:
        self.app = app
        self.allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in _WRITE_METHODS:
            origin = dict(scope["headers"]).get(b"origin")
            if origin is not None and origin.decode("latin-1") not in self.allowed():
                response = JSONResponse({"detail": "origine non autorisée"}, 403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Middleware ASGI pur : X-Request-ID, en-têtes OWASP, limite de débit et journal JSON.

    ASGI pur (sans BaseHTTPMiddleware) pour ne jamais tamponner le flux SSE de `/chat`.
    """

    def __init__(
        self,
        app: ASGIApp,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        trusted_proxies: Callable[[], list[str]] | None = None,
    ) -> None:
        self.app = app
        self._rate_limiter = rate_limiter
        self._trusted_proxies = trusted_proxies

    def _client_ip(self, scope: Scope, headers: dict[bytes, bytes]) -> str:
        client = scope.get("client")
        peer = str(client[0]) if client else "unknown"
        if self._trusted_proxies is not None and peer in self._trusted_proxies():
            xff = headers.get(b"x-forwarded-for", b"").decode("latin-1")
            if xff:
                first = xff.split(",")[0].strip()
                if first:
                    return first
        return peer

    @staticmethod
    def _security_headers(
        path: str, req_id: str, existing: set[bytes]
    ) -> list[tuple[bytes, bytes]]:
        extras: list[tuple[bytes, bytes]] = [(b"x-request-id", req_id.encode("ascii"))]
        defaults = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"no-referrer"),
            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
        ]
        if path not in _DOCS_PATHS:
            defaults.append(
                (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")
            )
        for name, value in defaults:
            if name not in existing:
                extras.append((name, value))
        return extras

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_id = headers.get(b"x-request-id", b"").decode("latin-1")
        req_id = raw_id if _SAFE_REQUEST_ID.fullmatch(raw_id) else uuid.uuid4().hex[:16]
        state = scope.setdefault("state", {})
        state["request_id"] = req_id

        path = str(scope.get("path", ""))
        method = str(scope.get("method", ""))
        start = time.perf_counter()
        status_code = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
                raw_headers = list(message.get("headers", []))
                existing = {name.lower() for name, _ in raw_headers}
                raw_headers.extend(self._security_headers(path, req_id, existing))
                message = {**message, "headers": raw_headers}
            await send(message)

        if (
            self._rate_limiter is not None
            and method != "OPTIONS"
            and path.startswith(_RATE_LIMITED_PREFIXES)
        ):
            client_ip = self._client_ip(scope, headers)
            if not self._rate_limiter.allow(client_ip):
                resp = JSONResponse(
                    {"detail": "Trop de requêtes. Réessayez dans une minute."},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
                await resp(scope, receive, send_with_headers)
                return

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": req_id,
                        "method": method,
                        "path": path,
                        "status": status_code,
                        "duration_ms": elapsed_ms,
                    }
                )
            )
