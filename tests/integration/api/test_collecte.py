"""Tests du parcours de l'application : inscription sans compte, consignes, envoi hors connexion, écoutes, retrait."""

import hashlib
import uuid
from datetime import UTC, datetime

from httpx import AsyncClient

from tests.conftest import SOUSSOU_PROMPT, make_wav, register_challenger, register_device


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
    assert all(lang["nameAudioUrl"].startswith("/media/languages/") for lang in languages)
    pack = (await client.get("/api/v1/languages/fuf/pack")).json()
    assert pack["language"]["nameAudioUrl"] == "/media/languages/fuf/name.mp3"
    assert pack["language"]["nativeName"] == "Pulaar"
    assert "appuyer_pour_parler" in pack["missingVoiceGuides"]
    assert {o["code"] for o in pack["options"]["genders"]} == {"femme", "homme", "non_precise"}
    assert (await client.get("/api/v1/languages/xxx/pack")).status_code == 404


async def test_registration_requires_consent_and_no_personal_data(client: AsyncClient, seeded: None) -> None:
    refused = await client.post(
        "/api/v1/contributors",
        json={"languageCode": "fuf", "consent": {"accepted": False, "method": "bouton", "version": "2026-12"}},
    )
    assert refused.status_code == 422
    unknown_field = await client.post(
        "/api/v1/contributors",
        json={
            "languageCode": "fuf",
            "name": "Aïssatou",
            "consent": {"accepted": True, "method": "vocal", "version": "1"},
        },
    )
    assert unknown_field.status_code == 422  # aucun champ d'identité accepté
    headers = await register_device(client, "sus")
    me = (await client.get("/api/v1/me", headers=headers)).json()
    assert me["languageCode"] == "sus" and me["ageRange"] is None
    assert (await client.get("/api/v1/me", headers={"X-Device-Token": "faux"})).status_code == 401


async def test_tasks_exclude_drafts_and_already_recorded(client: AsyncClient, device: dict) -> None:
    tasks = (await client.get("/api/v1/tasks", headers=device)).json()
    assert len(tasks) == 3 and all(t["audioUrl"] for t in tasks)
    assert (await _send(client, device)).status_code == 201
    tasks = (await client.get("/api/v1/tasks", headers=device)).json()
    assert PROMPT not in {t["id"] for t in tasks}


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


async def test_voice_requires_a_known_prompt(client: AsyncClient, device: dict) -> None:
    base = {"id": str(uuid.uuid4()), "durationMs": "1500", "recordedAt": datetime.now(UTC).isoformat()}
    files = {"file": ("voix.wav", make_wav(), "audio/wav")}
    missing = await client.post("/api/v1/recordings", headers=device, data=base, files=files)
    assert missing.status_code == 422
    unknown = await client.post(
        "/api/v1/recordings", headers=device, data=base | {"promptId": str(uuid.uuid4())}, files=files
    )
    assert unknown.status_code == 422 and unknown.json()["error"]["details"]["field"] == "promptId"
    invalid = await client.post("/api/v1/recordings", headers=device, data=base | {"promptId": "x"}, files=files)
    assert invalid.status_code == 422 and invalid.json()["error"]["details"]["field"] == "promptId"


async def test_tasks_carry_word_and_sentence(client: AsyncClient, device: dict) -> None:
    tasks = {t["id"]: t for t in (await client.get("/api/v1/tasks", headers=device)).json()}
    assert tasks[PROMPT]["wordFr"] == "mot0" and tasks[PROMPT]["sentenceFr"] == "Phrase de l'image 0."


async def test_export_labels_each_voice_with_word_and_sentence(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    recording_id = (await _send(client, device)).json()["id"]
    for _ in range(3):
        listener = await register_challenger(client)
        batch = {"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": "oui"}]}
        await client.post("/api/v1/validations", headers=listener, json=batch)
    export = await client.get("/api/v1/admin/exports/dataset.csv?languageCode=fuf", headers=admin_headers)
    lines = export.text.lstrip("\ufeff").splitlines()
    header, row = lines[0].split(";"), dict(zip(lines[0].split(";"), lines[1].split(";"), strict=True))
    assert header[:6] == ["id", "id_consigne", "mot_fr", "phrase_fr", "langue", "fichier"]
    assert (row["id"], row["id_consigne"], row["mot_fr"], row["phrase_fr"]) == (
        recording_id,
        PROMPT,
        "mot0",
        "Phrase de l'image 0.",
    )
    assert row["langue"] == "fuf" and row["fichier"] and row["duree_ms"] == "1500"


async def test_upload_checks_format_duration_and_checksum(client: AsyncClient, device: dict) -> None:
    not_audio = await client.post(
        "/api/v1/recordings",
        headers=device,
        data={
            "id": str(uuid.uuid4()),
            "durationMs": "1500",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": PROMPT,
        },
        files={"file": ("voix.wav", b"<html>pas un son</html>", "audio/wav")},
    )
    assert not_audio.status_code == 422
    assert (await _send(client, device, durationMs=100)).status_code == 422
    corrupted = await _send(client, device, checksumSha256="0" * 64)
    assert corrupted.status_code == 422 and corrupted.json()["error"]["details"]["field"] == "checksumSha256"
    good = await _send(client, device, checksumSha256=hashlib.sha256(make_wav()).hexdigest())
    assert good.status_code == 201


async def test_community_validation_reaches_consensus(client: AsyncClient, seeded: None, admin_headers: dict) -> None:
    device = await register_challenger(client)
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

    for index in range(3):
        if index == 2:
            # 2 avis positifs ne suffisent pas : la voix n'est pas encore dans le jeu de données
            stats = (await client.get("/api/v1/me/stats", headers=device)).json()
            assert stats["recordingsValidated"] == 0
            before = await client.get("/api/v1/admin/exports/dataset.csv", headers=admin_headers)
            assert recording_id not in before.text
        listener = await register_challenger(client)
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
    after = await client.get("/api/v1/admin/exports/dataset.csv", headers=admin_headers)
    assert recording_id in after.text


async def test_listening_and_voting_stay_in_own_language(
    client: AsyncClient, device: dict, admin_headers: dict
) -> None:
    pular_id = (await _send(client, device)).json()["id"]
    soussou_author = await register_device(client, "sus")
    soussou_id = str(uuid.uuid4())
    sent = await client.post(
        "/api/v1/recordings",
        headers=soussou_author,
        data={
            "id": soussou_id,
            "durationMs": "1500",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": SOUSSOU_PROMPT,
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )
    assert sent.status_code == 201

    listener = await register_challenger(client, "fuf")
    tasks = (await client.get("/api/v1/validation-tasks", headers=listener)).json()
    assert [t["id"] for t in tasks] == [pular_id]
    # Asking for another language is refused, never served
    other = await client.get("/api/v1/validation-tasks?languageCode=sus", headers=listener)
    assert other.status_code == 422 and other.json()["error"]["details"]["field"] == "languageCode"
    same = await client.get("/api/v1/validation-tasks?languageCode=fuf", headers=listener)
    assert [t["id"] for t in same.json()] == [pular_id]

    # Voting on a Soussou voice is refused and counts nothing; the batch itself does not fail
    batch = {
        "items": [
            {"id": str(uuid.uuid4()), "recordingId": soussou_id, "vote": "oui"},
            {"id": str(uuid.uuid4()), "recordingId": pular_id, "vote": "oui"},
        ]
    }
    items = (await client.post("/api/v1/validations", headers=listener, json=batch)).json()["items"]
    assert (items[0]["result"], items[0]["code"]) == ("refuse", "autre_langue")
    assert items[1]["result"] == "accepte"
    detail = (await client.get(f"/api/v1/admin/recordings/{soussou_id}", headers=admin_headers)).json()
    assert detail["votesYes"] == 0 and detail["votesNo"] == 0

    # Changing language moves the rules along
    assert (await client.patch("/api/v1/me", headers=listener, json={"languageCode": "sus"})).status_code == 200
    tasks = (await client.get("/api/v1/validation-tasks", headers=listener)).json()
    assert [t["id"] for t in tasks] == [soussou_id]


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


async def test_listening_routes_require_a_challenger_account(client: AsyncClient, device: dict) -> None:
    recording_id = (await _send(client, device)).json()["id"]
    anonymous = await register_device(client)
    vote = {"items": [{"id": str(uuid.uuid4()), "recordingId": recording_id, "vote": "oui"}]}
    refused = [
        await client.get("/api/v1/validation-tasks", headers=anonymous),
        await client.get(f"/api/v1/recordings/{recording_id}/audio", headers=anonymous),
        await client.post("/api/v1/validations", headers=anonymous, json=vote),
    ]
    for response in refused:
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "compte_requis"
        assert response.json()["error"]["message"] == "Créez votre compte pour écouter et juger les voix."
    # Nothing was counted
    own_audio = await client.get(f"/api/v1/recordings/{recording_id}/audio", headers=device)
    assert own_audio.status_code == 200  # one's own voice stays reachable without account

    challenger = await register_challenger(client)
    assert [t["id"] for t in (await client.get("/api/v1/validation-tasks", headers=challenger)).json()] == [
        recording_id
    ]
    assert (await client.get(f"/api/v1/recordings/{recording_id}/audio", headers=challenger)).status_code == 200
    accepted = await client.post("/api/v1/validations", headers=challenger, json=vote)
    assert accepted.json()["items"][0]["result"] == "accepte"
