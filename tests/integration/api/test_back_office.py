"""Tests du back-office : consignes, contrôle linguistique, tableau de bord, export, permissions."""

import io
import uuid
from datetime import UTC, datetime

from httpx import AsyncClient

from tests.conftest import make_wav


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def test_prompt_cannot_be_published_without_voice(client: AsyncClient, linguist_headers: dict) -> None:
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
    assert set(refused.json()["error"]["details"]["missing"]) == {"audioUrl", "imageUrl"}
    files = {"file": ("consigne.wav", make_wav(), "audio/wav")}
    assert (
        await client.put(f"/api/v1/admin/prompts/{prompt_id}/audio", headers=linguist_headers, files=files)
    ).status_code == 200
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
    assert published.status_code == 200 and published.json()["audioUrl"].startswith("/media/prompts/sus/")


async def test_voice_guide_upload_fills_pack(client: AsyncClient, linguist_headers: dict) -> None:
    files = {"file": ("bienvenue.wav", make_wav(), "audio/wav")}
    response = await client.put(
        "/api/v1/admin/languages/emk/voice-guides/bienvenue", headers=linguist_headers, files=files
    )
    assert response.status_code == 200
    pack = (await client.get("/api/v1/languages/emk/pack")).json()
    assert pack["voiceGuides"]["bienvenue"].startswith("/media/guides/emk/")
    assert "bienvenue" not in pack["missingVoiceGuides"]
    bad = await client.put("/api/v1/admin/languages/emk/voice-guides/inconnu", headers=linguist_headers, files=files)
    assert bad.status_code == 422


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
