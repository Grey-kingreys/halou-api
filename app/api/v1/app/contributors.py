"""Ce fichier sert à inscrire un téléphone, gérer le profil, le consentement vocal et le droit de retrait."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import Response

from app.api.dependencies import CurrentContributor, DbSession
from app.core.config import settings
from app.core.exceptions import error_responses
from app.core.rate_limiting import rate_limit
from app.schemas.collection.contributor import (
    ContributorOut,
    ContributorRegister,
    ContributorStatsOut,
    ContributorUpdate,
    RegistrationOut,
)
from app.services.collection.contributor_service import ContributorService


router = APIRouter(tags=["Application : Contributeur"])
Authenticated = error_responses(401)


def _out(contributor) -> dict:
    data = ContributorOut.model_validate(contributor).model_dump()
    data["has_consent_audio"] = bool(contributor.consent_audio_path)
    return data


@router.post(
    "/contributors",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404),
    dependencies=[Depends(rate_limit(settings.DEVICE_REGISTRATION_LIMIT_PER_HOUR, "inscription", 3600))],
)
async def register(payload: ContributorRegister, session: DbSession) -> dict:
    """Première ouverture : langue + consentement (vocal ou bouton vert), le reste est facultatif.

    Aucun nom, téléphone ni e-mail. Le jeton renvoyé n'est donné qu'une fois : le téléphone le garde et
    l'envoie dans `X-Device-Token`.
    """
    contributor, token = await ContributorService(session).register(payload)
    return {"contributor": _out(contributor), "device_token": token}


@router.get("/me", response_model=ContributorOut, responses=Authenticated)
async def get_me(contributor: CurrentContributor) -> dict:
    """Profil du téléphone."""
    return _out(contributor)


@router.patch("/me", response_model=ContributorOut, responses=error_responses(401, 404))
async def update_me(payload: ContributorUpdate, contributor: CurrentContributor, session: DbSession) -> dict:
    """Modifie le profil (langue, âge, genre, région : tout se choisit par icônes)."""
    return _out(await ContributorService(session).update(contributor, payload))


@router.post("/me/consent-audio", response_model=ContributorOut, responses=Authenticated)
async def upload_consent_audio(
    contributor: CurrentContributor, session: DbSession, file: Annotated[UploadFile, File()]
) -> dict:
    """Conserve le « oui » dit à voix haute après l'explication vocale (preuve du consentement)."""
    return _out(await ContributorService(session).save_consent_audio(contributor, file))


@router.get("/me/stats", response_model=ContributorStatsOut, responses=Authenticated)
async def get_my_stats(contributor: CurrentContributor, session: DbSession) -> dict:
    """Compteurs à annoncer à voix haute (« Vous avez donné 12 phrases »)."""
    return await ContributorService(session).stats(contributor)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT, responses=Authenticated)
async def withdraw(contributor: CurrentContributor, session: DbSession) -> Response:
    """Retrait du consentement : toutes les voix sont supprimées du serveur et le jeton cesse de fonctionner."""
    await ContributorService(session).withdraw(contributor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
