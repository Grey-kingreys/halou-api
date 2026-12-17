"""Ce fichier sert à passer en mode Challenger (compte par téléphone ou email) et à lire ses points."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import CurrentChallengerContributor, CurrentContributor, DbSession
from app.api.v1.app.contributors import _out
from app.core.exceptions import error_responses
from app.core.rate_limiting import rate_limit
from app.schemas.collection.challenger import (
    ChallengerConfirmIn,
    ChallengerOut,
    ChallengerProfileIn,
    ChallengerTargetIn,
    CodeRequestOut,
    LeaderboardOut,
    PointsOut,
)
from app.schemas.collection.contributor import ContributorOut
from app.services.collection.challenger_service import ChallengerService
from app.services.collection.points_service import PointsService


router = APIRouter(tags=["Application : Challenger"], responses=error_responses(401))


@router.post(
    "/me/challenger/code",
    response_model=CodeRequestOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(422, 429, 502),
    dependencies=[Depends(rate_limit(10, "code-challenger", 3600))],
)
async def request_challenger_code(
    payload: ChallengerTargetIn, contributor: CurrentContributor, session: DbSession
) -> dict:
    """Demande un code de confirmation pour un numéro de téléphone ou une adresse email.

    Par email, le message part vraiment (Mailpit en développement). Par SMS, l'envoi est simulé : le code est
    journalisé, et renvoyé dans `devCode` seulement quand le serveur tourne avec ENVIRONMENT=development.
    """
    service = ChallengerService(session)
    channel, target = service.normalize(payload.phone, payload.email)
    return await service.request_code(contributor, channel, target)


@router.post("/me/challenger/confirm", response_model=ChallengerOut, responses=error_responses(409, 422, 429))
async def confirm_challenger(payload: ChallengerConfirmIn, contributor: CurrentContributor, session: DbSession) -> dict:
    """Confirme le code : le téléphone passe en mode Challenger.

    Si ce numéro ou cette email appartient déjà à un compte Challenger, le téléphone rejoint ce compte et
    `joinedExistingAccount` vaut true : les contributions des deux téléphones sont gardées. Un code faux répond
    `code_invalide`, un code périmé `code_expire`, trop d'essais `trop_d_essais`.
    """
    service = ChallengerService(session)
    channel, target = service.normalize(payload.phone, payload.email)
    contributor, joined = await service.confirm(contributor, channel, target, payload.code)
    return {
        "contributor": _out(contributor),
        "joined_existing_account": joined,
        "profile_complete": contributor.profile_complete,
    }


@router.put("/me/profile", response_model=ContributorOut, responses=error_responses(403, 422))
async def save_challenger_profile(
    payload: ChallengerProfileIn, contributor: CurrentChallengerContributor, session: DbSession
) -> dict:
    """Enregistre le nom, la tranche d'âge, le genre et la région du compte Challenger.

    Le profil suit la personne sur ses autres téléphones. Les valeurs de `ageRange`, `gender` et `region` sont
    celles de `GET /profile-options`. Un téléphone sans compte reçoit `compte_requis` (403).
    """
    return _out(await ChallengerService(session).save_profile(contributor, payload))


@router.get("/me/points", response_model=PointsOut)
async def get_my_points(contributor: CurrentContributor, session: DbSession) -> dict:
    """Points confirmés ou en attente, série de jours et bonus (à annoncer à voix haute)."""
    return await PointsService(session).summary(contributor)


@router.get("/me/leaderboard", response_model=LeaderboardOut, responses=error_responses(403))
async def get_leaderboard(
    contributor: CurrentChallengerContributor,
    session: DbSession,
    period: Annotated[
        Literal["week", "all"], Query(description="`week` : depuis lundi 00h ; `all` : depuis toujours.")
    ] = "week",
) -> dict:
    """Classement des Challengers par points confirmés : les 10 premiers et votre place.

    Tous les comptes Challenger sont classés, y compris avec 0 point. Les noms sont raccourcis (« Mariama D. »).
    Un téléphone sans compte reçoit `compte_requis` (403).
    """
    return await PointsService(session).leaderboard(contributor, period)
