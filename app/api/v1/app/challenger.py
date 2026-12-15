"""Ce fichier sert au mode Challenger : code de confirmation, ouverture ou rattachement du compte, points."""

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from app.api.dependencies import CurrentContributor, DbSession
from app.core.exceptions import error_responses
from app.core.rate_limiting import rate_limit
from app.schemas.collection.challenger import AccountOut, CodeRequest, CodeSent, CodeVerify, RewardsOut
from app.services.collection.challenger_service import ChallengerService
from app.services.collection.reward_service import RewardService


router = APIRouter(tags=["Application : Challenger"], responses=error_responses(401))

_CODE_ERRORS = {
    "code_invalide": "Code incorrect.",
    "code_expire": "Code expiré : demandez-en un nouveau.",
    "code_deja_utilise": "Ce code a déjà servi.",
    "trop_d_essais": "Trop d'essais : demandez un nouveau code.",
}


@router.post(
    "/challenger/code",
    response_model=CodeSent,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(409, 429),
    dependencies=[Depends(rate_limit(10, "code-challenger", 3600))],
)
async def send_code(payload: CodeRequest, contributor: CurrentContributor, session: DbSession) -> dict:
    """Envoie un code à 6 chiffres par SMS (par défaut) ou par e-mail (CHA-02, API-09).

    En démo le SMS est simulé : `devCode` contient le code (jamais en production).
    """
    return await ChallengerService(session).send(
        contributor, phone=payload.phone, email=str(payload.email or "") or None
    )


@router.post("/challenger/verify", response_model=AccountOut, responses=error_responses(404, 422))
async def verify_code(
    payload: CodeVerify, request: Request, contributor: CurrentContributor, session: DbSession
) -> object:
    """Vérifie le code puis ouvre le compte sur ce téléphone, ou le rattache au compte existant (API-10).

    Les voix, votes et points faits sans compte sont gardés : en cas de rattachement, ils passent au compte.
    5 essais par code, 10 minutes de validité.
    """
    service = ChallengerService(session)
    challenge, error = await service.check(contributor, payload.challenge_id, payload.code)
    if challenge is None:
        # Réponse construite ici (et non une exception) : l'essai raté doit être enregistré, pas annulé
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": error,
                    "message": _CODE_ERRORS[error],
                    "details": {"field": "code"},
                    "correlation_id": getattr(request.state, "correlation_id", None),
                }
            },
        )
    account, result, merged = await service.open_account(contributor, challenge)
    from app.api.v1.app.contributors import _out

    return {"result": result, "contributor": _out(account), "merged": merged or None}


@router.get("/me/rewards", response_model=RewardsOut)
async def get_my_rewards(contributor: CurrentContributor, session: DbSession) -> dict:
    """Points confirmés, points en attente, série de jours et derniers mouvements (CHA-05 à CHA-07)."""
    return await RewardService(session).summary(contributor)
