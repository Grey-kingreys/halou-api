"""Ce fichier sert à exposer les langues, les listes de choix et le paquet hors connexion d'une langue."""

from fastapi import APIRouter

from app.api.dependencies import DbSession
from app.core.exceptions import error_responses
from app.schemas.collection.language import LanguageOut, LanguagePackOut, ProfileOptionsOut
from app.services.collection.language_service import LanguageService, profile_options


router = APIRouter(tags=["Application : Langues"])


@router.get("/languages", response_model=list[LanguageOut])
async def list_languages(session: DbSession) -> list:
    """Langues ouvertes à la collecte (écran d'accueil : un gros bouton de couleur par langue)."""
    return list(await LanguageService(session).list())


@router.get("/profile-options", response_model=ProfileOptionsOut)
async def get_profile_options() -> dict:
    """Listes de choix (âge, genre, région, raisons d'un « non »…) avec leur icône et leur guide vocal."""
    return profile_options()


@router.get("/languages/{code}/pack", response_model=LanguagePackOut, responses=error_responses(404))
async def get_language_pack(code: str, session: DbSession) -> dict:
    """Paquet hors connexion : guides vocaux de la langue et listes de choix, à garder sur le téléphone.

    L'application le télécharge au premier lancement (ou en Wi-Fi), puis fonctionne sans réseau.
    """
    return await LanguageService(session).pack(code)
