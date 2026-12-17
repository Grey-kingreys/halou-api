"""Tests du back-office : consignes, contrôle linguistique, tableau de bord, export, permissions."""

import io
import uuid
from datetime import UTC, datetime

from httpx import AsyncClient

from app.database import models as m
from app.database.session import session_scope
from tests.conftest import make_wav, register_challenger, register_device


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def test_image_prompt_is_published_without_audio_but_not_without_image(
    client: AsyncClient, linguist_headers: dict, device: dict
) -> None:
    created = await client.post(
        "/api/v1/admin/prompts",
        headers=linguist_headers,
        json={"languageCode": "sus", "kind": "decrire_image", "theme": "commerce", "textFr": "Que vois-tu au marché ?"},
    )
    assert created.status_code == 201 and created.json()["status"] == "Brouillon"
    prompt_id = created.json()["id"]
    refused = await client.post(
        f"/api/v1/admin/prompts/{prompt_id}/status", headers=linguist_headers, json={"status": "Publié"}
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["missing"] == ["imageUrl"]
    image = {"file": ("marche.png", PNG, "image/png")}
    assert (
        await client.put(f"/api/v1/admin/prompts/{prompt_id}/image", headers=linguist_headers, files=image)
    ).status_code == 200
    publish = f"/api/v1/admin/prompts/{prompt_id}/status"
    no_label = await client.post(publish, headers=linguist_headers, json={"status": "Publié"})
    assert no_label.status_code == 422 and set(no_label.json()["error"]["details"]["missing"]) == {
        "wordFr",
        "sentenceFr",
    }
    only_word = await client.patch(
        f"/api/v1/admin/prompts/{prompt_id}", headers=linguist_headers, json={"wordFr": "tomate"}
    )
    assert only_word.status_code == 200 and only_word.json()["wordFr"] == "tomate"
    no_sentence = await client.post(publish, headers=linguist_headers, json={"status": "Publié"})
    assert no_sentence.json()["error"]["details"]["missing"] == ["sentenceFr"]
    labelled = {"sentenceFr": "Des tomates rouges sur un étal."}
    await client.patch(f"/api/v1/admin/prompts/{prompt_id}", headers=linguist_headers, json=labelled)
    published = await client.post(publish, headers=linguist_headers, json={"status": "Publié"})
    assert published.status_code == 200 and published.json()["sentenceFr"] == labelled["sentenceFr"]
    assert published.json()["audioUrl"] is None
    tasks = (await client.get("/api/v1/tasks?languageCode=sus", headers=device)).json()
    sent = next(task for task in tasks if task["id"] == prompt_id)
    assert sent["audioUrl"] is None and sent["imageUrl"].startswith("/media/prompts/sus/")
    # The texts of a picture would give the answer away: kept for the back office, never sent to a phone.
    assert published.json()["textFr"] == "Que vois-tu au marché ?"
    assert sent["textFr"] is None and sent["textNative"] is None
    data = {
        "id": str(uuid.uuid4()),
        "promptId": prompt_id,
        "durationMs": "1500",
        "recordedAt": datetime.now(UTC).isoformat(),
    }
    voice = {"file": ("voix.wav", make_wav(), "audio/wav")}
    speaker = await register_device(client, "sus")
    assert (await client.post("/api/v1/recordings", headers=speaker, data=data, files=voice)).status_code == 201
    listener = await register_challenger(client, "sus")
    to_judge = (await client.get("/api/v1/validation-tasks", headers=listener)).json()
    judged = next(task["prompt"] for task in to_judge if task["id"] == data["id"])
    assert judged["id"] == prompt_id and judged["textFr"] is None and judged["textNative"] is None


async def test_other_prompts_are_published_without_audio_but_not_without_text(
    client: AsyncClient, linguist_headers: dict, device: dict
) -> None:
    published_ids = {}
    for kind, field in (("ecouter_repeter", "textNative"), ("repondre_question", "textFr"), ("parole_libre", "textFr")):
        created = await client.post(
            "/api/v1/admin/prompts",
            headers=linguist_headers,
            json={"languageCode": "sus", "kind": kind, "theme": "commerce", "textFr": "  "},
        )
        prompt = f"/api/v1/admin/prompts/{created.json()['id']}"
        # An audio alone does not replace the text.
        files = {"file": ("consigne.wav", make_wav(), "audio/wav")}
        if kind == "parole_libre":
            assert (await client.put(f"{prompt}/audio", headers=linguist_headers, files=files)).status_code == 200
        refused = await client.post(f"{prompt}/status", headers=linguist_headers, json={"status": "Publié"})
        assert refused.status_code == 422
        assert refused.json()["error"]["details"]["missing"] == ["textFr"]
        await client.patch(prompt, headers=linguist_headers, json={field: "Au marché"})
        published = await client.post(f"{prompt}/status", headers=linguist_headers, json={"status": "Publié"})
        assert published.status_code == 200
        assert (published.json()["audioUrl"] is None) == (kind != "parole_libre")
        published_ids[created.json()["id"]] = field
    # The phone receives the text it must show.
    tasks = (await client.get("/api/v1/tasks?languageCode=sus", headers=device)).json()
    sent = {task["id"]: task for task in tasks}
    assert all(sent[prompt_id][field] == "Au marché" for prompt_id, field in published_ids.items())


async def test_voice_guide_upload_fills_pack(client: AsyncClient, linguist_headers: dict) -> None:
    files = {"file": ("guide.wav", make_wav(), "audio/wav")}
    response = await client.put(
        "/api/v1/admin/languages/emk/voice-guides/consentement", headers=linguist_headers, files=files
    )
    assert response.status_code == 200
    pack = (await client.get("/api/v1/languages/emk/pack")).json()
    assert pack["voiceGuides"]["consentement"].startswith("/media/guides/emk/")
    assert "consentement" not in pack["missingVoiceGuides"]
    for old in ("bienvenue", "consigne_audio", "inconnu"):
        bad = await client.put(f"/api/v1/admin/languages/emk/voice-guides/{old}", headers=linguist_headers, files=files)
        assert bad.status_code == 422


async def test_only_four_voice_guides_are_expected(client: AsyncClient, seeded: None) -> None:
    keys = (await client.get("/api/v1/profile-options")).json()["voiceGuideKeys"]
    assert list(keys) == ["choisir_langue", "consentement", "aucune_mission", "consigne_mission"]
    pack = (await client.get("/api/v1/languages/fuf/pack")).json()
    assert pack["missingVoiceGuides"] == sorted(keys)


async def test_old_guide_rows_are_ignored(client: AsyncClient, linguist_headers: dict) -> None:
    async with session_scope() as session:
        session.add(m.VoiceGuide(language_code="emk", key="bienvenue", audio_url="/media/guides/emk/old.ogg"))
    pack = (await client.get("/api/v1/languages/emk/pack")).json()
    assert "bienvenue" not in pack["voiceGuides"]
    listed = (await client.get("/api/v1/admin/languages/emk/voice-guides", headers=linguist_headers)).json()
    assert listed == []


async def test_review_dashboard_and_export(
    client: AsyncClient, device: dict, linguist_headers: dict, analyst_headers: dict
) -> None:
    rec = await client.post(
        "/api/v1/recordings",
        headers=device,
        data={
            "id": str(uuid.uuid4()),
            "durationMs": "3600",
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": "00000000-0000-4000-8000-000000000000",
        },
        files={"file": ("v.wav", io.BytesIO(make_wav()), "audio/wav")},
    )
    recording_id = rec.json()["id"]
    reviewed = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}",
        headers=linguist_headers,
        json={"status": "valide", "transcription": "Jam waali"},
    )
    assert reviewed.status_code == 200 and reviewed.json()["status"] == "valide"
    dashboard = (await client.get("/api/v1/admin/dashboard", headers=analyst_headers)).json()
    assert dashboard["recordingsValidated"] == 1 and dashboard["byGender"] == {"femme": 1}
    assert dashboard["languages"][0]["code"] == "fuf" and dashboard["languages"][0]["contributors"] == 1
    export = await client.get("/api/v1/admin/exports/dataset.csv?languageCode=fuf", headers=analyst_headers)
    assert export.status_code == 200 and "Jam waali" in export.text and recording_id in export.text
    # Le linguiste n'exporte pas, l'analyste ne contrôle pas
    assert (await client.get("/api/v1/admin/exports/dataset.csv", headers=linguist_headers)).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/admin/recordings/{recording_id}", headers=analyst_headers, json={"status": "rejete"}
        )
    ).status_code == 403
    contributors = (await client.get("/api/v1/admin/contributors", headers=analyst_headers)).json()
    assert contributors["total"] == 1 and contributors["items"][0]["recordingsCount"] == 1


MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + b"\x00" * 64


async def test_language_cannot_open_without_name_audio(client: AsyncClient, linguist_headers: dict) -> None:
    draft = await client.post(
        "/api/v1/admin/languages",
        headers=linguist_headers,
        json={"code": "kpe", "name": "Kpelle", "nativeName": "Kpɛlɛwoo"},
    )
    assert draft.status_code == 201
    assert draft.json()["isActive"] is False and draft.json()["nameAudioUrl"] is None
    refused = await client.patch("/api/v1/admin/languages/kpe", headers=linguist_headers, json={"isActive": True})
    assert refused.status_code == 422 and refused.json()["error"]["details"]["missing"] == ["nameAudio"]
    open_at_creation = await client.post(
        "/api/v1/admin/languages",
        headers=linguist_headers,
        json={"code": "zzz", "name": "Zzz", "nativeName": "Zzz", "isActive": True},
    )
    assert open_at_creation.status_code == 422
    # Brouillon sans audio : absent de la liste de l'application et de son paquet
    assert "kpe" not in [lang["code"] for lang in (await client.get("/api/v1/languages")).json()]
    assert (await client.get("/api/v1/languages/kpe/pack")).status_code == 404

    sent = await client.put(
        "/api/v1/admin/languages/kpe/name-audio",
        headers=linguist_headers,
        files={"file": ("nom.mp3", MP3, "audio/mpeg")},
    )
    assert sent.status_code == 200 and sent.json()["nameAudioUrl"].startswith("/media/languages/kpe/")
    opened = await client.patch("/api/v1/admin/languages/kpe", headers=linguist_headers, json={"isActive": True})
    assert opened.status_code == 200
    listed = {lang["code"]: lang for lang in (await client.get("/api/v1/languages")).json()}
    assert listed["kpe"]["nameAudioUrl"] == sent.json()["nameAudioUrl"]
    served = await client.get(sent.json()["nameAudioUrl"])
    assert served.status_code == 200 and served.content == MP3

    # Une langue ouverte garde son audio ; fermée, on peut le retirer
    assert (await client.delete("/api/v1/admin/languages/kpe/name-audio", headers=linguist_headers)).status_code == 422
    await client.patch("/api/v1/admin/languages/kpe", headers=linguist_headers, json={"isActive": False})
    removed = await client.delete("/api/v1/admin/languages/kpe/name-audio", headers=linguist_headers)
    assert removed.status_code == 200 and removed.json()["nameAudioUrl"] is None
