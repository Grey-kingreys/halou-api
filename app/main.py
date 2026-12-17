"""Ce fichier sert à créer l'application FastAPI : middlewares, routes, cycle de vie et métriques."""

import hmac
import mimetypes
import re

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from app import __version__
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import error_responses, register_exception_handlers
from app.core.lifespan import lifespan
from app.core.middleware import register_middlewares
from app.core.storage import AUDIO_MIME_BY_EXTENSION
from app.observability.metrics import render_metrics


API_DESCRIPTION = """
API de **Koumakaan : La voix de nos langues** : collecte de voix en Pular, Soussou et Malinké, pensée pour des
personnes qui ne savent ni lire ni écrire, sur des téléphones simples et un réseau intermittent.

* **Application** (sans compte) : paquet vocal hors connexion, inscription par icônes et consentement vocal,
  consignes à enregistrer, envoi des voix, écoutes de validation, synchronisation, droit de retrait ;
* **Back-office** (`/admin`, avec compte) : langues et guides vocaux, consignes, contrôle et transcription des
  voix, tableau de bord, export du jeu de données, comptes et journal.

## Authentification

* Application : en-tête `X-Device-Token`, remis une seule fois par `POST /api/v1/contributors`.
* Back-office : `Authorization: Bearer <jeton>`, obtenu par `POST /api/v1/auth/login`.

## Hors connexion

Le téléphone crée lui-même l'identifiant (UUID) de chaque enregistrement et de chaque avis. Un renvoi ne crée
jamais de doublon : `POST /recordings` répond 200 `deja_recu`, `POST /validations` donne un résultat par avis.
`POST /sync/status` dit quels éléments de la file locale sont déjà arrivés.

## Conventions

* Champs en **camelCase** ; codes de valeurs stables en minuscules (`femme`, `ecouter_repeter`, `valide`).
* Listes paginées : `?offset=0&limit=12`, réponse `{items, total, offset, limit}`.

## Format des erreurs

```json
{"error": {"code": "ressource_introuvable", "message": "Langue introuvable.", "details": {}, "correlation_id": "…"}}
```
"""

OPENAPI_TAGS: list[dict[str, str]] = [
    {"name": "Application : Langues", "description": "Langues, listes de choix, paquet vocal hors connexion."},
    {"name": "Application : Contributeur", "description": "Inscription sans compte, profil, consentement, retrait."},
    {"name": "Application : Collecte", "description": "Consignes, envoi des voix, écoutes, synchronisation."},
    {"name": "Authentification", "description": "Connexion au back-office, jetons, profil, mot de passe."},
    {"name": "Administration : Tableau de bord", "description": "Avancement de la collecte, export du jeu de données."},
    {"name": "Administration : Langues", "description": "Langues et guides vocaux."},
    {"name": "Administration : Consignes", "description": "Rédaction, audio, image, publication."},
    {"name": "Administration : Voix", "description": "Écoute, contrôle et transcription ; contributeurs."},
    {"name": "Administration : Comptes", "description": "Comptes du back-office et rôles."},
    {
        "name": "Administration : Rôles et permissions",
        "description": "Matrice permissions × rôles, rôles personnalisés (super-administrateur).",
    },
    {"name": "Administration : Journal", "description": "Journal d'audit."},
    {"name": "Santé", "description": "Sondes de vivacité et de disponibilité."},
]


for _extension, _mime in AUDIO_MIME_BY_EXTENSION.items():
    mimetypes.add_type(_mime, _extension)

# Upload names end with a random hex suffix (save_public_media), so a given URL never changes its content
_VERSIONED_NAME = re.compile(r"-[0-9a-f]{6}\.[a-z0-9]+$")
MEDIA_IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
MEDIA_REVALIDATE_CACHE_CONTROL = "public, max-age=86400"  # seeded files with a plain name: may be replaced


class CrossOriginStaticFiles(StaticFiles):
    """Static files readable from other origins: the PWA and the web app load media from their own domains."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        """Return the file with the cross-origin resource policy and cache headers.

        Args:
            path: path of the file under the mounted directory.
            scope: ASGI scope of the request.

        Returns:
            The static response, with `Cross-Origin-Resource-Policy: cross-origin` and, on success,
            a long immutable cache for versioned names (one day with ETag for the others).
        """
        response = await super().get_response(path, scope)
        response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
        if response.status_code in (200, 206, 304):
            versioned = _VERSIONED_NAME.search(path) is not None
            response.headers["Cache-Control"] = (
                MEDIA_IMMUTABLE_CACHE_CONTROL if versioned else MEDIA_REVALIDATE_CACHE_CONTROL
            )
        return response


def create_app() -> FastAPI:
    """Construit l'application FastAPI (également utilisée par les tests).

    Returns:
        L'application configurée.
    """
    app = FastAPI(
        title=settings.APP_NAME,
        version=__version__,
        description=API_DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        # The schema is not needed at runtime: web and pwa generate their types from the versioned api/openapi.json
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json" if not settings.is_production else None,
        openapi_tags=OPENAPI_TAGS,
    )
    register_middlewares(app)
    register_exception_handlers(app)
    # 422, 429 et 500 sont possibles sur toutes les routes : la 422 remplace aussi le format par défaut de FastAPI
    app.include_router(api_router, prefix=settings.API_V1_PREFIX, responses=error_responses(422, 429, 500))

    # The API serves /media itself in every environment (Dokploy has no Nginx in front, only Traefik)
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    app.mount(settings.MEDIA_URL, CrossOriginStaticFiles(directory=settings.MEDIA_ROOT), name="media")

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request) -> Response:
        """Expose les métriques Prometheus (en production : seulement avec le jeton METRICS_TOKEN, sinon 404).

        Args:
            request: requête entrante (en-tête Authorization en production).

        Returns:
            La réponse au format texte Prometheus, ou 404 si l'accès n'est pas autorisé en production.
        """
        if settings.is_production:
            expected = settings.METRICS_TOKEN
            given = request.headers.get("authorization", "")
            if not expected or not hmac.compare_digest(given.encode(), f"Bearer {expected}".encode()):
                return Response(status_code=404)
        body, content_type = render_metrics()
        return Response(content=body, media_type=content_type)

    return app


app = create_app()
