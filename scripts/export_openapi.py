"""Ce fichier sert à exporter le contrat d'API (openapi.json), source des types du web et de la PWA.

Usage : `uv run python scripts/export_openapi.py`
Aucune base ni Redis requis : l'application est importée et son schéma OpenAPI est écrit à la racine du dépôt.
"""

import json
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app


def main() -> None:
    """Écrit openapi.json de façon déterministe (clés dans l'ordre du schéma, fin de ligne unique)."""
    target = Path(__file__).resolve().parents[1] / "openapi.json"
    target.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Contrat écrit : {target.name}")


if __name__ == "__main__":
    main()
