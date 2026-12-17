"""Reward tests (WEB-06, API-12): offers, exchanges, idempotence, refusal with refund, stock and permissions."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

import app.database.models as m
from app.core.constants import PointKind
from app.database.repositories.collection.reward_repository import RedemptionRepository
from app.database.session import session_scope
from app.services.collection.contributor_service import hash_device_token
from tests.conftest import register_challenger, register_device


ADMIN = "/api/v1/admin/rewards"


async def _give_points(headers: dict[str, str], points: int) -> None:
    """Credit a phone with points, as if one of its voices had been validated."""
    async with session_scope() as s:
        contributor = (
            await s.execute(
                select(m.Contributor).where(m.Contributor.token_hash == hash_device_token(headers["X-Device-Token"]))
            )
        ).scalar_one()
        s.add(m.PointEntry(contributor_id=contributor.id, kind=PointKind.RECORDING, points=points))


async def _offer(client: AsyncClient, headers: dict, **changes: object) -> dict:
    payload = {
        "title": "Crédit Orange 5 000 GNF",
        "kind": "credit",
        "operator": "orange",
        "costPoints": 50,
        "displayValue": "5 000 GNF",
        "isActive": True,
    } | changes
    response = await client.post(f"{ADMIN}/offers", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _balance(client: AsyncClient, phone: dict) -> int:
    response = await client.get("/api/v1/me/points", headers=phone)
    assert response.status_code == 200, response.text
    return response.json()["confirmedPoints"]


async def _redeem(client: AsyncClient, phone: dict, offer_id: str, request_id: str | None = None):
    body = {"id": request_id or str(uuid.uuid4()), "offerId": offer_id}
    return await client.post("/api/v1/redemptions", headers=phone, json=body)


async def test_offer_crud_and_active_list(client: AsyncClient, admin_headers: dict) -> None:
    offer = await _offer(client, admin_headers)
    hidden = await _offer(client, admin_headers, title="Data MTN 1 Go", kind="data", operator="mtn", isActive=False)
    assert offer["sortOrder"] == 1 and hidden["sortOrder"] == 2 and offer["stock"] is None

    phone = await register_device(client)
    listed = await client.get("/api/v1/rewards", headers=phone)
    assert listed.status_code == 200
    assert [o["id"] for o in listed.json()] == [offer["id"]] and listed.json()[0]["inStock"] is True

    changed = await client.patch(
        f"{ADMIN}/offers/{hidden['id']}", headers=admin_headers, json={"isActive": True, "stock": 3}
    )
    assert changed.status_code == 200 and changed.json()["isActive"] is True and changed.json()["stock"] == 3
    refused_null = await client.patch(f"{ADMIN}/offers/{hidden['id']}", headers=admin_headers, json={"title": None})
    assert refused_null.status_code == 422
    assert len((await client.get("/api/v1/rewards", headers=phone)).json()) == 2

    all_offers = await client.get(f"{ADMIN}/offers", headers=admin_headers)
    assert [o["title"] for o in all_offers.json()] == ["Crédit Orange 5 000 GNF", "Data MTN 1 Go"]

    deleted = await client.delete(f"{ADMIN}/offers/{hidden['id']}", headers=admin_headers)
    assert deleted.status_code == 204

    journal = (await client.get("/api/v1/admin/audit-logs", headers=admin_headers, params={"limit": 50})).json()
    actions = [(e["module"], e["action"]) for e in journal["items"] if e["module"] == "Récompenses"]
    assert ("Récompenses", "Création") in actions
    assert ("Récompenses", "Modification") in actions
    assert ("Récompenses", "Suppression") in actions


async def test_redemption_debits_and_is_idempotent(client: AsyncClient, admin_headers: dict) -> None:
    offer = await _offer(client, admin_headers)
    phone = await register_challenger(client)
    await _give_points(phone, 120)
    assert await _balance(client, phone) == 120

    request_id = str(uuid.uuid4())
    first = await _redeem(client, phone, offer["id"], request_id)
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["result"] == "accepte" and body["confirmedPoints"] == 70
    assert body["redemption"]["status"] == "en_attente" and body["redemption"]["points"] == 50
    assert await _balance(client, phone) == 70

    again = await _redeem(client, phone, offer["id"], request_id)
    assert again.status_code == 200 and again.json()["result"] == "deja_recu"
    assert again.json()["redemption"]["id"] == request_id
    assert await _balance(client, phone) == 70

    # Same identifier for another offer, or from another phone: refused, nothing debited
    other = await _offer(client, admin_headers, title="Data Cellcom 500 Mo", kind="data", operator="cellcom")
    reused = await _redeem(client, phone, other["id"], request_id)
    assert reused.status_code == 409
    stranger = await register_challenger(client)
    await _give_points(stranger, 100)
    stolen = await _redeem(client, stranger, offer["id"], request_id)
    assert stolen.status_code == 409
    assert await _balance(client, stranger) == 100


async def test_same_identifier_sent_at_once_by_two_accounts_is_a_conflict(
    client: AsyncClient, admin_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    offer = await _offer(client, admin_headers, stock=5)
    first, second = await register_challenger(client), await register_challenger(client)
    await _give_points(first, 100)
    await _give_points(second, 100)
    request_id = str(uuid.uuid4())
    assert (await _redeem(client, first, offer["id"], request_id)).status_code == 201

    # The second request does not see the first one yet (both checked before either was written)
    async def not_seen_yet(self: RedemptionRepository, redemption_id: str) -> None:
        return None

    monkeypatch.setattr(RedemptionRepository, "get", not_seen_yet)
    clash = await _redeem(client, second, offer["id"], request_id)
    monkeypatch.undo()
    assert clash.status_code == 409, clash.text
    assert clash.json()["error"]["code"] == "conflit"
    assert await _balance(client, second) == 100
    offers = (await client.get(f"{ADMIN}/offers", headers=admin_headers)).json()
    assert next(o for o in offers if o["id"] == offer["id"])["stock"] == 4


async def test_redemption_refused_when_balance_too_low(client: AsyncClient, admin_headers: dict) -> None:
    offer = await _offer(client, admin_headers, costPoints=50)
    phone = await register_challenger(client)
    await _give_points(phone, 60)
    assert (await _redeem(client, phone, offer["id"])).status_code == 201
    second = await _redeem(client, phone, offer["id"])
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "points_insuffisants"
    assert second.json()["error"]["details"] == {"confirmedPoints": 10, "costPoints": 50}
    assert await _balance(client, phone) == 10


async def test_redemption_requires_an_account_an_active_offer_and_stock(
    client: AsyncClient, admin_headers: dict
) -> None:
    offer = await _offer(client, admin_headers, stock=1)
    simple = await register_device(client)
    await _give_points(simple, 500)
    no_account = await _redeem(client, simple, offer["id"])
    assert no_account.status_code == 403 and no_account.json()["error"]["code"] == "compte_requis"

    phone = await register_challenger(client)
    await _give_points(phone, 500)
    unknown = await _redeem(client, phone, str(uuid.uuid4()))
    assert unknown.status_code == 404

    assert (await _redeem(client, phone, offer["id"])).status_code == 201
    empty = await _redeem(client, phone, offer["id"])
    assert empty.status_code == 409
    assert empty.json()["error"] == empty.json()["error"] | {"code": "offre_indisponible"}
    assert empty.json()["error"]["details"]["reason"] == "stock_epuise"
    listed = (await client.get("/api/v1/rewards", headers=phone)).json()
    assert listed[0]["inStock"] is False

    inactive = await _offer(client, admin_headers, title="Autre offre", kind="autre", operator=None, isActive=False)
    off = await _redeem(client, phone, inactive["id"])
    assert off.status_code == 409 and off.json()["error"]["details"]["reason"] == "inactive"
    assert await _balance(client, phone) == 450


async def test_refusal_gives_points_back_and_restocks(client: AsyncClient, admin_headers: dict) -> None:
    offer = await _offer(client, admin_headers, stock=1)
    phone = await register_challenger(client)
    await _give_points(phone, 80)
    made = (await _redeem(client, phone, offer["id"])).json()["redemption"]
    assert await _balance(client, phone) == 30

    pending = await client.get(f"{ADMIN}/redemptions", headers=admin_headers, params={"status": "en_attente"})
    assert pending.status_code == 200 and pending.json()["total"] == 1
    assert pending.json()["items"][0]["phoneMasked"] is None  # test accounts have an email only

    refused = await client.post(
        f"{ADMIN}/redemptions/{made['id']}/decision",
        headers=admin_headers,
        json={"status": "refusee", "note": "Numéro injoignable."},
    )
    assert refused.status_code == 200, refused.text
    assert refused.json()["status"] == "refusee" and refused.json()["decidedByName"] == "Admin Test"
    assert await _balance(client, phone) == 80
    assert (await client.get(f"{ADMIN}/offers", headers=admin_headers)).json()[0]["stock"] == 1

    again = await client.post(
        f"{ADMIN}/redemptions/{made['id']}/decision", headers=admin_headers, json={"status": "servie"}
    )
    assert again.status_code == 409
    assert await _balance(client, phone) == 80

    served = (await _redeem(client, phone, offer["id"])).json()["redemption"]
    done = await client.post(
        f"{ADMIN}/redemptions/{served['id']}/decision", headers=admin_headers, json={"status": "servie"}
    )
    assert done.status_code == 200 and done.json()["status"] == "servie"
    assert await _balance(client, phone) == 30
    bad = await client.post(
        f"{ADMIN}/redemptions/{served['id']}/decision", headers=admin_headers, json={"status": "en_attente"}
    )
    assert bad.status_code == 422

    async with session_scope() as s:
        kinds = sorted(
            (await s.execute(select(m.PointEntry.kind).where(m.PointEntry.redemption_id.is_not(None)))).scalars()
        )
    assert kinds == ["echange", "echange", "remboursement"]

    journal = (await client.get("/api/v1/admin/audit-logs", headers=admin_headers, params={"limit": 50})).json()
    statuses = [e for e in journal["items"] if e["module"] == "Récompenses" and e["action"] == "Changement de statut"]
    assert len(statuses) == 2


async def test_rewards_permissions(
    client: AsyncClient, admin_headers: dict, linguist_headers: dict, analyst_headers: dict
) -> None:
    offer = await _offer(client, admin_headers)
    for headers in (linguist_headers, analyst_headers):
        assert (await client.get(f"{ADMIN}/offers", headers=headers)).status_code == 403
        assert (await client.get(f"{ADMIN}/redemptions", headers=headers)).status_code == 403
        denied = await client.patch(f"{ADMIN}/offers/{offer['id']}", headers=headers, json={"isActive": False})
        assert denied.status_code == 403
    assert (await client.get(f"{ADMIN}/offers")).status_code == 401
    assert (await client.get("/api/v1/rewards")).status_code == 401

    phone = await register_challenger(client)
    await _give_points(phone, 100)
    made = (await _redeem(client, phone, offer["id"])).json()["redemption"]
    decided = await client.post(
        f"{ADMIN}/redemptions/{made['id']}/decision", headers=linguist_headers, json={"status": "refusee"}
    )
    assert decided.status_code == 403
    assert await _balance(client, phone) == 50

    # The offer has a request: it can be turned off, not deleted
    assert (await client.delete(f"{ADMIN}/offers/{offer['id']}", headers=admin_headers)).status_code == 409


async def test_my_redemptions_lists_the_whole_account_newest_first_and_only_its_own(
    client: AsyncClient, admin_headers: dict
) -> None:
    from tests.integration.api.test_once_per_person import second_device

    offer = await _offer(client, admin_headers, costPoints=10)
    first = await register_challenger(client)
    other_device = await second_device(client, first)
    stranger = await register_challenger(client)
    for phone in (first, stranger):
        await _give_points(phone, 100)
    older, newer, theirs = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    assert (await _redeem(client, first, offer["id"], older)).status_code == 201
    assert (await _redeem(client, other_device, offer["id"], newer)).status_code == 201
    assert (await _redeem(client, stranger, offer["id"], theirs)).status_code == 201

    for phone in (first, other_device):
        response = await client.get("/api/v1/me/redemptions", headers=phone)
        assert response.status_code == 200, response.text
        rows = response.json()
        assert [r["id"] for r in rows] == [newer, older]  # newest first, the stranger's request never shows
        assert set(rows[0]) == {
            "id",
            "offerId",
            "offerTitle",
            "displayValue",
            "points",
            "status",
            "createdAt",
            "decidedAt",
        }
        assert rows[0]["status"] == "en_attente" and rows[0]["decidedAt"] is None and rows[0]["points"] == 10

    decided = await client.post(
        f"{ADMIN}/redemptions/{older}/decision",
        headers=admin_headers,
        json={"status": "refusee", "note": "Stock épuisé"},
    )
    assert decided.status_code == 200, decided.text
    mine = (await client.get("/api/v1/me/redemptions", headers=first)).json()
    refused = next(r for r in mine if r["id"] == older)
    assert refused["status"] == "refusee" and refused["decidedAt"] and "decisionNote" not in refused


async def test_my_redemptions_is_limited_to_the_last_fifty(client: AsyncClient, admin_headers: dict) -> None:
    offer = await _offer(client, admin_headers, costPoints=1)
    phone = await register_challenger(client)
    await _give_points(phone, 100)
    async with session_scope() as s:
        contributor = (
            await s.execute(
                select(m.Contributor).where(m.Contributor.token_hash == hash_device_token(phone["X-Device-Token"]))
            )
        ).scalar_one()
        for _ in range(55):
            s.add(
                m.Redemption(
                    contributor_id=contributor.id,
                    account_id=contributor.account_id,
                    offer_id=offer["id"],
                    offer_title="x",
                    display_value="x",
                    points=1,
                )
            )
    assert len((await client.get("/api/v1/me/redemptions", headers=phone)).json()) == 50


async def test_my_redemptions_needs_an_account(client: AsyncClient, seeded: None) -> None:
    response = await client.get("/api/v1/me/redemptions", headers=await register_device(client))
    assert response.status_code == 403 and response.json()["error"]["code"] == "compte_requis"
