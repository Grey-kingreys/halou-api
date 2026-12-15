"""Tests du parcours de l'application : inscription sans compte, consignes, envoi hors connexion, écoutes, retrait."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import update

from app.database.models import Assignment, Prompt
from app.database.session import session_scope
from tests.conftest import make_wav, register_device


PROMPT = "00000000-0000-4000-8000-000000000000"


async def _send(client: AsyncClient, headers: dict, recording_id: str | None = None, **extra: object):
    data = {
        "id": recording_id or str(uuid.uuid4()),
        "durationMs": "1500",
        "recordedAt": datetime.now(UTC).isoformat(),
        "promptId": PROMPT,
    } | {k: str(v) for k, v in extra.items()}
    return await client.post(
        "/api/v1/recordings", headers=headers, data=data, files={"file": ("voix.wav", make_wav(), "audio/wav")}
    )


async def test_languages_and_offline_pack(client: AsyncClient, seeded: None) -> None:
    languages = (await client.get("/api/v1/languages")).json()
    assert [lang["code"] for lang in languages] == ["fuf", "sus", "emk"]
    pack = (await client.get("/api/v1/languages/fuf/pack")).json()
    assert pack["language"]["nativeName"] == "Pulaar"
    assert "appuyer_pour_parler" in pack["missingVoiceGuides"]
    assert {o["code"] for o in pack["options"]["genders"]} == {"femme", "homme", "non_precise"}
    assert (await client.get("/api/v1/languages/xxx/pack")).status_code == 404


def _identity(**extra: object) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "deviceSecret": secrets.token_urlsafe(32),
        "languageCode": "fuf",
        "consent": {"accepted": True, "method": "bouton", "version": "2026-12"},
    } | extra


async def test_registration_requires_consent_and_no_personal_data(client: AsyncClient, seeded: None) -> None:
    refused = await client.post(
        "/api/v1/contributors", json=_identity(consent={"accepted": False, "method": "bouton", "version": "2026-12"})
    )
    assert refused.status_code == 422
    unknown_field = await client.post("/api/v1/contributors", json=_identity(name="Aïssatou"))
    assert unknown_field.status_code == 422  # aucun champ d'identité accepté
    headers = await register_device(client, "sus")
    me = (await client.get("/api/v1/me", headers=headers)).json()
    assert me["languageCode"] == "sus" and me["ageRange"] is None
    assert (await client.get("/api/v1/me", headers={"X-Device-Token": "faux"})).status_code == 401


async def test_offline_identity_sync_is_idempotent_and_keeps_phone_consent_date(
    client: AsyncClient, seeded: None
) -> None:
    given_at = "2026-12-14T09:30:00+00:00"
    identity = _identity(consent={"accepted": True, "method": "vocal", "version": "2026-12", "givenAt": given_at})
    first = await client.post("/api/v1/contributors", json=identity)
    assert first.status_code == 201 and first.json()["result"] == "accepte"
    assert first.json()["contributor"]["consentGivenAt"].startswith("2026-12-14T09:30")
    again = await client.post("/api/v1/contributors", json=identity)
    assert again.status_code == 200 and again.json()["result"] == "deja_recu"
    stolen = await client.post("/api/v1/contributors", json=identity | {"deviceSecret": secrets.token_urlsafe(32)})
    assert stolen.status_code == 409  # même identifiant, autre secret
    future = _identity(
        consent={"accepted": True, "method": "bouton", "version": "2026-12", "givenAt": "2099-01-01T00:00:00Z"}
    )
    created = (await client.post("/api/v1/contributors", json=future)).json()
    assert not created["contributor"]["consentGivenAt"].startswith("2099")


async def _batch(client: AsyncClient, headers: dict, **body: object) -> list[dict]:
    response = await client.post("/api/v1/missions/batch", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["missions"]


async def test_batch_is_reserved_and_returned_again_until_done(client: AsyncClient, device: dict) -> None:
    missions = await _batch(client, device)
    assert len(missions) == 3 and all(m["audioUrl"] and m["expiresAt"] for m in missions)
    assert {m["languageCode"] for m in missions} == {"fuf"}
    # Lot redemandé (réponse perdue) : les mêmes missions, rien de plus
    assert {m["id"] for m in await _batch(client, device)} == {m["id"] for m in missions}
    assert (await _send(client, device)).status_code == 201
    remaining = await _batch(client, device)
    assert PROMPT not in {m["id"] for m in remaining} and len(remaining) == 2


async def test_full_mission_leaves_the_circuit_and_reservations_count(client: AsyncClient, seeded: None) -> None:
    async with session_scope() as s:
        (await s.get(Prompt, PROMPT)).quota = 2
    phones = [await register_device(client) for _ in range(3)]
    first = {m["id"] for m in await _batch(client, phones[0])}
    second = {m["id"] for m in await _batch(client, phones[1])}
    third = {m["id"] for m in await _batch(client, phones[2])}
    assert PROMPT in first and PROMPT in second
    assert PROMPT not in third  # 2 réservations en cours = quota atteint


async def test_expired_reservation_returns_to_the_circuit(client: AsyncClient, seeded: None) -> None:
    async with session_scope() as s:
        (await s.get(Prompt, PROMPT)).quota = 1
    holder, other = await register_device(client), await register_device(client)
    assert PROMPT in {m["id"] for m in await _batch(client, holder)}
    assert PROMPT not in {m["id"] for m in await _batch(client, other)}
    async with session_scope() as s:
        await s.execute(update(Assignment).values(expires_at=datetime(2026, 1, 1, tzinfo=UTC)))
    late = await register_device(client)
    assert PROMPT in {m["id"] for m in await _batch(client, late)}


async def test_gaps_first_least_covered_mission_then_missing_gender(client: AsyncClient, seeded: None) -> None:
    second = "00000000-0000-4000-8000-000000000001"
    for _ in range(2):  # deux voix d'hommes sur PROMPT
        await _send(client, await register_device(client, gender="homme"))
    newcomer = await register_device(client, gender="homme")
    assert (await _batch(client, newcomer, size=1))[0]["id"] != PROMPT  # la mission la plus couverte passe après
    # À couverture égale (une voix chacune), une femme reçoit d'abord celle où les femmes manquent
    await _send(client, await register_device(client, gender="femme"), promptId=second)
    async with session_scope() as s:
        (await s.get(Prompt, "00000000-0000-4000-8000-000000000002")).status = "Archivé"
        (await s.get(Prompt, PROMPT)).quota = 50
    await _send(client, await register_device(client, gender="homme"), promptId=second)
    # PROMPT : 2 voix (hommes) ; second : 2 voix (1 femme, 1 homme). Couverture égale.
    woman = await register_device(client, gender="femme")
    assert (await _batch(client, woman, size=1))[0]["id"] == PROMPT


async def test_offline_resend_is_idempotent(client: AsyncClient, device: dict) -> None:
    recording_id = str(uuid.uuid4())
    first = await _send(client, device, recording_id)
    assert first.status_code == 201
    assert first.json()["result"] == "accepte" and first.json()["status"] == "en_attente"
    again = await _send(client, device, recording_id)
    assert again.status_code == 200 and again.json()["result"] == "deja_recu"
    other_phone = await register_device(client)
    assert (await _send(client, other_phone, recording_id)).status_code == 409
    status = await client.post(
        "/api/v1/sync/status", headers=device, json={"recordingIds": [recording_id, str(uuid.uuid4())]}
    )
    assert status.json()["receivedRecordings"] == [recording_id]


async def test_upload_checks_format_duration_and_checksum(client: AsyncClient, device: dict) -> None:
    not_audio = await client.post(
        "/api/v1/recordings",
        headers=device,
        data={"id": str(uuid.uuid4()), "durationMs": "1500", "recordedAt": datetime.now(UTC).isoformat()},
        files={"file": ("voix.wav", b"<html>pas un son</html>", "audio/wav")},
    )
    assert not_audio.status_code == 422
    assert (await _send(client, device, durationMs=100)).status_code == 422
    corrupted = await _send(client, device, checksumSha256="0" * 64)
    assert corrupted.status_code == 422 and corrupted.json()["error"]["details"]["field"] == "checksumSha256"
    good = await _send(client, device, checksumSha256=hashlib.sha256(make_wav()).hexdigest())
    assert good.status_code == 201


async def test_community_validation_reaches_consensus(client: AsyncClient, device: dict) -> None:
    recording_id = (await _send(client, device)).json()["id"]
    # L'auteur ne juge pas sa propre voix et ne la voit pas dans ses écoutes
    assert (await client.get("/api/v1/validation-tasks", headers=device)).json() == []
    own = await client.post(
        "/api/v1/validations",
        headers=device,
        json={"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": "oui"}]},
    )
    assert own.json()["items"][0] == {
        "id": own.json()["items"][0]["id"],
        "result": "refuse",
        "code": "propre_enregistrement",
    }

    for _ in range(2):
        listener = await register_device(client)
        tasks = (await client.get("/api/v1/validation-tasks", headers=listener)).json()
        assert tasks[0]["id"] == recording_id
        audio = await client.get(tasks[0]["audioUrl"], headers=listener)
        assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
        vote_id = str(uuid.uuid4())
        batch = {"items": [{"id": vote_id, "recordingId": recording_id, "vote": "oui"}]}
        assert (await client.post("/api/v1/validations", headers=listener, json=batch)).json()["items"][0][
            "result"
        ] == "accepte"
        resent = (await client.post("/api/v1/validations", headers=listener, json=batch)).json()
        assert resent["items"][0]["result"] == "deja_recu"
    stats = (await client.get("/api/v1/me/stats", headers=device)).json()
    assert stats["recordingsValidated"] == 1 and stats["recordings"] == 1


async def test_withdrawal_deletes_voices_and_revokes_token(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    recording_id = (await _send(client, device)).json()["id"]
    assert (
        await client.get(f"/api/v1/admin/recordings/{recording_id}/audio", headers=admin_headers)
    ).status_code == 200
    assert (await client.delete("/api/v1/me", headers=device)).status_code == 204
    assert (await client.get("/api/v1/me", headers=device)).status_code == 401
    detail = (await client.get(f"/api/v1/admin/recordings/{recording_id}", headers=admin_headers)).json()
    assert detail["status"] == "retire" and detail["speakerGender"] == "femme"
    assert (
        await client.get(f"/api/v1/admin/recordings/{recording_id}/audio", headers=admin_headers)
    ).status_code == 404
    export = await client.get("/api/v1/admin/exports/dataset.csv?status=retire", headers=admin_headers)
    assert recording_id not in export.text
