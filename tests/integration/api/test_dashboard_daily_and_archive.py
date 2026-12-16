"""Tests du tableau de bord (heures par jour) et de l'export ZIP avec les audios."""

import csv
import io
import zipfile
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient

from app.core.config import settings
from tests.conftest import register_device
from tests.integration.api.test_dashboard_breakdowns import UNIT_MS, send_voice


async def validate(client: AsyncClient, headers: dict, recording_id: str) -> None:
    reviewed = await client.patch(
        f"/api/v1/admin/recordings/{recording_id}", headers=headers, json={"status": "valide"}
    )
    assert reviewed.status_code == 200, reviewed.text


async def test_daily_hours_cover_30_days(
    client: AsyncClient, seeded: None, linguist_headers: dict, analyst_headers: dict
) -> None:
    speaker = await register_device(client)
    leaving = await register_device(client)
    validated = await send_voice(client, speaker, UNIT_MS)
    await send_voice(client, speaker, 2 * UNIT_MS)  # pending
    await send_voice(client, leaving, 100_000)  # withdrawn below, must not count
    assert (await client.delete("/api/v1/me", headers=leaving)).status_code == 204
    await validate(client, linguist_headers, validated)

    response = await client.get("/api/v1/admin/dashboard", headers=analyst_headers)
    assert response.status_code == 200, response.text
    daily = response.json()["daily"]
    today = datetime.now(UTC).date()
    assert len(daily) == 30
    assert [row["date"] for row in daily] == [(today - timedelta(days=29 - i)).isoformat() for i in range(30)]
    assert daily[-1] == {"date": today.isoformat(), "recordings": 2, "hoursRecorded": 0.03, "hoursValidated": 0.01}
    assert all(row["recordings"] == 0 and row["hoursRecorded"] == 0 for row in daily[:-1])


async def test_archive_holds_audio_metadata_and_readme(
    client: AsyncClient, seeded: None, linguist_headers: dict, analyst_headers: dict, admin_headers: dict
) -> None:
    speaker = await register_device(client)
    leaving = await register_device(client)
    kept = await send_voice(client, speaker, UNIT_MS)
    lost = await send_voice(client, speaker, UNIT_MS)
    withdrawn = await send_voice(client, leaving, UNIT_MS)
    await send_voice(client, speaker, UNIT_MS)  # pending: not exported
    for recording_id in (kept, lost, withdrawn):
        await validate(client, linguist_headers, recording_id)
    assert (await client.delete("/api/v1/me", headers=leaving)).status_code == 204
    for path in settings.RECORDINGS_ROOT.rglob(f"{lost}.*"):
        path.unlink()  # file gone from disk: skipped, the export still succeeds

    # Same permission as the CSV: the linguist cannot export
    assert (await client.get("/api/v1/admin/exports/dataset.zip", headers=linguist_headers)).status_code == 403
    response = await client.get("/api/v1/admin/exports/dataset.zip?languageCode=fuf", headers=analyst_headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="kumakaan-fuf-valide.zip"' in response.headers["content-disposition"]

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    assert names == {f"audio/{kept}.wav", "metadata.csv", "README.md"}

    rows = list(csv.DictReader(io.StringIO(archive.read("metadata.csv").decode("utf-8"))))
    assert [row["file_name"] for row in rows] == [f"audio/{kept}.wav"]
    assert rows[0]["id"] == kept and rows[0]["langue"] == "fuf"

    readme = archive.read("README.md").decode("utf-8")
    assert (
        "Nombre de voix : 1" in readme
        and "introuvables (ignorés) : 1" in readme
        and "Statut exporté : valide" in readme
    )
    assert withdrawn not in archive.read("metadata.csv").decode("utf-8")

    # Traced in the audit log, like the CSV
    logs = await client.get("/api/v1/admin/audit-logs", params={"module": "Jeu de données"}, headers=admin_headers)
    assert logs.status_code == 200, logs.text
    assert any(
        entry["action"] == "Export"
        and entry["resource"] == "fuf · valide · avec audios"
        and entry["details"]["rows"] == 2  # kept and lost (missing file); the withdrawn voice is not exported
        for entry in logs.json()["items"]
    )
