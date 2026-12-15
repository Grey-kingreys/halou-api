"""Tests du back-office : consignes, contrôle linguistique, tableau de bord, export, permissions."""

import io
import uuid
from datetime import UTC, datetime

from httpx import AsyncClient

from tests.conftest import make_wav


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def test_mission_is_multilingual_and_needs_voice_and_image(client: AsyncClient, linguist_headers: dict) -> None:
    created = await client.post(
        "/api/v1/admin/prompts",
        headers=linguist_headers,
        json={"kind": "decrire_image", "theme": "marche", "textFr": "Dites ce que vous voyez."},
    )
    assert created.status_code == 201 and created.json()["status"] == "Brouillon" and created.json()["quota"] == 5
    prompt_id = created.json()["id"]
    url = f"/api/v1/admin/prompts/{prompt_id}"
    refused = await client.post(f"{url}/status", headers=linguist_headers, json={"status": "Publié"})
    assert refused.status_code == 422
    assert set(refused.json()["error"]["details"]["missing"]) == {"audios", "imageUrl"}
    files = {"file": ("consigne.wav", make_wav(), "audio/wav")}
    for language in ("sus", "emk"):
        response = await client.put(f"{url}/audios/{language}", headers=linguist_headers, files=files)
        assert response.status_code == 200
    assert (await client.put(f"{url}/audios/xxx", headers=linguist_headers, files=files)).status_code == 404
    image = {"file": ("marche.png", PNG, "image/png")}
    assert (await client.put(f"{url}/image", headers=linguist_headers, files=image)).status_code == 200
    published = await client.post(f"{url}/status", headers=linguist_headers, json={"status": "Publié"})
    body = published.json()
    assert published.status_code == 200 and [a["languageCode"] for a in body["audios"]] == ["emk", "sus"]
    assert body["imageUrl"].startswith("/media/missions/")
    listed = (await client.get("/api/v1/admin/prompts?languageCode=emk", headers=linguist_headers)).json()
    assert [p["id"] for p in listed["items"]] == [prompt_id]
    removed = await client.delete(f"{url}/audios/emk", headers=linguist_headers)
    assert removed.status_code == 200 and [a["languageCode"] for a in removed.json()["audios"]] == ["sus"]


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
        data={"id": str(uuid.uuid4()), "durationMs": "3600", "recordedAt": datetime.now(UTC).isoformat()},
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
