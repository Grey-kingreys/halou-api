"""Tests du quota en voix validées (D45) et des points de vote (D46)."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import update

import app.database.models as m
from app.core.constants import ContentStatus
from app.database.session import session_scope
from tests.conftest import make_wav, register_challenger, register_device


ME = "/api/v1/me"
PROMPT_A = "00000000-0000-4000-8000-000000000000"
PROMPT_B = "00000000-0000-4000-8000-000000000001"
PROMPT_C = "00000000-0000-4000-8000-000000000002"


async def send_voice(client: AsyncClient, headers: dict, prompt_id: str) -> str:
    recording_id = str(uuid.uuid4())
    response = await client.post(
        "/api/v1/recordings",
        headers=headers,
        data={
            "id": recording_id,
            "durationMs": "1500",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": prompt_id,
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    return recording_id


async def vote(client: AsyncClient, headers: dict, recording_id: str, answer: str) -> None:
    item = {"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": answer}
    if answer == "non":
        item["reason"] = "bruit"
    response = await client.post("/api/v1/validations", headers=headers, json={"items": [item]})
    assert response.json()["items"][0]["result"] == "accepte", response.text


async def points(client: AsyncClient, headers: dict) -> dict:
    response = await client.get(f"{ME}/points", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def task_ids(client: AsyncClient, headers: dict) -> list[str]:
    response = await client.get("/api/v1/tasks", headers=headers)
    assert response.status_code == 200, response.text
    return [task["id"] for task in response.json()]


async def set_prompt(prompt_id: str, **values: object) -> None:
    async with session_scope() as session:
        await session.execute(update(m.Prompt).where(m.Prompt.id == prompt_id).values(**values))


# ------------------------------------------------------------------------------ D45 : quota en voix validées
async def test_quota_counts_validated_voices_not_received_ones(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    """A (quota 1) a une voix reçue ; B (quota 5) en a deux. Reçue seulement, A n'est pas repoussée en dernier."""
    await set_prompt(PROMPT_A, target_recordings=1)
    await set_prompt(PROMPT_B, target_recordings=5)
    await set_prompt(PROMPT_C, status=ContentStatus.DRAFT)  # hors de la liste : l'ordre A / B est lisible

    recording_a = await send_voice(client, device, PROMPT_A)
    for _ in range(2):
        await send_voice(client, await register_device(client), PROMPT_B)

    fresh = await register_device(client)
    assert await task_ids(client, fresh) == [PROMPT_A, PROMPT_B]  # reçue mais non validée : pas d'objectif atteint

    for _ in range(3):
        await vote(client, await register_challenger(client), recording_a, "oui")
    assert await task_ids(client, fresh) == [PROMPT_B, PROMPT_A]  # 1 voix validée sur 1 visée : A passe en dernier

    rejected = await client.patch(
        f"/api/v1/admin/recordings/{recording_a}", headers=admin_headers, json={"status": "rejete"}
    )
    assert rejected.status_code == 200
    assert await task_ids(client, fresh) == [PROMPT_A, PROMPT_B]  # la voix sort du compte : A revient

    prompt = await client.get(f"/api/v1/admin/prompts/{PROMPT_A}", headers=admin_headers)
    assert prompt.json()["validatedCount"] == 0 and prompt.json()["recordingsCount"] == 1


# ------------------------------------------------------------------------------ D46 : points de vote
async def test_only_yes_voters_earn_points_when_consensus_validates(client: AsyncClient, device: dict) -> None:
    recording_id = await send_voice(client, device, PROMPT_A)
    no_voter = await register_challenger(client)
    await vote(client, no_voter, recording_id, "non")
    yes_voters = [await register_challenger(client) for _ in range(3)]
    for voter in yes_voters:
        await vote(client, voter, recording_id, "oui")  # validée au 3e oui

    assert (await points(client, device))["pendingPoints"] == 10
    for voter in yes_voters:
        assert (await points(client, voter))["confirmedPoints"] == 2
    assert (await points(client, no_voter))["pendingPoints"] == 0


async def test_only_yes_voters_earn_points_when_a_linguist_validates(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    recording_id = await send_voice(client, device, PROMPT_A)
    yes_voter, no_voter = await register_challenger(client), await register_challenger(client)
    await vote(client, yes_voter, recording_id, "oui")
    await vote(client, no_voter, recording_id, "non")
    done = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers, json={"status": "valide"}
    )
    assert done.status_code == 200

    assert (await points(client, device))["pendingPoints"] == 10
    assert (await points(client, yes_voter))["confirmedPoints"] == 2
    assert (await points(client, no_voter))["pendingPoints"] == 0


# ------------------------------------------------------------------------------ série : hors du total confirmé
async def test_streak_bonus_is_not_part_of_confirmed_points(
    client: AsyncClient, device: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    async def fake_send(to: str, subject: str, body: str) -> None:
        sent.append(body)

    monkeypatch.setattr("app.services.collection.challenger_service.send_email", fake_send)
    contributor_id = (await client.get(ME, headers=device)).json()["id"]
    now = datetime.now(UTC)
    async with session_scope() as session:
        for days in (1, 2):  # hier et avant-hier : avec la voix du jour, une série de 3 jours
            session.add(
                m.Recording(
                    id=str(uuid.uuid4()),
                    contributor_id=contributor_id,
                    language_code="fuf",
                    mime_type="audio/wav",
                    size_bytes=1,
                    duration_ms=1500,
                    checksum_sha256="0" * 64,
                    recorded_at=now - timedelta(days=days),
                    received_at=now - timedelta(days=days),
                )
            )
    recording_id = await send_voice(client, device, PROMPT_A)
    for _ in range(3):
        await vote(client, await register_challenger(client), recording_id, "oui")

    email = "serie@kumakaan.gn"
    assert (await client.post(f"{ME}/challenger/code", headers=device, json={"email": email})).status_code == 202
    code = re.search(r"\b(\d{6})\b", sent[-1])
    assert code
    confirmed = await client.post(f"{ME}/challenger/confirm", headers=device, json={"email": email, "code": code[1]})
    assert confirmed.status_code == 200, confirmed.text

    summary = await points(client, device)
    assert summary["streakDays"] == 3 and summary["streakBonusPoints"] == 2
    assert summary["confirmedPoints"] == 10  # la voix validée seulement, sans le bonus de série
