"""Middlewares ASGI de protection : taille du corps et origine des requêtes d'écriture."""

import contextlib
from collections.abc import Callable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class _BodyTooLarge(Exception):
    pass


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
