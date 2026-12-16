"""Show the reward offers and record the point exchange requests of Challengers (simulated in the demo)."""

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.api.dependencies import CurrentChallengerContributor, CurrentContributor, DbSession
from app.core.constants import SyncResult
from app.core.exceptions import error_responses
from app.schemas.collection.reward import RedemptionIn, RedemptionOut, RedemptionReceipt, RewardOfferOut
from app.services.collection.reward_service import RewardService


router = APIRouter(tags=["Application : Récompenses"], responses=error_responses(401))


@router.get("/rewards", response_model=list[RewardOfferOut])
async def list_rewards(_: CurrentContributor, session: DbSession) -> list:
    """Offers that points can be exchanged for, in display order (`inStock: false` once the stock is used up)."""
    return list(await RewardService(session).active_offers())


@router.get("/me/redemptions", response_model=list[RedemptionOut], responses=error_responses(403))
async def list_my_redemptions(contributor: CurrentChallengerContributor, session: DbSession) -> list:
    """My last 50 exchange requests (all the phones of my account), newest first.

    `status`: en_attente, servie or refusee (see the exchange statuses). The administrator's note is not shown.
    A phone without account gets `compte_requis` (403).
    """
    return list(await RewardService(session).my_requests(contributor))


@router.post(
    "/redemptions",
    response_model=RedemptionReceipt,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": RedemptionReceipt, "description": "Déjà reçue (renvoi) : rien n'est débité."}}
    | error_responses(403, 404, 409, 422),
)
async def request_redemption(
    payload: RedemptionIn, contributor: CurrentContributor, session: DbSession
) -> JSONResponse:
    """Exchange confirmed points for an offer. The points are debited at once and given back if the request is refused.

    Reserved to Challenger accounts (403 `compte_requis`). Refused with 409 `points_insuffisants` when the balance is
    too low, 409 `offre_indisponible` when the offer is turned off or out of stock. Sending the same `id` again is
    safe: 200 `deja_recu`, nothing is debited twice.
    """
    receipt = await RewardService(session).request(contributor, str(payload.id), payload.offer_id)
    body = RedemptionReceipt.model_validate(receipt).model_dump(mode="json", by_alias=True)
    code = status.HTTP_201_CREATED if receipt["result"] == SyncResult.ACCEPTED else status.HTTP_200_OK
    return JSONResponse(status_code=code, content=body)
