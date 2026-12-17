"""Campaign tests (WEB-07, API-15): progress, rights of each collaborator, status changes, and voice samples."""

import uuid
from datetime import UTC, date, datetime

from httpx import AsyncClient
from sqlalchemy import select

import app.database.models as m
from app.core.config import settings
from app.core.constants import ConsentMethod, FlagStatus, RecordingStatus, RoleName
from app.core.security import hash_password
from app.database.session import session_scope
from app.services.collection.campaign_service import CampaignService
from tests.conftest import PASSWORD, SOUSSOU_PROMPT, make_wav


OWN = "/api/v1/collaborator/campaigns"
ADMIN = "/api/v1/admin/campaigns"
SAMPLES = "/api/v1/collaborator/samples"
PULAR_PROMPTS = [f"00000000-0000-4000-8000-00000000000{index}" for index in range(3)]
HALF_HOUR = 1_800_000


def _payload(**changes: object) -> dict:
    return {
        "organization": "ONG Santé Test",
        "title": "2 heures de pular au quotidien",
        "languageCode": "fuf",
        "theme": "vie_quotidienne",
        "targetHours": 2,
        "budgetGnf": 1_000_000,
        "startsOn": "2026-12-01",
        "endsOn": "2026-12-31",
    } | changes


async def _create(client: AsyncClient, headers: dict, **changes: object) -> dict:
    response = await client.post(OWN, headers=headers, json=_payload(**changes))
    assert response.status_code == 201, response.text
    return response.json()


async def _voices(*rows: tuple[str | None, RecordingStatus, datetime], language: str = "fuf") -> list[str]:
    """Add voices of half an hour each (prompt, status, creation time), with an audio file; return their ids."""
    ids = []
    async with session_scope() as s:
        author = m.Contributor(
            id=str(uuid.uuid4()),
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            language_code=language,
            consent_method=ConsentMethod.BUTTON,
            consent_version="2026-12",
            consent_given_at=datetime(2026, 11, 1, tzinfo=UTC),
            age_range="25_34",
            gender="femme",
            region="moyenne_guinee",
        )
        s.add(author)
        await s.flush()
        for prompt_id, status, at in rows:
            recording_id = str(uuid.uuid4())
            relative = f"tests/{recording_id}.wav"
            path = settings.RECORDINGS_ROOT / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(make_wav(0.5))
            s.add(
                m.Recording(
                    id=recording_id,
                    contributor_id=author.id,
                    prompt_id=prompt_id,
                    language_code=language,
                    status=status,
                    audio_path=None if status == RecordingStatus.WITHDRAWN else relative,
                    mime_type="audio/wav",
                    size_bytes=100,
                    duration_ms=HALF_HOUR,
                    checksum_sha256="0" * 64,
                    recorded_at=at,
                    received_at=at,
                    created_at=at,
                    speaker_age_range="25_34",
                    speaker_gender="femme",
                    speaker_region="moyenne_guinee",
                )
            )
            ids.append(recording_id)
    return ids


async def _second_collaborator(client: AsyncClient) -> dict:
    """Another collaborator account, signed in."""
    email = "autre-ong@test.gn"
    async with session_scope() as s:
        role = (await s.execute(select(m.Role).where(m.Role.name == str(RoleName.COLLABORATOR)))).scalar_one()
        s.add(m.User(email=email, full_name="Autre ONG", hashed_password=hash_password(PASSWORD), role_id=role.id))
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


async def test_progress_counts_language_and_theme_then_linked_missions(
    client: AsyncClient, collaborator_headers: dict
) -> None:
    campaign = await _create(client, collaborator_headers)
    assert campaign["status"] == "brouillon" and campaign["hoursValidated"] == 0 and campaign["missionsCount"] == 0

    in_range = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    await _voices(
        (PULAR_PROMPTS[0], RecordingStatus.VALIDATED, in_range),
        (PULAR_PROMPTS[1], RecordingStatus.VALIDATED, in_range),
        (PULAR_PROMPTS[2], RecordingStatus.PENDING, in_range),
        (PULAR_PROMPTS[0], RecordingStatus.WITHDRAWN, in_range),  # withdrawn: never counted
        (PULAR_PROMPTS[0], RecordingStatus.VALIDATED, datetime(2026, 11, 20, tzinfo=UTC)),  # before the start
        (None, RecordingStatus.VALIDATED, in_range),  # no mission, so no theme
    )
    listed = (await client.get(OWN, headers=collaborator_headers)).json()["items"][0]
    assert listed["hoursRecorded"] == 1.5 and listed["hoursValidated"] == 1.0
    assert listed["progressPercent"] == 50 and listed["budgetCommittedGnf"] == 500_000

    # Hours per day, from the start date to "today", within the campaign dates
    async with session_scope() as s:
        stored = await s.get(m.Campaign, campaign["id"])
        progress = await CampaignService(s).with_progress(stored, today=date(2026, 12, 16))
    assert progress["daily"][0]["date"] == date(2026, 12, 1) and len(progress["daily"]) == 16
    day = next(row for row in progress["daily"] if row["date"] == date(2026, 12, 10))
    assert day == {"date": date(2026, 12, 10), "hours_recorded": 1.5, "hours_validated": 1.0}

    # Once a mission is linked, only the voices of the linked missions count
    async with session_scope() as s:
        (await s.get(m.Prompt, PULAR_PROMPTS[0])).campaign_id = campaign["id"]
    linked = (await client.get(f"{OWN}/{campaign['id']}", headers=collaborator_headers)).json()
    assert linked["missionsCount"] == 1 and linked["hoursValidated"] == 0.5 and linked["progressPercent"] == 25

    # Past the goal, the committed budget stays at the budget
    over = await client.patch(f"{OWN}/{campaign['id']}", headers=collaborator_headers, json={"targetHours": 1})
    assert over.json()["progressPercent"] == 50
    await _voices(
        (PULAR_PROMPTS[0], RecordingStatus.VALIDATED, in_range), (PULAR_PROMPTS[0], RecordingStatus.VALIDATED, in_range)
    )
    done = (await client.get(f"{OWN}/{campaign['id']}", headers=collaborator_headers)).json()
    assert done["progressPercent"] == 150 and done["budgetCommittedGnf"] == 1_000_000


async def test_collaborator_sees_only_own_campaigns(
    client: AsyncClient, collaborator_headers: dict, admin_headers: dict, linguist_headers: dict
) -> None:
    mine = await _create(client, collaborator_headers)
    other = await _second_collaborator(client)

    assert (await client.get(OWN, headers=other)).json()["total"] == 0
    assert (await client.get(f"{OWN}/{mine['id']}", headers=other)).status_code == 404
    assert (await client.patch(f"{OWN}/{mine['id']}", headers=other, json={"title": "Pris"})).status_code == 404
    assert (await client.post(f"{OWN}/{mine['id']}/submit", headers=other)).status_code == 404

    # Neither the admin list nor the status changes are open to a collaborator
    assert (await client.get(ADMIN, headers=collaborator_headers)).status_code == 403
    assert (
        await client.post(f"{ADMIN}/{mine['id']}/status", headers=collaborator_headers, json={"status": "active"})
    ).status_code == 403
    # A linguist has no campaign at all
    assert (await client.get(OWN, headers=linguist_headers)).status_code == 403

    everything = (await client.get(ADMIN, headers=admin_headers)).json()
    assert [c["id"] for c in everything["items"]] == [mine["id"]]
    assert everything["items"][0]["createdByName"] == "ONG Santé Test"


async def test_status_changes(client: AsyncClient, collaborator_headers: dict, admin_headers: dict) -> None:
    draft = await _create(client, collaborator_headers)
    # A draft is not handled by the administrators
    refused = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "active"})
    assert refused.status_code == 409

    sent = await client.post(f"{OWN}/{draft['id']}/submit", headers=collaborator_headers)
    assert sent.status_code == 200 and sent.json()["status"] == "soumise"
    assert (await client.post(f"{OWN}/{draft['id']}/submit", headers=collaborator_headers)).status_code == 409
    locked = await client.patch(f"{OWN}/{draft['id']}", headers=collaborator_headers, json={"title": "Autre titre"})
    assert locked.status_code == 409

    waiting = (await client.get(ADMIN, headers=admin_headers, params={"status": "soumise"})).json()
    assert waiting["total"] == 1
    active = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "active"})
    assert active.status_code == 200 and active.json()["status"] == "active"
    again = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "active"})
    assert again.status_code == 409
    back = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "brouillon"})
    assert back.status_code == 422
    finished = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "terminee"})
    assert finished.status_code == 200 and finished.json()["status"] == "terminee"
    closed = await client.post(f"{ADMIN}/{draft['id']}/status", headers=admin_headers, json={"status": "active"})
    assert closed.status_code == 409

    # Sent at creation, then turned down (finished) without being activated
    direct = await _create(client, collaborator_headers, submit=True, title="Envoyée tout de suite")
    assert direct["status"] == "soumise"
    ended = await client.post(f"{ADMIN}/{direct['id']}/status", headers=admin_headers, json={"status": "terminee"})
    assert ended.json()["status"] == "terminee"

    journal = (await client.get("/api/v1/admin/audit-logs", headers=admin_headers, params={"limit": 50})).json()
    campaign_actions = [(e["action"], e["resource"]) for e in journal["items"] if e["module"] == "Campagnes"]
    assert ("Création", "2 heures de pular au quotidien") in campaign_actions
    assert sum(1 for action, _ in campaign_actions if action == "Changement de statut") == 4


async def test_campaign_input_is_checked(client: AsyncClient, collaborator_headers: dict) -> None:
    backwards = await client.post(OWN, headers=collaborator_headers, json=_payload(endsOn="2026-11-01"))
    assert backwards.status_code == 422
    unknown = await client.post(OWN, headers=collaborator_headers, json=_payload(languageCode="xyz"))
    assert unknown.status_code == 422
    theme = await client.post(OWN, headers=collaborator_headers, json=_payload(theme="football"))
    assert theme.status_code == 422


async def test_samples_are_validated_voices_without_speaker(
    client: AsyncClient, collaborator_headers: dict, linguist_headers: dict
) -> None:
    at = datetime(2026, 12, 10, tzinfo=UTC)
    good, waiting = await _voices(
        (SOUSSOU_PROMPT, RecordingStatus.VALIDATED, at), (SOUSSOU_PROMPT, RecordingStatus.PENDING, at), language="sus"
    )
    samples = await client.get(SAMPLES, headers=collaborator_headers, params={"languageCode": "sus"})
    assert samples.status_code == 200
    assert samples.json() == [
        {"id": good, "languageCode": "sus", "theme": "salutations", "durationMs": HALF_HOUR, "promptTextFr": "Bonjour."}
    ]
    other_theme = await client.get(
        SAMPLES, headers=collaborator_headers, params={"languageCode": "sus", "theme": "sante"}
    )
    assert other_theme.json() == []

    audio = await client.get(f"{SAMPLES}/{good}/audio", headers=collaborator_headers)
    assert audio.status_code == 200 and audio.headers["content-type"].startswith("audio/")
    assert (await client.get(f"{SAMPLES}/{waiting}/audio", headers=collaborator_headers)).status_code == 404
    assert (await client.get(SAMPLES, headers=linguist_headers, params={"languageCode": "sus"})).status_code == 403


async def test_samples_leave_out_voices_with_an_open_flag(client: AsyncClient, collaborator_headers: dict) -> None:
    at = datetime(2026, 12, 10, tzinfo=UTC)
    flagged, kept = await _voices(
        (SOUSSOU_PROMPT, RecordingStatus.VALIDATED, at), (SOUSSOU_PROMPT, RecordingStatus.VALIDATED, at), language="sus"
    )
    async with session_scope() as s:
        s.add(m.RecordingFlag(recording_id=flagged, reason="Fort bruit de fond.", status=FlagStatus.OPEN))
        s.add(m.RecordingFlag(recording_id=kept, reason="Réécoutée, gardée.", status=FlagStatus.RESOLVED))

    samples = await client.get(SAMPLES, headers=collaborator_headers, params={"languageCode": "sus"})
    assert [sample["id"] for sample in samples.json()] == [kept]
    assert (await client.get(f"{SAMPLES}/{flagged}/audio", headers=collaborator_headers)).status_code == 404
    assert (await client.get(f"{SAMPLES}/{kept}/audio", headers=collaborator_headers)).status_code == 200
