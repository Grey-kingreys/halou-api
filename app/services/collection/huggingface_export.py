"""Ce fichier sert à produire l'export Hugging Face du jeu de données (WEB-04, API-14).

Format « audiofolder » de la bibliothèque `datasets` :

    kumakaan-<langue>-<statut>.zip
    ├── README.md                     fiche du jeu de données (langues, volumes, colonnes, consentement)
    └── data/
        ├── train/metadata.csv        file_name, langue, texte, locuteur, durée…
        ├── train/fuf/<id>.webm
        ├── validation/…
        └── test/…

`load_dataset("audiofolder", data_dir="data")` le charge tel quel. Le découpage train / validation / test
(80 / 10 / 10) se fait **par locuteur** et de façon stable : une même personne n'est jamais dans deux parties
(sinon le modèle est évalué sur des voix qu'il a déjà entendues), et un nouvel export garde les mêmes parties.
"""

import csv
import hashlib
import io
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

from app.core.storage import recording_file
from app.database.base import utcnow
from app.database.models.collection.recording import Recording


COLUMNS = (
    "file_name", "id", "language", "sentence", "text_fr", "task", "theme", "duration_s", "speaker_id",
    "gender", "age", "region", "dialect", "up_votes", "down_votes", "sha256",
)  # fmt: skip


def speaker_id(contributor_id: str) -> str:
    """Identifiant pseudonyme et stable d'un locuteur dans l'export (aucun lien direct avec la base).

    Args:
        contributor_id: identifiant interne.

    Returns:
        12 caractères hexadécimaux.
    """
    return hashlib.sha256(f"kumakaan-speaker:{contributor_id}".encode()).hexdigest()[:12]


def split_of(speaker: str) -> str:
    """Partie du locuteur : 80 % train, 10 % validation, 10 % test, toujours la même pour une personne.

    Args:
        speaker: identifiant pseudonyme du locuteur.

    Returns:
        « train », « validation » ou « test ».
    """
    bucket = int(speaker, 16) % 10
    return "train" if bucket < 8 else ("validation" if bucket == 8 else "test")


def _row(recording: Recording, file_name: str, speaker: str) -> list:
    prompt = recording.prompt
    audio = prompt.audio_for(recording.language_code) if prompt else None
    sentence = recording.transcription or (audio.text_native if audio else None) or ""
    return [
        file_name,
        recording.id,
        recording.language_code,
        sentence,
        (prompt.text_fr or "") if prompt else "",
        prompt.kind if prompt else "",
        prompt.theme if prompt else "",
        round(recording.duration_ms / 1000, 3),
        speaker,
        recording.speaker_gender or "",
        recording.speaker_age_range or "",
        recording.speaker_region or "",
        recording.speaker_dialect or "",
        recording.votes_yes,
        recording.votes_no,
        recording.checksum_sha256,
    ]


def _card(language: str | None, status: str, counts: Counter, seconds: Counter, speakers: dict[str, set]) -> str:
    languages = sorted({lang for _split, lang in counts}) or ([language] if language else [])
    lines = [
        "---",
        "language:",
        *[f"- {code}" for code in languages],
        "license: other  # à fixer : la licence annoncée dans l'explication vocale du consentement",
        "task_categories:",
        "- automatic-speech-recognition",
        "pretty_name: KUMAKAAN, la voix de nos langues",
        "---",
        "",
        "# KUMAKAAN : voix en pular, soussou et malinké",
        "",
        f"Export du {utcnow():%d/%m/%Y}, voix au statut « {status} ». Chaque voix a été donnée avec un consentement",
        "explicite (bouton vert ou « oui » dit à voix haute), après une explication dans la langue de la personne.",
        "Les personnes qui ont retiré leur consentement n'y figurent pas.",
        "",
        "| Partie | Langue | Voix | Heures | Locuteurs |",
        "| --- | --- | --- | --- | --- |",
    ]
    for split, lang in sorted(counts):
        hours = seconds[(split, lang)] / 3600
        lines.append(f"| {split} | {lang} | {counts[(split, lang)]} | {hours:.2f} | {len(speakers[(split, lang)])} |")
    lines += [
        "",
        "Découpage par locuteur : une même personne n'apparaît que dans une partie.",
        "",
        "Colonnes : `sentence` est la transcription du linguiste, sinon le texte de la consigne dans la langue ;",
        "`task` vaut `ecouter_repeter`, `decrire_image`, `repondre_question` ou `parole_libre` ; `speaker_id` est",
        "pseudonyme ; `gender`, `age`, `region` sont déclarés par la personne (facultatifs).",
        "",
        "```python",
        "from datasets import load_dataset",
        'dataset = load_dataset("audiofolder", data_dir="data")',
        "```",
        "",
    ]
    return "\n".join(lines)


def build_archive(recordings: list[Recording], language: str | None, status: str) -> tuple[Path, int]:
    """Écrit l'archive dans un fichier temporaire (les audios ne passent jamais tous en mémoire).

    Args:
        recordings: voix à exporter (fichiers présents).
        language: langue filtrée, le cas échéant.
        status: statut exporté.

    Returns:
        (chemin du zip, nombre de voix écrites). Le fichier est à supprimer après envoi.
    """
    tmp = tempfile.NamedTemporaryFile(prefix="kumakaan-hf-", suffix=".zip", delete=False)  # noqa: SIM115
    tmp.close()
    rows: dict[str, list[list]] = {"train": [], "validation": [], "test": []}
    counts: Counter = Counter()
    seconds: Counter = Counter()
    speakers: dict[tuple, set] = {}
    written = 0
    with zipfile.ZipFile(tmp.name, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for recording in recordings:
            path = recording_file(recording.audio_path or "")
            if not recording.audio_path or not path.exists():
                continue
            speaker = speaker_id(recording.contributor_id)
            split = split_of(speaker)
            file_name = f"{recording.language_code}/{recording.id}{path.suffix}"
            archive.write(path, f"data/{split}/{file_name}")  # audio déjà compressé : stocké tel quel
            rows[split].append(_row(recording, file_name, speaker))
            key = (split, recording.language_code)
            counts[key] += 1
            seconds[key] += recording.duration_ms / 1000
            speakers.setdefault(key, set()).add(speaker)
            written += 1
        for split, split_rows in rows.items():
            if not split_rows:
                continue
            buffer = io.StringIO()
            writer = csv.writer(buffer, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows(split_rows)
            archive.writestr(f"data/{split}/metadata.csv", buffer.getvalue(), compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(
            "README.md", _card(language, status, counts, seconds, speakers), compress_type=zipfile.ZIP_DEFLATED
        )
    return Path(tmp.name), written
