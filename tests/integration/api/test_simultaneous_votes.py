"""Tests: simultaneous votes on the same voice are never lost (row lock), and the recount script repairs old losses.

The row lock does nothing on SQLite: the concurrency tests run on PostgreSQL only (`TEST_DATABASE_URL`).
"""

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

import app.database.models as m
from app.core.config import settings
from app.core.constants import RecordingStatus
from app.database.session import session_scope
from scripts.recount_votes import find_lost_votes, fix_voice, recount_votes
from tests.conftest import register_challenger, register_device
from tests.integration.api.test_quota_and_points_rules import PROMPT_A, PROMPT_B, PROMPT_C, send_voice


postgres_only = pytest.mark.skipif(
    not settings.DATABASE_URL.startswith("postgresql"), reason="le verrou de ligne n'existe pas sur SQLite"
)


def vote_item(recording_id: str, answer: str = "oui") -> dict:
    item = {"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": answer}
    if answer == "non":
        item["reason"] = "bruit"
    return item


async def post_votes(client: AsyncClient, headers: dict, items: list[dict]) -> list[dict]:
    response = await client.post("/api/v1/validations", headers=headers, json={"items": items})
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def recording_row(recording_id: str) -> m.Recording:
    async with session_scope() as session:
        return (await session.execute(select(m.Recording).where(m.Recording.id == recording_id))).unique().scalar_one()


async def point_rows(recording_id: str) -> list[tuple[str, str, int]]:
    async with session_scope() as session:
        stmt = select(m.PointEntry.contributor_id, m.PointEntry.kind, m.PointEntry.points).where(
            m.PointEntry.recording_id == recording_id
        )
        return [tuple(row) for row in (await session.execute(stmt)).all()]


# ------------------------------------------------------------------------------ concurrency
@postgres_only
async def test_simultaneous_votes_on_one_voice_are_all_counted(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    recording_id = await send_voice(client, author, PROMPT_A)
    voters = [await register_challenger(client) for _ in range(8)]

    batches = await asyncio.gather(*(post_votes(client, voter, [vote_item(recording_id)]) for voter in voters))

    assert all(batch[0]["result"] == "accepte" for batch in batches)
    recording = await recording_row(recording_id)
    assert (recording.votes_yes, recording.votes_no) == (8, 0)
    assert recording.status == RecordingStatus.VALIDATED
    rows = await point_rows(recording_id)
    # paid once, at the validation: one line for the author, one per listener who had voted yes by then
    assert sum(1 for _, kind, _ in rows if kind == "enregistrement") == 1
    assert sum(1 for _, kind, _ in rows if kind == "ecoute") == settings.VALIDATION_VOTES_REQUIRED
    assert len({(contributor, kind) for contributor, kind, _ in rows}) == len(rows)


@postgres_only
async def test_two_batches_in_opposite_order_do_not_deadlock(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    recording_ids = [await send_voice(client, author, prompt) for prompt in (PROMPT_A, PROMPT_B, PROMPT_C)]
    first, second = await register_challenger(client), await register_challenger(client)
    items_first = [vote_item(recording_id) for recording_id in recording_ids]
    items_second = [vote_item(recording_id) for recording_id in reversed(recording_ids)]

    results = await asyncio.wait_for(
        asyncio.gather(post_votes(client, first, items_first), post_votes(client, second, items_second)), timeout=30
    )

    assert [item["id"] for item in results[0]] == [item["id"] for item in items_first]
    assert [item["id"] for item in results[1]] == [item["id"] for item in items_second]
    assert all(item["result"] == "accepte" for batch in results for item in batch)
    for recording_id in recording_ids:
        assert (await recording_row(recording_id)).votes_yes == 2


# ------------------------------------------------------------------------------ recount script
async def lost_votes_voice(client: AsyncClient, author: dict, prompt: str, yes: int, no: int, **counters: int) -> str:
    """A voice with `yes` and `no` real validation rows but the given (wrong) counters, as after a lost update."""
    recording_id = await send_voice(client, author, prompt)
    async with session_scope() as session:
        recording = await session.get(m.Recording, recording_id)
        recording.votes_yes, recording.votes_no = counters.get("votes_yes", 0), counters.get("votes_no", 0)
        for answer, count in (("oui", yes), ("non", no)):
            for _ in range(count):
                voter = await register_device(client)
                voter_id = (await client.get("/api/v1/me", headers=voter)).json()["id"]
                session.add(
                    m.Validation(
                        id=str(uuid.uuid4()),
                        recording_id=recording_id,
                        contributor_id=voter_id,
                        vote=answer,
                        reason="bruit" if answer == "non" else None,
                    )
                )
    return recording_id


async def run_recount(*, apply: bool) -> list[str]:
    return [lost.recording_id for lost in await recount_votes(apply=apply)]


async def test_recount_lists_without_changing_anything_then_fixes_and_pays(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    lost = await lost_votes_voice(client, author, PROMPT_A, yes=3, no=0, votes_yes=1)

    assert await run_recount(apply=False) == [lost]
    recording = await recording_row(lost)
    assert (recording.votes_yes, recording.status) == (1, RecordingStatus.PENDING)
    assert await point_rows(lost) == []

    assert await run_recount(apply=True) == [lost]
    recording = await recording_row(lost)
    assert (recording.votes_yes, recording.votes_no, recording.status) == (3, 0, RecordingStatus.VALIDATED)
    assert len(await point_rows(lost)) == 1 + 3

    assert await run_recount(apply=True) == []  # second pass: nothing left to do
    assert len(await point_rows(lost)) == 1 + 3
    async with session_scope() as session:
        assert (await session.execute(select(func.count()).select_from(m.PointEntry))).scalar_one() == 4


async def test_recount_ignores_counters_above_the_real_count(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    demo = await lost_votes_voice(client, author, PROMPT_A, yes=1, no=0, votes_yes=5)
    mixed = await lost_votes_voice(client, author, PROMPT_B, yes=2, no=1, votes_yes=1, votes_no=3)

    assert await run_recount(apply=True) == []
    assert (await recording_row(demo)).votes_yes == 5
    assert (await recording_row(mixed)).votes_no == 3


async def test_recount_keeps_a_linguist_decision(client: AsyncClient, seeded: None, linguist_headers: dict) -> None:
    author = await register_device(client)
    lost = await lost_votes_voice(client, author, PROMPT_A, yes=3, no=0)
    reviewed = await client.patch(
        f"/api/v1/admin/recordings/{lost}", headers=linguist_headers, json={"status": "rejete"}
    )
    assert reviewed.status_code == 200, reviewed.text

    assert await run_recount(apply=True) == [lost]
    recording = await recording_row(lost)
    assert (recording.votes_yes, recording.status) == (3, RecordingStatus.REJECTED)


@postgres_only
async def test_recount_does_not_lose_a_vote_received_after_the_listing(client: AsyncClient, seeded: None) -> None:
    author = await register_device(client)
    lost = await lost_votes_voice(client, author, PROMPT_A, yes=2, no=0)
    async with session_scope() as session:
        listed = await find_lost_votes(session)
    assert [(item.recording_id, item.real_yes) for item in listed] == [(lost, 2)]

    await post_votes(
        client, await register_challenger(client), [vote_item(lost)]
    )  # a live vote: counter 0 -> 1, 3 real

    async with session_scope() as session:
        fixed = await fix_voice(session, lost)
    assert fixed is not None and fixed.real_yes == 3
    recording = await recording_row(lost)
    assert (recording.votes_yes, recording.status) == (3, RecordingStatus.VALIDATED)
    assert len(await point_rows(lost)) == 1 + 3
