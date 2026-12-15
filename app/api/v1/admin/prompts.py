"""Ce fichier sert à gérer les missions depuis le back-office (WEB-03 : image, consigne audio par langue, quota)."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import ContentStatus, PromptKind
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.schemas.collection.prompt import PromptCreate, PromptOut, PromptUpdate, StatusChange
from app.schemas.common.base import Page
from app.services.collection.prompt_service import PromptService


router = APIRouter(prefix="/prompts", tags=["Administration : Missions"], responses=error_responses(401, 403))
Reader = Annotated[AuthenticatedUser, Depends(require(Permission.PROMPTS_READ))]
Writer = Annotated[AuthenticatedUser, Depends(require(Permission.PROMPTS_WRITE))]
Publisher = Annotated[AuthenticatedUser, Depends(require(Permission.PROMPTS_PUBLISH))]


@router.get("", response_model=Page[PromptOut])
async def list_prompts(
    _: Reader,
    session: DbSession,
    page: Pagination,
    language_code: str | None = Query(None, alias="languageCode"),
    kind: PromptKind | None = None,
    theme: str | None = None,
    status_filter: ContentStatus | None = Query(None, alias="status"),
    search: str | None = Query(None, max_length=100, description="Dans le texte de la langue ou la traduction"),
) -> dict:
    """Missions, filtrées et paginées (`languageCode` : missions disponibles dans cette langue)."""
    repo = PromptRepository(session)
    stmt = repo.admin_query(language_code=language_code, kind=kind, theme=theme, status=status_filter, search=search)
    items, total = await repo.paginate(stmt, offset=page.offset, limit=page.limit)
    return {"items": items, "total": total, "offset": page.offset, "limit": page.limit}


@router.post("", response_model=PromptOut, status_code=status.HTTP_201_CREATED, responses=error_responses(404))
async def create_prompt(payload: PromptCreate, user: Writer, session: DbSession) -> object:
    """Crée une mission en brouillon ; téléverser ensuite son image et sa consigne audio dans chaque langue."""
    return await PromptService(session).create(payload, user)


@router.get("/{prompt_id}", response_model=PromptOut, responses=error_responses(404))
async def get_prompt(prompt_id: str, _: Reader, session: DbSession) -> object:
    """Détail d'une mission et de ses consignes par langue."""
    return await PromptRepository(session).get_or_404(prompt_id)


@router.patch("/{prompt_id}", response_model=PromptOut, responses=error_responses(404))
async def update_prompt(prompt_id: str, payload: PromptUpdate, user: Writer, session: DbSession) -> object:
    """Modifie une mission (type, thème, texte français, quota par langue)."""
    return await PromptService(session).update(prompt_id, payload, user)


@router.put("/{prompt_id}/image", response_model=PromptOut, responses=error_responses(404))
async def upload_prompt_image(
    prompt_id: str, user: Writer, session: DbSession, file: Annotated[UploadFile, File()]
) -> object:
    """Téléverse l'image de la mission, commune à toutes les langues (JPEG, PNG ou WebP)."""
    return await PromptService(session).put_image(prompt_id, file, user)


@router.put("/{prompt_id}/audios/{language_code}", response_model=PromptOut, responses=error_responses(404))
async def upload_prompt_audio(
    prompt_id: str,
    language_code: str,
    user: Writer,
    session: DbSession,
    file: Annotated[UploadFile, File(description="Consigne dite par un locuteur natif.")],
    text_native: Annotated[str | None, Form(alias="textNative", max_length=2000)] = None,
) -> object:
    """Téléverse ou remplace la consigne audio de la mission dans une langue (la rend disponible dans cette langue)."""
    return await PromptService(session).put_audio(prompt_id, language_code, file, text_native, user)


@router.delete("/{prompt_id}/audios/{language_code}", response_model=PromptOut, responses=error_responses(404, 409))
async def delete_prompt_audio(prompt_id: str, language_code: str, user: Writer, session: DbSession) -> object:
    """Retire une langue de la mission (si aucune voix n'a encore été reçue dans cette langue)."""
    return await PromptService(session).delete_audio(prompt_id, language_code, user)


@router.post("/{prompt_id}/status", response_model=PromptOut, responses=error_responses(404, 409))
async def change_prompt_status(prompt_id: str, payload: StatusChange, user: Publisher, session: DbSession) -> object:
    """Publie (envoie sur les téléphones), dépublie ou archive une mission."""
    return await PromptService(session).change_status(prompt_id, payload.status, user)


@router.delete("/{prompt_id}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(404, 409))
async def delete_prompt(prompt_id: str, user: Writer, session: DbSession) -> Response:
    """Supprime une mission qui n'a encore aucune voix."""
    await PromptService(session).delete(prompt_id, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
