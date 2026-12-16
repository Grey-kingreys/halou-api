"""Ce fichier sert à définir les exceptions métier et à les convertir en réponses JSON homogènes."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import DataError as DatabaseDataError
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger


logger = get_logger(__name__)


class KumakaanError(Exception):
    """Exception de base : toutes les erreurs métier en héritent.

    Attributes:
        status_code: code HTTP renvoyé.
        code: code d'erreur stable, exploitable par le frontend.
        message: message en français.
    """

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "erreur_metier"
    message: str = "Une erreur est survenue."

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None) -> None:
        """Initialise l'erreur.

        Args:
            message: message en français (sinon le message par défaut de la classe).
            details: informations complémentaires renvoyées au client.
        """
        self.message = message or self.message
        self.details = details or {}
        super().__init__(self.message)


class NotFoundError(KumakaanError):
    """Ressource introuvable (HTTP 404)."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "ressource_introuvable"
    message = "Ressource introuvable."


class ConflictError(KumakaanError):
    """Action incompatible avec l'état actuel de la ressource (HTTP 409)."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflit"
    message = "La ressource est en conflit avec l'état actuel."


class InsufficientPointsError(ConflictError):
    """Not enough confirmed points for the requested exchange (HTTP 409)."""

    code = "points_insuffisants"
    message = "Vous n'avez pas assez de points pour cet échange."


class OfferUnavailableError(ConflictError):
    """Reward offer turned off or out of stock (HTTP 409)."""

    code = "offre_indisponible"
    message = "Cette offre n'est plus disponible. Choisissez-en une autre."


class AuthenticationError(KumakaanError):
    """Authentification absente, invalide ou expirée (HTTP 401)."""

    status_code = status.HTTP_401_UNAUTHORIZED
    code = "authentification_requise"
    message = "Authentification requise ou invalide."


class AccountLockedError(AuthenticationError):
    """Compte verrouillé temporairement après trop d'échecs de connexion (HTTP 423)."""

    status_code = status.HTTP_423_LOCKED
    code = "compte_verrouille"
    message = "Compte verrouillé temporairement après plusieurs échecs. Réessayez plus tard."


class PermissionDeniedError(KumakaanError):
    """Droits insuffisants pour l'action demandée (HTTP 403)."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "acces_refuse"
    message = "Vous n'avez pas les droits nécessaires pour cette action."


class AccountRequiredError(PermissionDeniedError):
    """Action réservée aux comptes Challenger, demandée depuis un téléphone sans compte (HTTP 403)."""

    code = "compte_requis"
    message = "Créez votre compte pour écouter et juger les voix."


class ValidationError(KumakaanError):
    """Données fournies invalides (HTTP 422)."""

    status_code = 422
    code = "donnees_invalides"
    message = "Les données fournies sont invalides."


class MissionAlreadyDoneError(ValidationError):
    """The same person already recorded this prompt (HTTP 422, a permanent refusal: never resend)."""

    code = "mission_deja_faite"
    message = "Vous avez déjà fait cette mission."


class RateLimitError(KumakaanError):
    """Quota de requêtes dépassé (HTTP 429)."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "trop_de_requetes"
    message = "Trop de requêtes, veuillez réessayer plus tard."


class InvalidInvitationError(NotFoundError):
    """Lien d'invitation inconnu, périmé ou déjà utilisé (HTTP 404)."""

    code = "invitation_invalide"
    message = "Ce lien n'est plus valable. Demandez une nouvelle invitation à un administrateur."


class InvalidCodeError(ValidationError):
    """Code de confirmation faux ou introuvable (HTTP 422)."""

    code = "code_invalide"
    message = "Ce code n'est pas le bon. Vérifiez-le ou demandez-en un nouveau."


class ExpiredCodeError(ValidationError):
    """Code de confirmation périmé (HTTP 422)."""

    code = "code_expire"
    message = "Ce code a expiré. Demandez-en un nouveau."


class TooManyAttemptsError(RateLimitError):
    """Trop d'essais faux sur un même code (HTTP 429)."""

    code = "trop_d_essais"
    message = "Trop d'essais. Demandez un nouveau code."


class SpamSuspectedError(KumakaanError):
    """Formulaire public refusé par les contrôles anti-spam (HTTP 400)."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "envoi_refuse"
    message = "Votre envoi n'a pas pu être accepté. Réessayez dans quelques minutes."


class IntegrationError(KumakaanError):
    """Erreur renvoyée par un service externe : stockage, service tiers… (HTTP 502)."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "erreur_integration"
    message = "Le service externe a renvoyé une erreur."


class NotImplementedYetError(KumakaanError):
    """Fonctionnalité déclarée dans le contrat d'API mais pas encore développée (HTTP 501).

    Les squelettes des paliers lèvent cette erreur : la route apparaît déjà dans Swagger avec son contrat
    complet, et le frontend reçoit une réponse explicite au lieu d'une 404.
    """

    status_code = status.HTTP_501_NOT_IMPLEMENTED
    code = "fonctionnalite_a_venir"
    message = "Cette fonctionnalité est en cours de développement."

    def __init__(self, palier: str, feature: str) -> None:
        """Initialise l'erreur.

        Args:
            palier: palier responsable (ex. « P08 »), visible dans `details`.
            feature: fonctionnalité concernée.
        """
        super().__init__(details={"palier": palier, "feature": feature})


# Codes et messages des erreurs HTTP levées par le framework (route inconnue, méthode non autorisée…)
_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("requete_invalide", "La requête est invalide."),
    401: (AuthenticationError.code, AuthenticationError.message),
    403: (PermissionDeniedError.code, PermissionDeniedError.message),
    404: (NotFoundError.code, NotFoundError.message),
    405: ("methode_non_autorisee", "Méthode non autorisée pour cette ressource."),
    409: (ConflictError.code, ConflictError.message),
    413: ("fichier_trop_volumineux", "Le fichier envoyé est trop volumineux."),
    429: (RateLimitError.code, RateLimitError.message),
}


class ErrorDetail(BaseModel):
    """Contenu d'une erreur renvoyée par l'API."""

    code: str = Field(
        description="Code d'erreur stable, exploitable par le frontend.", examples=["ressource_introuvable"]
    )
    message: str = Field(
        description="Message en français, affichable à l'utilisateur.", examples=["Ressource introuvable."]
    )
    details: dict[str, Any] = Field(
        default_factory=dict, description="Informations complémentaires (par exemple les champs invalides d'une 422)."
    )
    correlation_id: str | None = Field(
        default=None,
        description="Identifiant de corrélation, identique à l'en-tête X-Correlation-ID de la réponse.",
        examples=["9bdfe3df2433431ab95dd32e4a560b39"],
    )


class ErrorResponse(BaseModel):
    """Format commun de toutes les réponses d'erreur de l'API."""

    error: ErrorDetail


# Description des codes d'erreur, réutilisée dans la documentation Swagger de chaque route
_ERROR_DESCRIPTIONS: dict[int, str] = {
    400: "Requête invalide.",
    401: "Authentification absente, invalide ou expirée.",
    403: "Droits insuffisants pour cette action.",
    404: "Ressource introuvable.",
    409: "Action incompatible avec l'état actuel de la ressource.",
    413: "Fichier trop volumineux.",
    422: "Données fournies invalides : le détail des champs est dans `details.errors`.",
    423: "Compte verrouillé temporairement.",
    429: "Trop de requêtes : quota dépassé.",
    500: "Erreur interne du serveur.",
    502: "Service externe indisponible (envoi d'email).",
    501: "Fonctionnalité déclarée mais pas encore développée (`details.palier` indique le palier).",
}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """Construit la documentation Swagger des réponses d'erreur d'une route.

    Exemple : `@router.get("/{slug}", responses=error_responses(404))`.

    Args:
        *status_codes: codes HTTP d'erreur possibles pour la route.

    Returns:
        Le dictionnaire `responses` attendu par FastAPI, chaque code décrit avec le modèle ErrorResponse.
    """
    return {code: {"model": ErrorResponse, "description": _ERROR_DESCRIPTIONS[code]} for code in status_codes}


def _payload(request: Request, code: str, message: str, details: dict[str, Any] | None = None) -> dict:
    """Construit le corps JSON standard d'une erreur.

    Args:
        request: requête en cours (pour l'identifiant de corrélation).
        code: code d'erreur stable.
        message: message en français.
        details: informations complémentaires.

    Returns:
        Le corps {"error": {...}} de la réponse.
    """
    return {
        "error": {
            "code": code,
            "message": message,
            "details": jsonable_encoder(details or {}),
            "correlation_id": getattr(request.state, "correlation_id", None),
        }
    }


# Messages français des erreurs de validation les plus courantes (le front peut les afficher tels quels)
_VALIDATION_MESSAGES: dict[str, str] = {
    "missing": "Champ obligatoire.",
    "extra_forbidden": "Champ inconnu.",
    "string_too_short": "Au moins {min_length} caractère(s).",
    "string_too_long": "Au plus {max_length} caractères.",
    "too_short": "Au moins {min_length} élément(s).",
    "too_long": "Au plus {max_length} éléments.",
    "greater_than_equal": "Doit être supérieur ou égal à {ge}.",
    "less_than_equal": "Doit être inférieur ou égal à {le}.",
    "greater_than": "Doit être supérieur à {gt}.",
    "less_than": "Doit être inférieur à {lt}.",
    "enum": "Valeur non autorisée. Valeurs possibles : {expected}.",
    "literal_error": "Valeur non autorisée. Valeurs possibles : {expected}.",
    "int_parsing": "Nombre entier attendu.",
    "int_type": "Nombre entier attendu.",
    "bool_parsing": "Valeur true ou false attendue.",
    "bool_type": "Valeur true ou false attendue.",
    "string_type": "Texte attendu.",
    "list_type": "Liste attendue.",
    "dict_type": "Objet attendu.",
    "model_type": "Objet attendu.",
    "datetime_parsing": "Date et heure invalides (format ISO 8601 attendu).",
    "datetime_from_date_parsing": "Date et heure invalides (format ISO 8601 attendu).",
    "datetime_type": "Date et heure invalides (format ISO 8601 attendu).",
    "timezone_aware": "Le fuseau horaire est obligatoire (ex. 2026-11-07T08:00:00Z).",
    "url_parsing": "Adresse web invalide.",
    "url_scheme": "L'adresse doit commencer par http:// ou https://.",
    "url_type": "Adresse web invalide.",
    "json_invalid": "Corps JSON invalide.",
}


def _validation_errors(errors: Any) -> list[dict[str, Any]]:
    """Met les erreurs de validation au format de l'API, en français et sans renvoyer les valeurs saisies.

    La valeur saisie (`input`) n'est jamais renvoyée : elle peut contenir un mot de passe et peser plusieurs
    mégaoctets. Restent le type (stable, pour le front), l'emplacement, le message et le contexte.

    Args:
        errors: erreurs Pydantic (`exc.errors()`).

    Returns:
        Liste de {type, loc, field, msg, ctx}.
    """
    formatted: list[dict[str, Any]] = []
    for error in errors:
        ctx = {key: value for key, value in (error.get("ctx") or {}).items() if key != "error"}
        template = _VALIDATION_MESSAGES.get(error.get("type", ""))
        message = error.get("msg", "")
        if template is not None:
            try:
                message = template.format(**ctx)
            except (KeyError, IndexError):
                message = template
        elif message.startswith("Value error, "):
            message = message.removeprefix("Value error, ")  # nos propres ValueError sont déjà en français
        loc = list(error.get("loc", ()))
        field = next((str(part) for part in reversed(loc) if isinstance(part, str)), None)
        formatted.append({"type": error.get("type"), "loc": loc, "field": field, "msg": message, "ctx": ctx})
    return formatted


def _is_invalid_value(exc: DBAPIError) -> bool:
    """Indique si l'erreur de base vient d'une valeur invalide envoyée par le client (SQLSTATE classe 22).

    Args:
        exc: erreur SQLAlchemy.

    Returns:
        True pour une donnée invalide (dépassement, encodage), False pour toute autre erreur.
    """
    if isinstance(exc, DatabaseDataError):
        return True
    cause = getattr(exc.orig, "__cause__", None)
    sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(cause, "sqlstate", None)
    return isinstance(sqlstate, str) and sqlstate.startswith("22")


def register_exception_handlers(app: FastAPI) -> None:
    """Enregistre les gestionnaires d'exceptions globaux.

    Args:
        app: application FastAPI.
    """

    @app.exception_handler(KumakaanError)
    async def handle_business_error(request: Request, exc: KumakaanError) -> JSONResponse:
        """Convertit une erreur métier en réponse JSON (journalisée selon sa gravité).

        Args:
            request: requête en cours.
            exc: erreur levée.

        Returns:
            La réponse d'erreur avec le code HTTP de l'exception.
        """
        log = logger.error if exc.status_code >= 500 and exc.status_code != 501 else logger.warning
        log("erreur_metier", error_code=exc.code, message=exc.message, path=request.url.path)
        return JSONResponse(status_code=exc.status_code, content=_payload(request, exc.code, exc.message, exc.details))

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Convertit une erreur HTTP du framework (404, 405, 401…) au format d'erreur commun.

        Args:
            request: requête en cours.
            exc: erreur HTTP levée par FastAPI ou Starlette.

        Returns:
            La réponse d'erreur, avec le code HTTP et les en-têtes d'origine (WWW-Authenticate, Allow…).
        """
        code, message = _HTTP_ERRORS.get(exc.status_code, ("erreur_http", "La requête n'a pas pu aboutir."))
        return JSONResponse(status_code=exc.status_code, content=_payload(request, code, message), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Convertit une erreur de validation FastAPI en réponse 422 au format standard.

        Args:
            request: requête en cours.
            exc: erreur de validation.

        Returns:
            La réponse 422 détaillant les champs invalides.
        """
        return JSONResponse(
            status_code=422,
            content=_payload(
                request,
                "donnees_invalides",
                "Les données fournies sont invalides.",
                {"errors": _validation_errors(exc.errors())},
            ),
        )

    @app.exception_handler(DBAPIError)
    async def handle_database_error(request: Request, exc: DBAPIError) -> JSONResponse:
        """Filet de sécurité : une valeur refusée par PostgreSQL devient un 422, pas un 500.

        Cas couverts : nombre hors de la plage int64 (identifiant ou offset géant), caractère que la base ne
        sait pas stocker (NUL dans un paramètre d'URL). Les autres erreurs de base (contrainte, connexion)
        restent des 500 journalisés.

        Args:
            request: requête en cours.
            exc: erreur remontée par le pilote de base de données.

        Returns:
            La réponse 422, ou la réponse 500 générique.
        """
        if not _is_invalid_value(exc):
            return await handle_unexpected(request, exc)
        logger.warning("donnee_refusee_par_la_base", path=request.url.path, error=type(exc.orig).__name__)
        return JSONResponse(
            status_code=422,
            content=_payload(request, "donnees_invalides", "Une valeur envoyée est hors des limites acceptées."),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        """Journalise une erreur inattendue et renvoie une réponse 500 sans détail technique.

        Args:
            request: requête en cours.
            exc: exception levée.

        Returns:
            La réponse 500 générique.
        """
        logger.exception("erreur_inattendue", path=request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload(request, "erreur_interne", "Erreur interne du serveur."),
        )
