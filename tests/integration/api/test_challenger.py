"""Tests du mode Challenger : compte par code, rattachement des contributions, points et série."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from tests.conftest import make_wav, register_device


PROMPTS = [f"00000000-0000-4000-8000-00000000000{i}" for i in range(3)]


async def _send(client: AsyncClient, headers: dict, prompt: str = PROMPTS[0], when: datetime | None = None) -> str:
    data = {
        "id": str(uuid.uuid4()),
        "durationMs": "2000",
        "recordedAt": (when or datetime.now(UTC)).isoformat(),
        "promptId": prompt,
    }
    response = await client.post(
        "/api/v1/recordings", headers=headers, data=data, files={"file": ("v.wav", make_wav(), "audio/wav")}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _vote(client: AsyncClient, headers: dict, recording_id: str, vote: str = "oui") -> dict:
    body = {"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": vote}]}
    return (await client.post("/api/v1/validations", headers=headers, json=body)).json()["items"][0]


async def _rewards(client: AsyncClient, headers: dict) -> dict:
    return (await client.get("/api/v1/me/rewards", headers=headers)).json()


async def _open_account(client: AsyncClient, headers: dict, phone: str = "620 12 34 56") -> dict:
    sent = await client.post("/api/v1/challenger/code", headers=headers, json={"phone": phone})
    assert sent.status_code == 202, sent.text
    body = sent.json()
    verified = await client.post(
        "/api/v1/challenger/verify", headers=headers, json={"challengeId": body["challengeId"], "code": body["devCode"]}
    )
    assert verified.status_code == 200, verified.text
    return verified.json()


async def test_points_are_pending_until_the_voice_is_judged(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    recording_id = await _send(client, author)
    before = await _rewards(client, author)
    assert (before["pointsPending"], before["pointsConfirmed"]) == (10, 0)
    yes_1, yes_2, no = [await register_device(client) for _ in range(3)]
    await _vote(client, no, recording_id, "non")
    await _vote(client, yes_1, recording_id)
    await _vote(client, yes_2, recording_id)  # 2 « oui » contre 1 « non » : validée
    after = await _rewards(client, author)
    assert (after["pointsPending"], after["pointsConfirmed"]) == (0, 10)
    assert (await _rewards(client, yes_1))["pointsConfirmed"] == 2
    against = await _rewards(client, no)
    assert (against["pointsConfirmed"], against["pointsPending"]) == (0, 0)  # avis contraire : rien


async def test_rejected_voice_earns_nothing_but_right_listeners_do(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    recording_id = await _send(client, author)
    listeners = [await register_device(client) for _ in range(2)]
    for listener in listeners:
        await _vote(client, listener, recording_id, "non")
    assert (await _rewards(client, author))["pointsConfirmed"] == 0
    assert (await _rewards(client, listeners[0]))["pointsConfirmed"] == 2


async def test_linguist_override_resettles_points(client: AsyncClient, seeded: None, linguist_headers: dict) -> None:
    author = await register_device(client)
    recording_id = await _send(client, author)
    await client.patch(f"/api/v1/admin/recordings/{recording_id}", headers=linguist_headers, json={"status": "valide"})
    assert (await _rewards(client, author))["pointsConfirmed"] == 10
    await client.patch(f"/api/v1/admin/recordings/{recording_id}", headers=linguist_headers, json={"status": "rejete"})
    assert (await _rewards(client, author))["pointsConfirmed"] == 0


async def test_streak_bonus_follows_the_voice_that_extended_it(
    client: AsyncClient, seeded: None, linguist_headers: dict
) -> None:
    phone = await register_device(client)
    now = datetime.now(UTC)
    await _send(client, phone, PROMPTS[0], now - timedelta(days=2))
    await _send(client, phone, PROMPTS[1], now - timedelta(days=1))
    today = await _send(client, phone, PROMPTS[2], now)
    rewards = await _rewards(client, phone)
    assert rewards["streakDays"] == 3 and rewards["spokeToday"] is True
    streak = [e for e in rewards["events"] if e["kind"] == "serie"]
    assert sorted(e["points"] for e in streak) == [2, 4] and {e["status"] for e in streak} == {"en_attente"}
    await client.patch(f"/api/v1/admin/recordings/{today}", headers=linguist_headers, json={"status": "valide"})
    confirmed = (await _rewards(client, phone))["pointsConfirmed"]
    assert confirmed == 10 + 4  # la voix d'aujourd'hui et le bonus du 3e jour


async def test_account_by_phone_keeps_anonymous_contributions(client: AsyncClient, seeded: None) -> None:
    phone = await register_device(client)
    await _send(client, phone)
    account = await _open_account(client, phone)
    assert account["result"] == "compte_cree" and account["contributor"]["mode"] == "challenger"
    assert account["contributor"]["account"].startswith("+22462") and "56" in account["contributor"]["account"]
    assert (await _rewards(client, phone))["pointsPending"] == 10  # ses points en attente sont toujours là


async def test_second_phone_is_merged_into_the_account(client: AsyncClient, seeded: None) -> None:
    first = await register_device(client)
    first_recording = await _send(client, first, PROMPTS[0])
    account = (await _open_account(client, first, "+224 620-12-34-56"))["contributor"]
    second = await register_device(client)
    await _vote(client, second, first_recording)  # vote sur une voix du futur même compte
    await _send(client, second, PROMPTS[1])
    merged = await _open_account(client, second, "00224620123456")
    assert merged["result"] == "fusionne" and merged["contributor"]["id"] == account["id"]
    assert merged["merged"]["recordings"] == 1 and merged["merged"]["validations"] == 0  # le vote sur soi est retiré
    me = (await client.get("/api/v1/me", headers=second)).json()
    assert me["id"] == account["id"]  # le second téléphone agit au nom du compte
    assert (await _rewards(client, first))["pointsPending"] == 20  # deux voix en attente, aucun point de vote


async def test_wrong_codes_are_counted_and_lock_the_code(client: AsyncClient, seeded: None) -> None:
    phone = await register_device(client)
    sent = (await client.post("/api/v1/challenger/code", headers=phone, json={"email": "Aissatou@Example.org"})).json()
    assert sent["channel"] == "email" and sent["destination"] == "a•••@example.org"
    wrong = "000000" if sent["devCode"] != "000000" else "111111"
    for _ in range(5):
        response = await client.post(
            "/api/v1/challenger/verify", headers=phone, json={"challengeId": sent["challengeId"], "code": wrong}
        )
        assert response.json()["error"]["code"] == "code_invalide"
    locked = await client.post(
        "/api/v1/challenger/verify", headers=phone, json={"challengeId": sent["challengeId"], "code": sent["devCode"]}
    )
    assert locked.json()["error"]["code"] == "trop_d_essais"


async def test_phone_numbers_are_checked_and_sends_are_limited(client: AsyncClient, seeded: None) -> None:
    phone = await register_device(client)
    assert (await client.post("/api/v1/challenger/code", headers=phone, json={"phone": "12345"})).status_code == 422
    both = await client.post("/api/v1/challenger/code", headers=phone, json={"phone": "620123456", "email": "a@b.org"})
    assert both.status_code == 422
    statuses = [
        (await client.post("/api/v1/challenger/code", headers=phone, json={"phone": "621000000"})).status_code
        for _ in range(6)
    ]
    assert statuses == [202] * 5 + [429]


async def test_withdrawal_cancels_points_and_erases_the_number(client: AsyncClient, seeded: None) -> None:
    phone = await register_device(client)
    recording_id = await _send(client, phone)
    await _open_account(client, phone)
    listener = await register_device(client)
    await _vote(client, listener, recording_id)
    assert (await client.delete("/api/v1/me", headers=phone)).status_code == 204
    assert (await _rewards(client, listener))["pointsPending"] == 0  # la voix retirée n'est plus jugée
    again = await register_device(client)
    reopened = await _open_account(client, again)  # le numéro est libéré
    assert reopened["result"] == "compte_cree"
