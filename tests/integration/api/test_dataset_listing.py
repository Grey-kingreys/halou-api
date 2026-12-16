"""Tests de la liste « Données » du back-office et de ses exports CSV et ZIP (mêmes filtres, mêmes lignes)."""

import csv
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import update

from app.database.models.collection.recording import Recording
from app.database.session import session_scope
from app.services.collection.dashboard_service import EXPORT_HEADERS
from tests.conftest import SOUSSOU_PROMPT, make_wav, register_device
from tests.integration.api.test_dashboard_breakdowns import PROMPT, UNIT_MS, next_prompt


async def send(client: AsyncClient, headers: dict, *, prompt: str | None = None) -> str:
    prompt = prompt or await next_prompt(client, headers)
    response = await client.post(
        "/api/v1/recordings",
        headers=headers,
        data={
            "id": str(uuid.uuid4()),
            "durationMs": str(UNIT_MS),
            "recordedAt": datetime.now(UTC).isoformat(),
            "promptId": prompt,
        },
        files={"file": ("voix.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def validate(client: AsyncClient, headers: dict, recording_id: str) -> None:
    reviewed = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}", headers=headers, json={"status": "valide"}
    )
    assert reviewed.status_code == 200, reviewed.text


async def build(client: AsyncClient, linguist_headers: dict) -> dict[str, str]:
    """Three validated voices (two fuf on different days, one sus) and one pending fuf voice."""
    pular = await register_device(client, "fuf")
    soussou = await register_device(client, "sus")
    ids = {
        "old": await send(client, pular, prompt=f"{PROMPT[:-1]}0"),
        "recent": await send(client, pular, prompt=f"{PROMPT[:-1]}1"),
        "sus": await send(client, soussou, prompt=SOUSSOU_PROMPT),
        "pending": await send(client, pular, prompt=f"{PROMPT[:-1]}2"),
    }
    for key in ("old", "recent", "sus"):
        await validate(client, linguist_headers, ids[key])
    async with session_scope() as session:
        await session.execute(
            update(Recording)
            .where(Recording.id == ids["old"])
            .values(
                recorded_at=datetime(2026, 1, 10, 12, tzinfo=UTC), received_at=datetime.now(UTC) - timedelta(days=1)
            )
        )
    return ids


def csv_ids(content: bytes) -> list[str]:
    return [row["id"] for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig")), delimiter=";")]


async def test_dataset_page_shape_order_and_pagination(
    client: AsyncClient, seeded: None, linguist_headers: dict, analyst_headers: dict
) -> None:
    ids = await build(client, linguist_headers)
    response = await client.get("/api/v1/admin/dataset", headers=analyst_headers)
    assert response.status_code == 200, response.text
    page = response.json()
    assert (page["total"], page["offset"], page["limit"]) == (3, 0, 12)
    assert [row["id"] for row in page["items"]][-1] == ids["old"]  # newest received first, "old" was received a day ago
    row = page["items"][0]
    expected = {
        "id", "idConsigne", "motFr", "phraseFr", "langue", "fichier", "dureeMs", "format", "typeConsigne", "theme",
        "texteLangue", "texteFr", "transcription", "age", "genre", "region", "variante", "votesOui", "votesNon",
        "enregistreLe", "sha256", "audioUrl",
    }  # fmt: skip
    assert set(row) == expected
    assert len(EXPORT_HEADERS) + 1 == len(expected)
    assert row["audioUrl"] == f"/api/v1/admin/recordings/{row['id']}/audio"
    assert (await client.get(row["audioUrl"], headers=analyst_headers)).status_code == 200

    second = (await client.get("/api/v1/admin/dataset?limit=2&offset=2", headers=analyst_headers)).json()
    assert second["total"] == 3 and len(second["items"]) == 1


async def test_filters_apply_and_exports_match_the_table(
    client: AsyncClient, seeded: None, linguist_headers: dict, analyst_headers: dict
) -> None:
    ids = await build(client, linguist_headers)
    cases = {
        "languageCode=sus": {ids["sus"]},
        "languageCode=fuf": {ids["old"], ids["recent"]},
        "dateFrom=2026-01-10&dateTo=2026-01-10": {ids["old"]},
        "dateTo=2026-01-09": set(),
        "dateFrom=2026-01-11": {ids["recent"], ids["sus"]},
        "q=Phrase de l'image": {ids["old"], ids["recent"]},
        "q=Bonjour": {ids["sus"]},
        "q=introuvable": set(),
        "status=en_attente": {ids["pending"]},
    }
    for query, wanted in cases.items():
        table = (await client.get(f"/api/v1/admin/dataset?{query}", headers=analyst_headers)).json()
        assert {row["id"] for row in table["items"]} == wanted, query
        exported = await client.get(f"/api/v1/admin/exports/dataset.csv?{query}", headers=analyst_headers)
        assert exported.status_code == 200, query
        assert sorted(csv_ids(exported.content)) == sorted(row["id"] for row in table["items"]), query
        archive = await client.get(f"/api/v1/admin/exports/dataset.zip?{query}", headers=analyst_headers)
        assert archive.status_code == 200, query
        metadata = zipfile.ZipFile(io.BytesIO(archive.content)).read("metadata.csv").decode("utf-8")
        assert sorted(row["id"] for row in csv.DictReader(io.StringIO(metadata))) == sorted(wanted), query


async def test_reversed_dates_are_refused_in_french(client: AsyncClient, seeded: None, analyst_headers: dict) -> None:
    response = await client.get("/api/v1/admin/dataset?dateFrom=2026-02-01&dateTo=2026-01-01", headers=analyst_headers)
    assert response.status_code == 422
    assert "date de début" in response.text


async def test_dataset_needs_the_export_permission(
    client: AsyncClient, seeded: None, linguist_headers: dict, admin_headers: dict
) -> None:
    assert (await client.get("/api/v1/admin/dataset", headers=linguist_headers)).status_code == 403
    assert (await client.get("/api/v1/admin/dataset")).status_code == 401
    assert (await client.get("/api/v1/admin/dataset", headers=admin_headers)).status_code == 200
