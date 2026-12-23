# app/core/hardening.py
"""
Durcissement de l'API EstoraCI.

Le socle Kaapi est pensé pour le développement : documentation ouverte,
route de debug, CORS large, aucune limite sur la connexion. Ce module
regroupe, en un seul endroit lisible, ce qui change dès que l'API est
exposée sur Internet :

1. refus de démarrer en production avec une clé JWT faible ;
2. en-têtes de sécurité sur toutes les réponses ;
3. en production, masquage des routes d'outillage (docs, debug, métriques) ;
4. limite du nombre de tentatives sur les routes d'authentification ;
5. origines CORS explicites, lues dans l'environnement.
"""
import os
import time
from collections import defaultdict, deque
from typing import Deque, Dict, List

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings

_WEAK_SECRETS = {"", "CHANGE_ME", "changeme", "secret", "dev", "test"}


def is_production() -> bool:
    return settings.ENVIRONMENT.strip().lower() in ("production", "prod")


def assert_production_config() -> None:
    """Arrête le démarrage si la configuration de production est dangereuse.

    Une clé JWT par défaut permettrait à n'importe qui de fabriquer un jeton
    administrateur : mieux vaut une API qui refuse de démarrer.
    """
    if not is_production():
        return
    secret = settings.SECRET_KEY or ""
    if secret in _WEAK_SECRETS or len(secret) < 32:
        raise RuntimeError(
            "SECRET_KEY absente ou trop faible pour la production "
            "(32 caractères aléatoires minimum)."
        )


def cors_origins() -> List[str]:
    """Origines autorisées, lues dans `ESTORA_CORS_ORIGINS` (séparées par des virgules).

    L'application mobile n'a pas besoin de CORS (ce n'est pas un navigateur) :
    en production la liste est donc vide par défaut, et jamais `*`.
    """
    raw = os.getenv("ESTORA_CORS_ORIGINS", "")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*"]
    if origins or is_production():
        return origins
    return list(settings.CORS_ORIGINS)


def client_ip(request: Request) -> str:
    """Adresse du client. Derrière Traefik (Dokploy), `X-Real-Ip` porte la vraie adresse."""
    if is_production():
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
    return request.client.host if request.client else "inconnu"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Ajoute les en-têtes de sécurité usuels à chaque réponse."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        if is_production():
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
            # Les réponses de l'API portent des données personnelles : pas de cache partagé.
            response.headers.setdefault("Cache-Control", "no-store")
        return response


# Routes d'outillage, utiles en développement, invisibles en production.
_HIDDEN_IN_PRODUCTION = (
    "/docs", "/redoc", "/openapi.json", "/debug", "/metrics",
    "/api/tests", "/api/admin/admin/plugins", "/api/migrations",
)


class ProductionGuardMiddleware(BaseHTTPMiddleware):
    """En production, répond 404 sur les routes d'outillage."""

    async def dispatch(self, request: Request, call_next):
        if is_production():
            path = request.url.path.rstrip("/") or "/"
            if any(path == p or path.startswith(p + "/") for p in _HIDDEN_IN_PRODUCTION):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
        return await call_next(request)


# Chemin → nombre maximal de requêtes par minute et par adresse IP.
_AUTH_LIMITS = {
    "/api/auth/login": 10,
    "/api/auth/register": 5,
    "/api/auth/password-reset/request": 5,
    "/api/auth/password-reset/verify": 10,
    "/api/auth/mfa/verify": 10,
}
_WINDOW_SECONDS = 60


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Freine les essais de mots de passe et les inscriptions en masse.

    Compteur en mémoire, par adresse IP et par route, sur une fenêtre
    glissante d'une minute. Suffisant pour une instance unique ; avec
    plusieurs instances, il faudra le déplacer dans Redis.
    """

    def __init__(self, app):
        super().__init__(app)
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        limit = _AUTH_LIMITS.get(request.url.path.rstrip("/")) if request.method == "POST" else None
        if limit is None:
            return await call_next(request)

        now = time.monotonic()
        key = f"{client_ip(request)}|{request.url.path}"
        hits = self._hits[key]
        while hits and now - hits[0] > _WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= limit:
            retry_after = max(1, int(_WINDOW_SECONDS - (now - hits[0])))
            return JSONResponse(
                {"detail": "Trop de tentatives. Réessayez dans une minute."},
                status_code=429, headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)
        # Purge occasionnelle pour ne pas garder indéfiniment d'anciennes adresses.
        if len(self._hits) > 5000:
            for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > _WINDOW_SECONDS]:
                self._hits.pop(stale, None)
        return await call_next(request)


def install_hardening(app) -> None:
    """Branche les protections sur l'application FastAPI."""
    assert_production_config()
    app.add_middleware(AuthRateLimitMiddleware)
    app.add_middleware(ProductionGuardMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
