"""Ce fichier sert à définir et installer les middlewares HTTP (corrélation, logs, sécurité, quotas, CORS)."""

import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.logging import get_logger
from app.core.rate_limiting import RATE_LIMIT_WINDOW_SECONDS, global_quota_checks, rate_limiter
from app.observability.correlation import CORRELATION_HEADER, bind_correlation_id, new_correlation_id
from app.observability.metrics import HTTP_REQUEST_DURATION, HTTP_REQUESTS_TOTAL


logger = get_logger("http")

# Chemins exclus du quota et des logs d'accès détaillés
_QUIET_PATHS = ("/metrics", f"{settings.API_V1_PREFIX}/health")

# Already compressed (or not compressible) payloads: gzip only costs CPU and breaks range requests on audio
GZIP_EXCLUDED_CONTENT_TYPES = (*DEFAULT_EXCLUDED_CONTENT_TYPES, "audio/*", "image/*", "application/octet-stream")


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Attribue un identifiant de corrélation à chaque requête (réutilise celui de l'appelant s'il existe)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Associe l'identifiant à la requête et aux logs, puis l'ajoute à la réponse.

        Args:
            request: requête entrante.
            call_next: suite de la chaîne de traitement.

        Returns:
            La réponse, avec l'en-tête X-Correlation-ID.
        """
        correlation_id = request.headers.get(CORRELATION_HEADER) or new_correlation_id()
        request.state.correlation_id = correlation_id
        bind_correlation_id(correlation_id)
        response = await call_next(request)
        response.headers[CORRELATION_HEADER] = correlation_id
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Mesure la durée de traitement, journalise la requête et alimente les métriques Prometheus."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Traite la requête en mesurant sa durée.

        Args:
            request: requête entrante.
            call_next: suite de la chaîne de traitement.

        Returns:
            La réponse, inchangée.
        """
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start
        # Gabarit de route (/events/{slug}) pour limiter la cardinalité des métriques
        route = request.scope.get("route")
        path_template = getattr(route, "path", "inconnu")
        HTTP_REQUESTS_TOTAL.labels(request.method, path_template, response.status_code).inc()
        HTTP_REQUEST_DURATION.labels(request.method, path_template).observe(duration)
        if not request.url.path.startswith(_QUIET_PATHS):
            logger.info(
                "requete_http",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round(duration * 1000, 1),
            )
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Ajoute les en-têtes de durcissement (Nginx les pose aussi en production : défense en profondeur)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Ajoute les en-têtes de sécurité à la réponse.

        Args:
            request: requête entrante.
            call_next: suite de la chaîne de traitement.

        Returns:
            La réponse, avec les en-têtes de sécurité.
        """
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=()")
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response


class GlobalRateLimitMiddleware(BaseHTTPMiddleware):
    """Applique le quota global de requêtes par client (sondes de santé exemptées)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Refuse la requête si le client a dépassé son quota.

        Args:
            request: requête entrante.
            call_next: suite de la chaîne de traitement.

        Returns:
            La réponse (avec X-RateLimit-Remaining), ou une réponse 429.
        """
        checks = [] if request.url.path.startswith(_QUIET_PATHS) else global_quota_checks(request)
        if not checks:
            return await call_next(request)
        # Every counter of the request is checked and recorded in one Redis round trip, nothing after the route
        allowed, remaining = await rate_limiter.hit_all(checks)
        if not allowed:
            return self._too_many_requests(request)
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response

    @staticmethod
    def _too_many_requests(request: Request) -> JSONResponse:
        """Build the 429 answer (same body as before, with Retry-After)."""
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)},
            content={
                "error": {
                    "code": "trop_de_requetes",
                    "message": "Trop de requêtes, veuillez réessayer plus tard.",
                    "details": {},
                    "correlation_id": getattr(request.state, "correlation_id", None),
                }
            },
        )


def register_middlewares(app: FastAPI) -> None:
    """Installe les middlewares dans le bon ordre.

    L'ordre d'ajout est inversé à l'exécution : le dernier ajouté (corrélation) s'exécute en premier.

    Args:
        app: application FastAPI.
    """
    app.add_middleware(GZipMiddleware, minimum_size=1024, exclude_content_types=GZIP_EXCLUDED_CONTENT_TYPES)
    app.add_middleware(SecurityHeadersMiddleware)
    if not settings.is_test:
        app.add_middleware(GlobalRateLimitMiddleware)
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID", "X-RateLimit-Remaining"],
    )
    app.add_middleware(CorrelationIdMiddleware)
