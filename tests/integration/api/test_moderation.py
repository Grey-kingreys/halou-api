"""Tests de la modération (WEB-05) : voix signalées, comptes suspects, validateurs croisés, et les droits."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

import app.database.models as m
from app.core.constants import ConsentMethod, RecordingStatus, Vote
from app.database.session import session_scope


BASE = "/api/v1/admin/moderation"
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _contributor(language: str = "fuf") -> m.Contributor:
    return m.Contributor(
        id=str(uuid.uuid4()),
        token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        language_code=language,
        consent_method=ConsentMethod.BUTTON,
        consent_version="2026-12",
        consent_given_at=NOW,
    )


def _recording(
    author: m.Contributor,
    *,
    at: datetime = NOW,
    duration_ms: int = 4000,
    status: RecordingStatus = RecordingStatus.PENDING,
    yes: int = 0,
    no: int = 0,
) -> m.Recording:
    return m.Recording(
        id=str(uuid.uuid4()),
        contributor_id=author.id,
        language_code=author.language_code,
        status=status,
        mime_type="audio/wav",
        size_bytes=100,
        duration_ms=duration_ms,
        checksum_sha256="0" * 64,
        recorded_at=at,
        received_at=at,
        votes_yes=yes,
        votes_no=no,
    )


async def _add(*rows: object) -> None:
    async with session_scope() as s:
        for row in rows:
            s.add(row)
            await s.flush()


async def test_flagged_recordings_detection_flag_and_resolution(client: AsyncClient, admin_headers: dict) -> None:
    author = _contributor()
    split = _recording(author, yes=2, no=1, at=NOW)
    clean = _recording(author, yes=3, no=0, status=RecordingStatus.VALIDATED, at=NOW - timedelta(hours=1))
    flagged = _recording(author, at=NOW - timedelta(hours=2))
    withdrawn = _recording(author, yes=1, no=1, status=RecordingStatus.WITHDRAWN, at=NOW - timedelta(hours=3))
    # Already settled by the votes: 3 yes against 1 no is not a split voice
    settled = _recording(author, yes=3, no=1, status=RecordingStatus.VALIDATED, at=NOW - timedelta(hours=4))
    await _add(author, split, clean, flagged, withdrawn, settled)

    created = await client.post(
        f"{BASE}/recordings/{flagged.id}/flags", headers=admin_headers, json={"reason": "On entend une radio."}
    )
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "ouvert" and created.json()["createdByName"] == "Admin Test"
    again = await client.post(f"{BASE}/recordings/{flagged.id}/flags", headers=admin_headers, json={"reason": "Bis"})
    assert again.status_code == 409
    gone = await client.post(f"{BASE}/recordings/{withdrawn.id}/flags", headers=admin_headers, json={"reason": "Bis"})
    assert gone.status_code == 409

    listed = (await client.get(f"{BASE}/recordings", headers=admin_headers)).json()
    by_id = {item["recording"]["id"]: item for item in listed["items"]}
    assert listed["total"] == 2 and [item["recording"]["id"] for item in listed["items"]] == [flagged.id, split.id]
    assert by_id[split.id]["reasons"] == ["avis_partages"]
    assert by_id[flagged.id]["reasons"] == ["signalement"]
    assert by_id[flagged.id]["flags"][0]["reason"] == "On entend une radio."
    manual_only = (await client.get(f"{BASE}/recordings?reason=signalement", headers=admin_headers)).json()
    assert [item["recording"]["id"] for item in manual_only["items"]] == [flagged.id]
    split_only = (await client.get(f"{BASE}/recordings?reason=avis_partages", headers=admin_headers)).json()
    assert [item["recording"]["id"] for item in split_only["items"]] == [split.id]
    assert settled.id not in by_id

    not_flagged = await client.post(
        f"{BASE}/recordings/{clean.id}/resolution", headers=admin_headers, json={"decision": "garder"}
    )
    assert not_flagged.status_code == 409
    not_split = await client.post(
        f"{BASE}/recordings/{settled.id}/resolution", headers=admin_headers, json={"decision": "garder"}
    )
    assert not_split.status_code == 409

    kept = await client.post(
        f"{BASE}/recordings/{split.id}/resolution", headers=admin_headers, json={"decision": "garder"}
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["status"] == "traite" and kept.json()["flags"][0]["decision"] == "garder"
    removed = await client.post(
        f"{BASE}/recordings/{flagged.id}/resolution",
        headers=admin_headers,
        json={"decision": "retirer", "note": "Bruit de fond."},
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["recording"]["status"] == "retire"

    still_open = (await client.get(f"{BASE}/recordings", headers=admin_headers)).json()
    assert still_open["total"] == 0
    done = (await client.get(f"{BASE}/recordings?status=traite", headers=admin_headers)).json()
    assert {item["recording"]["id"] for item in done["items"]} == {split.id, flagged.id}

    journal = (await client.get("/api/v1/admin/audit-logs?module=Modération", headers=admin_headers)).json()
    assert journal["total"] == 3
    assert {entry["level"] for entry in journal["items"]} == {"Info", "Avertissement"}

    # Decided voices with split votes stay under that reason once decided, even when no longer pending
    decided_split = (
        await client.get(f"{BASE}/recordings?status=traite&reason=avis_partages", headers=admin_headers)
    ).json()
    assert [item["recording"]["id"] for item in decided_split["items"]] == [split.id]

    # A kept voice that is settled then flagged by hand is "to decide" for the flag only, not for split votes
    settle = await client.patch(
        f"/api/v1/admin/recordings/{split.id}", headers=admin_headers, json={"status": "valide"}
    )
    assert settle.status_code == 200, settle.text
    reflag = await client.post(f"{BASE}/recordings/{split.id}/flags", headers=admin_headers, json={"reason": "Bis"})
    assert reflag.status_code == 201, reflag.text
    open_split = (await client.get(f"{BASE}/recordings?reason=avis_partages", headers=admin_headers)).json()
    assert open_split["total"] == 0
    open_manual = (await client.get(f"{BASE}/recordings?reason=signalement", headers=admin_headers)).json()
    assert [item["recording"]["id"] for item in open_manual["items"]] == [split.id]
    assert open_manual["items"][0]["reasons"] == ["signalement"]


async def test_suspicious_contributors(client: AsyncClient, admin_headers: dict) -> None:
    rejected = _contributor()  # 12 voices, 7 rejected, all of the same length
    busy = _contributor("sus")  # 50 voices on one day, lengths all different
    normal = _contributor()
    rows: list[object] = [rejected, busy, normal]
    for i in range(12):
        status = RecordingStatus.REJECTED if i < 7 else RecordingStatus.PENDING
        rows.append(_recording(rejected, status=status, duration_ms=4000 + i * 10, at=NOW - timedelta(days=i)))
    rows += [_recording(busy, duration_ms=2000 + i * 400, at=NOW + timedelta(minutes=i)) for i in range(50)]
    rows += [_recording(normal, duration_ms=4000, at=NOW - timedelta(days=i)) for i in range(4)]
    await _add(*rows)

    response = await client.get(f"{BASE}/contributors", headers=admin_headers)
    assert response.status_code == 200, response.text
    by_id = {row["contributorId"]: row for row in response.json()}
    assert set(by_id) == {rejected.id, busy.id}
    assert by_id[busy.id]["reason"] == "volume_journalier" and by_id[busy.id]["maxRecordingsPerDay"] == 50
    assert by_id[rejected.id]["reason"] == "taux_de_rejet"
    assert by_id[rejected.id]["reasons"] == ["taux_de_rejet", "durees_identiques"]
    assert by_id[rejected.id]["rejected"] == 7 and by_id[rejected.id]["rejectionRate"] == pytest.approx(0.583)
    assert by_id[rejected.id]["sameDurationStreak"] == 12


async def test_cross_validators(client: AsyncClient, admin_headers: dict) -> None:
    a, b, c = _contributor(), _contributor(), _contributor()
    voices = {person.id: [_recording(person) for _ in range(6)] for person in (a, b, c)}
    rows: list[object] = [a, b, c, *(r for group in voices.values() for r in group)]

    def votes(listener: m.Contributor, author: m.Contributor, vote: Vote = Vote.YES) -> list[m.Validation]:
        return [
            m.Validation(id=str(uuid.uuid4()), recording_id=r.id, contributor_id=listener.id, vote=vote)
            for r in voices[author.id]
        ]

    rows += votes(a, b) + votes(b, a)  # A and B only say yes to each other
    rows += votes(c, a)  # C says yes to A, but A never listens to C
    await _add(*rows)

    response = await client.get(f"{BASE}/validator-pairs", headers=admin_headers)
    assert response.status_code == 200, response.text
    pairs = response.json()
    assert len(pairs) == 1
    pair = pairs[0]
    assert {pair["contributorA"], pair["contributorB"]} == {a.id, b.id}
    assert pair["votesAToB"] == 6 and pair["votesBToA"] == 6 and pair["crossedVotes"] == 12
    assert pair["shareAToB"] == 1.0 and pair["rate"] == 1.0


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/recordings", None),
        ("get", "/contributors", None),
        ("get", "/validator-pairs", None),
        ("post", "/recordings/00000000-0000-4000-8000-00000000ffff/flags", {"reason": "Bruit"}),
        ("post", "/recordings/00000000-0000-4000-8000-00000000ffff/resolution", {"decision": "garder"}),
    ],
)
async def test_moderation_is_refused_without_permission(
    client: AsyncClient, linguist_headers: dict, analyst_headers: dict, method: str, path: str, body: dict | None
) -> None:
    for headers in (linguist_headers, analyst_headers):
        kwargs = {"headers": headers} | ({"json": body} if body else {})
        response = await getattr(client, method)(f"{BASE}{path}", **kwargs)
        assert response.status_code == 403, response.text
    assert (await client.get(f"{BASE}/recordings")).status_code == 401


async def test_moderation_permissions_are_in_the_catalog(client: AsyncClient, admin_headers: dict) -> None:
    catalog = {p["code"] for p in (await client.get("/api/v1/admin/permissions", headers=admin_headers)).json()}
    assert {"moderation:read", "moderation:write"} <= catalog
    me = (await client.get("/api/v1/auth/me", headers=admin_headers)).json()
    assert {"moderation:read", "moderation:write"} <= set(me["permissions"])
