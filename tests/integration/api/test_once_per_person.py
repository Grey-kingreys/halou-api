"""Tests: a person does a mission once and judges a voice once (a Challenger account = all its devices); pending points."""

import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import select

import app.database.models as m
from app.core.config import settings
from app.database.session import session_scope
from tests.conftest import make_wav, register_challenger, register_device
from tests.integration.api.test_quota_and_points_rules import PROMPT_A, PROMPT_B, points, send_voice, task_ids, vote


async def second_device(client: AsyncClient, first: dict) -> dict:
    """A new device attached to the account of `first`."""
    other = await register_device(client)
    first_id = (await client.get("/api/v1/me", headers=first)).json()["id"]
    other_id = (await client.get("/api/v1/me", headers=other)).json()["id"]
    async with session_scope() as s:
        account_id = (
            await s.execute(select(m.Contributor.account_id).where(m.Contributor.id == first_id))
        ).scalar_one()
        contributor = (await s.execute(select(m.Contributor).where(m.Contributor.id == other_id))).scalar_one()
        contributor.account_id = account_id
    return other


async def upload(client: AsyncClient, headers: dict, prompt_id: str, recording_id: str | None = None):
    return await client.post(
        "/api/v1/recordings",
        headers=headers,
        data={
            "id": recording_id or str(uuid.uuid4()),
            "durationMs": "1500",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": prompt_id,
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )


async def raw_vote(client: AsyncClient, headers: dict, recording_id: str, vote_id: str | None = None) -> dict:
    item = {"id": vote_id or str(uuid.uuid4()), "recordingId": recording_id, "vote": "oui"}
    response = await client.post("/api/v1/validations", headers=headers, json={"items": [item]})
    assert response.status_code == 200, response.text
    return response.json()["items"][0]


# ------------------------------------------------------------------------------ missions
async def test_tasks_exclude_prompts_recorded_by_another_device_of_the_account(
    client: AsyncClient, seeded: None
) -> None:
    first = await register_challenger(client)
    other = await second_device(client, first)
    await send_voice(client, first, PROMPT_A)
    assert PROMPT_A not in await task_ids(client, other)
    assert PROMPT_A not in await task_ids(client, first)
    stranger = await register_device(client)
    assert PROMPT_A in await task_ids(client, stranger)


async def test_second_recording_of_a_prompt_is_a_permanent_refusal(client: AsyncClient, seeded: None) -> None:
    first = await register_challenger(client)
    other = await second_device(client, first)
    recording_id = await send_voice(client, first, PROMPT_A)

    same_device = await upload(client, first, PROMPT_A)
    assert same_device.status_code == 422
    body = same_device.json()["error"]
    assert body["code"] == "mission_deja_faite" and body["details"] == {"field": "promptId"}
    assert (await upload(client, other, PROMPT_A)).json()["error"]["code"] == "mission_deja_faite"

    # The same recording id stays idempotent, and another prompt is still accepted.
    again = await upload(client, first, PROMPT_A, recording_id)
    assert again.status_code == 200 and again.json()["result"] == "deja_recu"
    assert (await upload(client, other, PROMPT_B)).status_code == 201


async def test_device_without_account_does_a_mission_once(client: AsyncClient, device: dict) -> None:
    await send_voice(client, device, PROMPT_A)
    assert (await upload(client, device, PROMPT_A)).json()["error"]["code"] == "mission_deja_faite"
    other = await register_device(client)
    assert (await upload(client, other, PROMPT_A)).status_code == 201  # another person


# ------------------------------------------------------------------------------ listening
async def test_validation_tasks_exclude_judged_and_own_voices_of_the_account(client: AsyncClient, seeded: None) -> None:
    listener = await register_challenger(client)
    listener_2 = await second_device(client, listener)
    author = await register_device(client)
    theirs = await send_voice(client, author, PROMPT_A)
    mine = await send_voice(client, listener_2, PROMPT_B)

    async def ids(headers: dict) -> list[str]:
        return [t["id"] for t in (await client.get("/api/v1/validation-tasks", headers=headers)).json()]

    assert await ids(listener) == [theirs]  # the voice of its other device is not offered
    assert mine not in await ids(listener_2)
    await vote(client, listener, theirs, "oui")
    assert await ids(listener_2) == [] and await ids(listener) == []


async def test_vote_on_a_voice_judged_by_another_device_is_refused(client: AsyncClient, seeded: None) -> None:
    listener = await register_challenger(client)
    listener_2 = await second_device(client, listener)
    author = await register_device(client)
    recording_id = await send_voice(client, author, PROMPT_A)
    vote_id = str(uuid.uuid4())

    assert (await raw_vote(client, listener, recording_id, vote_id))["result"] == "accepte"
    refused = await raw_vote(client, listener_2, recording_id)
    assert refused["result"] == "refuse" and refused["code"] == "deja_juge"
    # Resending the very same vote stays idempotent.
    assert (await raw_vote(client, listener, recording_id, vote_id))["result"] == "deja_recu"
    async with session_scope() as s:
        votes = (await s.execute(select(m.Validation).where(m.Validation.recording_id == recording_id))).scalars().all()
        assert len(votes) == 1


async def test_vote_on_a_voice_of_another_device_of_the_account_is_refused(client: AsyncClient, seeded: None) -> None:
    listener = await register_challenger(client)
    listener_2 = await second_device(client, listener)
    recording_id = await send_voice(client, listener_2, PROMPT_A)
    item = await raw_vote(client, listener, recording_id)
    assert item["result"] == "refuse" and item["code"] == "propre_enregistrement"


# ------------------------------------------------------------------------------ pending points
async def test_pending_points_count_own_voices_and_votes_still_undecided(client: AsyncClient, seeded: None) -> None:
    account = await register_challenger(client)
    other = await second_device(client, account)
    author = await register_device(client)
    await send_voice(client, account, PROMPT_A)
    await send_voice(client, other, PROMPT_B)
    await vote(client, account, await send_voice(client, author, PROMPT_A), "oui")

    expected = 2 * settings.POINTS_PER_VALIDATED_RECORDING + settings.POINTS_PER_LISTENING
    for headers in (account, other):  # the whole account sees the same numbers
        data = await points(client, headers)
        assert data["confirmedPoints"] == 0 and data["pendingPoints"] == expected


async def test_pending_points_of_a_device_without_account_keep_earned_ones(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    first = await send_voice(client, device, PROMPT_A)
    await send_voice(client, device, PROMPT_B)
    assert (await points(client, device))["pendingPoints"] == 2 * settings.POINTS_PER_VALIDATED_RECORDING
    done = await client.patch(f"/api/v1/admin/recordings/{first}", headers=admin_headers, json={"status": "valide"})
    assert done.status_code == 200
    # One voice earned (waiting for an account), one still undecided.
    data = await points(client, device)
    assert data["confirmedPoints"] == 0 and data["pendingPoints"] == 2 * settings.POINTS_PER_VALIDATED_RECORDING


async def test_pending_points_become_confirmed_once_the_voice_is_decided(
    client: AsyncClient, seeded: None, admin_headers: dict
) -> None:
    account = await register_challenger(client)
    author = await register_device(client)
    recording_id = await send_voice(client, author, PROMPT_A)
    await vote(client, account, recording_id, "oui")
    assert (await points(client, account))["pendingPoints"] == settings.POINTS_PER_LISTENING
    await client.patch(f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers, json={"status": "valide"})
    data = await points(client, account)
    assert data["pendingPoints"] == 0 and data["confirmedPoints"] == settings.POINTS_PER_LISTENING


async def test_a_rejected_or_removed_voice_frees_the_mission_again(client: AsyncClient, seeded: None) -> None:
    person = await register_challenger(client)
    other = await second_device(client, person)
    rejected = await send_voice(client, person, PROMPT_A)
    removed = await send_voice(client, other, PROMPT_B)
    assert PROMPT_A not in await task_ids(client, person) and PROMPT_B not in await task_ids(client, other)

    async with session_scope() as session:
        (await session.get(m.Recording, rejected)).status = "rejete"  # refused by the votes
        (await session.get(m.Recording, removed)).status = "retire"  # removed by a moderator

    # Both missions come back for the whole account, and a new voice is accepted.
    assert {PROMPT_A, PROMPT_B} <= set(await task_ids(client, other))
    assert (await upload(client, other, PROMPT_A)).status_code == 201
    assert (await upload(client, person, PROMPT_B)).status_code == 201
    # Once a new voice is waiting, the mission is done again.
    assert (await upload(client, person, PROMPT_A)).json()["error"]["code"] == "mission_deja_faite"
