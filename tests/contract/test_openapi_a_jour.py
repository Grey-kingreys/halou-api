"""Le contrat versionné (openapi.json) doit correspondre à l'API : le web et la PWA en tirent leurs types."""

import json
from pathlib import Path

from app.main import app


def test_openapi_json_is_up_to_date() -> None:
    committed = json.loads((Path(__file__).resolve().parents[2] / "openapi.json").read_text(encoding="utf-8"))
    assert committed == app.openapi(), "Contrat périmé : lancer `uv run python scripts/export_openapi.py`."
