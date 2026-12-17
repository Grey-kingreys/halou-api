"""Tests du classement Challenger : ordre, égalités, semaine ou depuis toujours, noms protégés."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.core.rate_limiting import rate_limiter
from app.database import models as m
from app.database.session import session_scope
from app.services.collection.points_service import week_start
from tests.conftest import register_challenger, register_device


URL = "/api/v1/me/leaderboard"


async def challenger(client: AsyncClient, name: str | None) -> tuple[dict, str]:
    """Téléphone Challenger avec le nom donné ; renvoie ses en-têtes et l'id de son compte."""
    headers = await register_challenger(client)
    contributor_id = (await client.get("/api/v1/me", headers=headers)).json()["id"]
    async with session_scope() as s:
        contributor = (await s.execute(select(m.Contributor).where(m.Contributor.id == contributor_id))).scalar_one()
        account = await s.get(m.Account, contributor.account_id)
        account.display_name = name
        return headers, account.id


async def give(client: AsyncClient, headers: dict, points: int, when: datetime | None = None) -> None:
    """Crédite des points à ce téléphone, à la date donnée (maintenant par défaut)."""
    contributor_id = (await client.get("/api/v1/me", headers=headers)).json()["id"]
    when = when or datetime.now(UTC)
    recording_id = str(uuid.uuid4())
    async with session_scope() as s:
        s.add(
            m.Recording(
                id=recording_id,
                contributor_id=contributor_id,
                language_code="fuf",
                mime_type="audio/wav",
                size_bytes=1,
                duration_ms=1500,
                checksum_sha256="0" * 64,
                recorded_at=when,
                received_at=when,
            )
        )
        await s.flush()
        s.add(
            m.PointEntry(
                contributor_id=contributor_id,
                recording_id=recording_id,
                kind="enregistrement",
                points=points,
                created_at=when,
            )
        )


async def board(client: AsyncClient, headers: dict, period: str | None = None) -> dict:
    response = await client.get(URL, headers=headers, params={"period": period} if period else None)
    assert response.status_code == 200, response.text
    return response.json()


async def test_ranking_order_names_and_is_me(client: AsyncClient, seeded: None) -> None:
    first, _ = await challenger(client, "Mariama Binta Diallo")
    second, _ = await challenger(client, "Ibrahima")
    third, _ = await challenger(client, None)
    nobody, _ = await challenger(client, "Zéro Point")
    await give(client, first, 30)
    await give(client, second, 20)
    await give(client, third, 10)
    data = await board(client, second)
    assert data["period"] == "week"
    assert [(e["rank"], e["points"], e["isMe"]) for e in data["entries"]] == [
        (1, 30, False),
        (2, 20, True),
        (3, 10, False),
        (4, 0, False),  # an account without point is on the board too
    ]
    assert data["entries"][0]["name"] == "Mariama D."
    assert data["entries"][1]["name"] == "Ibrahima"
    assert data["entries"][2]["name"].startswith("Contributeur ")
    assert data["me"] == {"rank": 2, "name": "Ibrahima", "points": 20}
    assert set(data["entries"][0]) == {"rank", "name", "points", "isMe"}
    # Everyone is on the board: the account without point comes last, and `me` is always filled (0 point).
    assert [(e["name"], e["points"], e["rank"]) for e in data["entries"]][-1] == ("Zéro P.", 0, 4)
    assert (await board(client, nobody))["me"] == {"rank": 4, "name": "Zéro P.", "points": 0}


async def test_ties_share_the_rank_and_earliest_comes_first(client: AsyncClient, seeded: None) -> None:
    a, _ = await challenger(client, "Aïssatou Bah")
    b, _ = await challenger(client, "Boubacar Sow")
    c, _ = await challenger(client, "Camara Fanta")
    now = datetime.now(UTC)
    await give(client, b, 10, now - timedelta(minutes=5))
    await give(client, a, 10, now - timedelta(minutes=1))
    await give(client, c, 4)
    data = await board(client, c)
    assert [(e["rank"], e["name"]) for e in data["entries"]] == [
        (1, "Boubacar S."),
        (1, "Aïssatou B."),
        (3, "Camara F."),
    ]
    assert data["me"]["rank"] == 3
    assert (await board(client, a))["me"]["rank"] == 1


async def test_week_only_counts_since_monday_and_all_counts_everything(client: AsyncClient, seeded: None) -> None:
    old, _ = await challenger(client, "Vieux Compte")
    recent, _ = await challenger(client, "Récent Compte")
    last_week = week_start(datetime.now(UTC)) - timedelta(days=1)
    await give(client, old, 50, last_week)
    await give(client, recent, 10)
    week = await board(client, recent)
    # Changed behaviour: `me` used to be null without point in the period, it is now always given (0 point).
    assert (await board(client, old, "week"))["me"] == {"rank": 2, "name": "Vieux C.", "points": 0}
    assert [(e["name"], e["points"]) for e in week["entries"]] == [("Récent C.", 10), ("Vieux C.", 0)]
    everything = await board(client, recent, "all")
    assert everything["period"] == "all"
    assert [(e["name"], e["points"]) for e in everything["entries"]] == [("Vieux C.", 50), ("Récent C.", 10)]


async def test_only_top_ten_but_me_is_always_given(client: AsyncClient, seeded: None) -> None:
    last = None
    for i in range(12):
        rate_limiter.reset()  # device registration is limited per hour
        headers, _ = await challenger(client, f"Personne Numero{i}")
        await give(client, headers, 100 - i)
        last = headers
    data = await board(client, last)
    assert len(data["entries"]) == 10 and not any(e["isMe"] for e in data["entries"])
    assert data["me"]["rank"] == 12 and data["me"]["points"] == 89


async def test_points_of_all_phones_of_an_account_add_up(client: AsyncClient, seeded: None) -> None:
    headers, account_id = await challenger(client, "Deux Telephones")
    other = await register_device(client)
    other_id = (await client.get("/api/v1/me", headers=other)).json()["id"]
    async with session_scope() as s:
        contributor = (await s.execute(select(m.Contributor).where(m.Contributor.id == other_id))).scalar_one()
        contributor.account_id = account_id
    await give(client, headers, 10)
    await give(client, other, 2)
    assert (await board(client, headers))["me"]["points"] == 12


async def test_phone_without_account_gets_compte_requis(client: AsyncClient, device: dict) -> None:
    response = await client.get(URL, headers=device)
    assert response.status_code == 403 and response.json()["error"]["code"] == "compte_requis"


async def test_week_start_is_a_monday_midnight_local() -> None:
    start = week_start(datetime(2026, 12, 16, 13, 0, tzinfo=UTC))
    assert (start.weekday(), start.hour, start.minute) == (0, 0, 0) and settings.TIMEZONE == "Africa/Conakry"


async def test_spending_points_on_a_reward_does_not_lower_the_rank(client: AsyncClient, seeded: None) -> None:
    rate_limiter.reset()
    spender, _ = await challenger(client, "Aissatou Bah")
    other, _ = await challenger(client, "Mamadou Sow")
    await give(client, spender, 30)
    await give(client, other, 20)
    spender_id = (await client.get("/api/v1/me", headers=spender)).json()["id"]
    async with session_scope() as s:
        # An exchange debits 25 points, a refused one gives them back: neither is an earned point.
        s.add(m.PointEntry(contributor_id=spender_id, kind="echange", points=-25))
        s.add(m.PointEntry(contributor_id=spender_id, kind="remboursement", points=5))

    data = await board(client, spender, "all")
    assert [(e["name"], e["points"]) for e in data["entries"]] == [("Aissatou B.", 30), ("Mamadou S.", 20)]
    assert data["me"]["rank"] == 1


async def test_zero_point_accounts_are_ranked_by_creation_date_and_share_the_rank(
    client: AsyncClient, seeded: None
) -> None:
    scorer, _ = await challenger(client, "Premier Score")
    _older, older_id = await challenger(client, "Ancien Zero")
    newer, newer_id = await challenger(client, "Nouveau Zero")
    async with session_scope() as s:
        (await s.get(m.Account, older_id)).created_at = datetime(2026, 1, 1, tzinfo=UTC)
        (await s.get(m.Account, newer_id)).created_at = datetime(2026, 6, 1, tzinfo=UTC)
    await give(client, scorer, 5)
    data = await board(client, newer)
    assert [(e["rank"], e["name"], e["points"]) for e in data["entries"]] == [
        (1, "Premier S.", 5),
        (2, "Ancien Z.", 0),
        (2, "Nouveau Z.", 0),  # competition ranking: ties share the rank
    ]
    assert data["me"] == {"rank": 2, "name": "Nouveau Z.", "points": 0}


async def test_account_without_any_device_is_not_on_the_board(client: AsyncClient, seeded: None) -> None:
    caller, _ = await challenger(client, "Seul Visible")
    async with session_scope() as s:
        s.add(m.Account(email="orphan@test.gn", display_name="Sans Telephone"))
    assert [e["name"] for e in (await board(client, caller))["entries"]] == ["Seul V."]
