"""Tests du tableau de bord : heures par région, genre, tranche d'âge et parcours (WEB-02)."""

import re
import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from tests.conftest import make_wav, register_device


PROMPT = "00000000-0000-4000-8000-000000000000"
UNIT_MS = 36_000  # 0.01 h


async def next_prompt(client: AsyncClient, headers: dict) -> str:
    """A prompt this person has not recorded yet (a person does each mission once)."""
    return (await client.get("/api/v1/tasks", headers=headers)).json()[0]["id"]


async def send_voice(client: AsyncClient, headers: dict, duration_ms: int) -> str:
    response = await client.post(
        "/api/v1/recordings",
        headers=headers,
        data={
            "id": str(uuid.uuid4()),
            "durationMs": str(duration_ms),
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": await next_prompt(client, headers),
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def become_challenger(client: AsyncClient, headers: dict, sent: list[str], email: str) -> None:
    assert (await client.post("/api/v1/me/challenger/code", headers=headers, json={"email": email})).status_code == 202
    code = re.search(r"\b(\d{6})\b", sent[-1])
    assert code
    confirmed = await client.post(
        "/api/v1/me/challenger/confirm", headers=headers, json={"email": email, "code": code[1]}
    )
    assert confirmed.status_code == 200, confirmed.text


def by_key(rows: list[dict]) -> dict[str, dict]:
    return {row["key"]: row for row in rows}


async def test_breakdowns_by_region_gender_age_and_mode(
    client: AsyncClient, seeded: None, linguist_headers: dict, analyst_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    async def fake_send(to: str, subject: str, body: str) -> None:
        sent.append(body)

    monkeypatch.setattr("app.services.collection.challenger_service.send_email", fake_send)

    simple = await register_device(client, ageRange="25_34", gender="femme", region="conakry")
    challenger = await register_device(client, ageRange="18_24", gender="homme", region="haute_guinee")
    anonymous = await register_device(client)
    leaving = await register_device(client, gender="homme", region="conakry")
    await become_challenger(client, challenger, sent, "chal@kumakaan.gn")

    simple_validated = await send_voice(client, simple, UNIT_MS)  # 0.01 h, validated
    await send_voice(client, simple, UNIT_MS)  # 0.01 h, pending
    challenger_validated = await send_voice(client, challenger, 2 * UNIT_MS)  # 0.02 h, validated
    await send_voice(client, anonymous, UNIT_MS)  # 0.01 h, pending, no profile
    await send_voice(client, leaving, 100_000)  # withdrawn below, must not count
    assert (await client.delete("/api/v1/me", headers=leaving)).status_code == 204

    for recording_id in (simple_validated, challenger_validated):
        reviewed = await client.patch(
            f"/api/v1/admin/recordings/{recording_id}", headers=linguist_headers, json={"status": "valide"}
        )
        assert reviewed.status_code == 200, reviewed.text

    response = await client.get("/api/v1/admin/dashboard", headers=analyst_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["recordingsValidated"] == 2 and body["byGender"] == {"femme": 2, "homme": 1, "inconnu": 1}
    breakdowns = body["breakdowns"]

    regions = by_key(breakdowns["regions"])
    assert [row["key"] for row in breakdowns["regions"]] == sorted(regions)
    assert regions["conakry"] == {
        "key": "conakry",
        "recordings": 2,
        "recordingsValidated": 1,
        "hoursRecorded": 0.02,
        "hoursValidated": 0.01,
    }
    assert regions["haute_guinee"]["hoursRecorded"] == 0.02 and regions["haute_guinee"]["hoursValidated"] == 0.02
    assert regions["inconnu"]["recordings"] == 1 and regions["inconnu"]["hoursRecorded"] == 0.01
    assert regions["inconnu"]["recordingsValidated"] == 0 and regions["inconnu"]["hoursValidated"] == 0.0

    genders = by_key(breakdowns["genders"])
    assert genders["femme"]["hoursRecorded"] == 0.02 and genders["femme"]["hoursValidated"] == 0.01
    assert genders["homme"]["recordings"] == 1 and genders["homme"]["hoursValidated"] == 0.02
    assert genders["inconnu"]["recordings"] == 1

    ages = by_key(breakdowns["ageRanges"])
    assert ages["25_34"]["recordings"] == 2 and ages["18_24"]["hoursRecorded"] == 0.02
    assert ages["inconnu"]["hoursRecorded"] == 0.01

    modes = by_key(breakdowns["modes"])
    assert set(modes) == {"simple", "challenger"}
    assert modes["simple"]["recordings"] == 3 and modes["simple"]["hoursRecorded"] == 0.03
    assert modes["simple"]["recordingsValidated"] == 1 and modes["simple"]["hoursValidated"] == 0.01
    assert modes["challenger"]["recordings"] == 1 and modes["challenger"]["hoursValidated"] == 0.02
