"""Ce fichier sert à gérer les langues et leurs guides vocaux depuis le back-office."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import Response

from app.api.dependencies import DbSession, require
from app.core.authentication import AuthenticatedUser
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.language import LanguageAdminOut, LanguageCreate, LanguageUpdate, VoiceGuideOut
from app.services.collection.language_service import LanguageService


router = APIRouter(prefix="/languages", tags=["Administration : Langues"], responses=error_responses(401, 403))
Reader = Annotated[AuthenticatedUser, Depends(require(Permission.DASHBOARD_READ))]
Manager = Annotated[AuthenticatedUser, Depends(require(Permission.LANGUAGES_MANAGE))]


@router.get("", response_model=list[LanguageAdminOut])
async def list_languages(_: Reader, session: DbSession) -> list:
    """Toutes les langues, actives ou non."""
    return list(await LanguageService(session).list(active_only=False))


@router.post(
    "", response_model=LanguageAdminOut, status_code=status.HTTP_201_CREATED, responses=error_responses(409, 422)
)
async def create_language(payload: LanguageCreate, user: Manager, session: DbSession) -> object:
    """Ajoute une langue (code ISO 639-3, ex. « kpe » pour le kpelle), en brouillon par défaut.

    L'ouvrir (`isActive: true`) demande l'audio de son nom : 422 avec `details.missing` sinon.
    """
    return await LanguageService(session).create(payload, user)


@router.patch("/{code}", response_model=LanguageAdminOut, responses=error_responses(404, 422))
async def update_language(code: str, payload: LanguageUpdate, user: Manager, session: DbSession) -> object:
    """Modifie une langue ; `isActive: false` ferme la collecte sans rien supprimer ; `isActive: true` exige l'audio du nom."""
    return await LanguageService(session).update(code, payload, user)


@router.put("/{code}/name-audio", response_model=LanguageAdminOut, responses=error_responses(404, 422))
async def put_name_audio(
    code: str,
    user: Manager,
    session: DbSession,
    file: Annotated[UploadFile, File(description="Le nom de la langue, dit dans la langue par un locuteur natif.")],
) -> object:
    """Téléverse ou remplace l'audio du nom de la langue (obligatoire pour ouvrir la langue)."""
    return await LanguageService(session).put_name_audio(code, file, user)


@router.delete("/{code}/name-audio", response_model=LanguageAdminOut, responses=error_responses(404, 422))
async def delete_name_audio(code: str, user: Manager, session: DbSession) -> object:
    """Retire l'audio du nom (refusé tant que la langue est ouverte)."""
    return await LanguageService(session).delete_name_audio(code, user)


@router.get("/{code}/voice-guides", response_model=list[VoiceGuideOut], responses=error_responses(404))
async def list_voice_guides(code: str, _: Reader, session: DbSession) -> list:
    """Guides vocaux enregistrés pour une langue."""
    return list(await LanguageService(session).list_guides(code))


@router.put("/{code}/voice-guides/{key}", response_model=VoiceGuideOut, responses=error_responses(404))
async def put_voice_guide(
    code: str,
    key: str,
    user: Manager,
    session: DbSession,
    file: Annotated[UploadFile, File(description="Phrase dite par un locuteur natif.")],
    transcript: Annotated[str | None, Form(max_length=1000)] = None,
) -> object:
    """Téléverse ou remplace un guide vocal (clés : voir `voiceGuideKeys` de GET /profile-options)."""
    return await LanguageService(session).put_guide(code, key, file, transcript, user)


@router.delete("/{code}/voice-guides/{key}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(404))
async def delete_voice_guide(code: str, key: str, user: Manager, session: DbSession) -> Response:
    """Supprime un guide vocal."""
    await LanguageService(session).delete_guide(code, key, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
