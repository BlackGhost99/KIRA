"""Point d'entrée : application ASGI (API + interface web installable).

Lancement local :  uvicorn app.main:app --reload
FICHIER PROTÉGÉ : il porte l'authentification et les en-têtes de sécurité.
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from . import VERSION, api, audit, db, veille, jobs

WEB_DIR = Path(__file__).resolve().parents[1] / "web"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'"
)
# Seul le visage (/avatar.html) peut ouvrir la caméra (suivi du regard, sur demande) et exécuter du WebAssembly (détecteur de
# visage embarqué dans web/avatar-vendor/, calcul local). Tout le reste garde la politique stricte ci-dessus.
AVATAR_PATH = "/avatar.html"
AVATAR_WORKER_PATH = "/avatar-detector.js"   # le détecteur tourne dans un worker, dont la politique est celle de CE fichier (pas de caméra pour lui)
AVATAR_CSP = CSP.replace("script-src 'self';", "script-src 'self' 'wasm-unsafe-eval';")
AVATAR_PERMISSIONS = b"camera=(self), microphone=(self), geolocation=()"
NO_CACHE_PATHS = {"/", "/index.html", "/app.js", "/style.css", "/sw.js", "/manifest.webmanifest"}


class SecurityHeaders:
    """Middleware ASGI pur (compatible avec le flux SSE du chat)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        csp = AVATAR_CSP if path in (AVATAR_PATH, AVATAR_WORKER_PATH) else CSP
        permissions = AVATAR_PERMISSIONS if path == AVATAR_PATH else b"camera=(), microphone=(self), geolocation=()"

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                extra = {
                    b"content-security-policy": csp.encode(),
                    b"x-content-type-options": b"nosniff",
                    b"referrer-policy": b"no-referrer",
                    b"x-frame-options": b"DENY",
                    b"permissions-policy": permissions,
                }
                if path in NO_CACHE_PATHS:
                    extra[b"cache-control"] = b"no-cache"
                if path.startswith("/api/") and path != "/api/files" and not path.startswith("/api/files/"):
                    extra[b"cache-control"] = b"no-store"
                present = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in extra.items() if k not in present]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)


@asynccontextmanager
async def lifespan(app):
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    veille.seed_defaults()
    jobs.install_handlers()
    jobs.recover()
    stop = threading.Event()
    watcher = threading.Thread(target=jobs.watch, args=(stop,), daemon=True)
    watcher.start()
    audit.log("startup", {"version": VERSION})
    yield
    stop.set()
    watcher.join(timeout=2)


app = Starlette(
    routes=[*api.routes(), Mount("/", app=StaticFiles(directory=str(WEB_DIR), html=True), name="web")],
    middleware=[Middleware(SecurityHeaders)],
    lifespan=lifespan,
)
