"""Ce fichier sert à produire les exports CSV du back-office (manifeste du jeu de données).

Format choisi pour Excel en français : UTF-8 avec BOM (accents lisibles), séparateur « ; ».
Les cellules qui commencent par = + - @ (ou une tabulation) sont préfixées d'une apostrophe, sauf un simple nombre
(« +224 620 12 34 56 ») : sans cela, un visiteur malveillant pourrait glisser une formule dans un formulaire
public, exécutée à l'ouverture du fichier.
"""

import csv
import io
import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.database.base import as_utc


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"[+-][\d .]*")  # « +224 620 12 34 56 », « -5 » : rien à exécuter


def _cell(value: Any) -> str:
    """Convertit une valeur en texte de cellule sûr."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return as_utc(value).astimezone(ZoneInfo(settings.TIMEZONE)).strftime("%d/%m/%Y %H:%M")  # type: ignore[union-attr]
    text = str(value)
    if text.startswith(_FORMULA_START) and not _PLAIN_NUMBER.fullmatch(text):
        return "'" + text
    return text


def build_csv(
    headers: Sequence[str], rows: Iterable[Sequence[Any]], *, delimiter: str = ";", encoding: str = "utf-8-sig"
) -> bytes:
    """Construit un fichier CSV prêt à télécharger.

    Args:
        headers: titres des colonnes.
        rows: lignes, dans l'ordre des colonnes.
        delimiter: séparateur (« ; » pour Excel ; « , » pour un CSV standard, comme metadata.csv).
        encoding: « utf-8-sig » (avec BOM, pour Excel) ou « utf-8 ».

    Returns:
        Le contenu du fichier (par défaut UTF-8 avec BOM, « ; »).
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    return buffer.getvalue().encode(encoding)
