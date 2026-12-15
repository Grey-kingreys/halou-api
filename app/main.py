"""Ce fichier sert à créer l'application FastAPI : middlewares, routes, cycle de vie et métriques."""

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import error_responses, register_exception_handlers
from app.core.lifespan import lifespan
from app.core.middleware import register_middlewares
from app.observability.metrics import render_metrics


API_DESCRIPTION = """
API de **KUMA : La voix de nos langues** : collecte de voix en Pular, Soussou et Malinké, pensée pour des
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
    {"name": "Application : Collecte", "description": "Lots de missions, envoi des voix, écoutes, synchronisation."},
    {"name": "Application : Challenger", "description": "Compte par téléphone ou e-mail, points, série de jours."},
    {"name": "Authentification", "description": "Connexion au back-office, jetons, profil, mot de passe."},
    {"name": "Administration : Tableau de bord", "description": "Avancement de la collecte, export du jeu de données."},
    {"name": "Administration : Langues", "description": "Langues et guides vocaux."},
    {"name": "Administration : Missions", "description": "Image, consigne audio par langue, quota, publication."},
    {"name": "Administration : Voix", "description": "Écoute, contrôle et transcription ; contributeurs."},
    {"name": "Administration : Comptes", "description": "Comptes du back-office et rôles."},
    {
        "name": "Administration : Rôles et permissions",
        "description": "Matrice permissions × rôles, rôles personnalisés (super-administrateur).",
    },
    {"name": "Administration : Journal", "description": "Journal d'audit."},
    {"name": "Santé", "description": "Sondes de vivacité et de disponibilité."},
]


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
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        openapi_tags=OPENAPI_TAGS,
    )
    register_middlewares(app)
    register_exception_handlers(app)
    # 422, 429 et 500 sont possibles sur toutes les routes : la 422 remplace aussi le format par défaut de FastAPI
    app.include_router(api_router, prefix=settings.API_V1_PREFIX, responses=error_responses(422, 429, 500))

    if not settings.is_production:
        # En production, Nginx sert /media directement depuis le volume partagé
        settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
        app.mount(settings.MEDIA_URL, StaticFiles(directory=settings.MEDIA_ROOT), name="media")

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        """Expose les métriques Prometheus (bloqué côté Nginx en production, réseau interne uniquement).

        Returns:
            La réponse au format texte Prometheus.
        """
        body, content_type = render_metrics()
        return Response(content=body, media_type=content_type)

    return app


app = create_app()
