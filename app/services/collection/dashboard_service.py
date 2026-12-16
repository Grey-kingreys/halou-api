"""Ce fichier sert à calculer le tableau de bord de la collecte et à exporter le jeu de données."""

import asyncio
import tempfile
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.config import settings
from app.core.constants import AuditAction, LogLevel, RecordingStatus
from app.core.exceptions import ValidationError
from app.core.storage import recording_file
from app.database.models.collection.recording import Recording
from app.database.repositories.collection.contributor_repository import ContributorRepository
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.database.repositories.collection.recording_repository import RecordingRepository, ValidationRepository
from app.services.common.audit_service import AuditService
from app.services.common.csv_export import build_csv


EXPORT_HEADERS = (
    "id", "id_consigne", "mot_fr", "phrase_fr", "langue", "fichier", "duree_ms", "format", "type_consigne", "theme",
    "texte_langue", "texte_fr", "transcription", "age", "genre", "region", "variante", "votes_oui", "votes_non",
    "enregistre_le", "sha256",
)  # fmt: skip


DAILY_DAYS = 30


@dataclass(frozen=True)
class DatasetFilters:
    """Filtres communs à la liste « Données » et aux exports CSV et ZIP (mêmes lignes dans les trois)."""

    language_code: str | None = None
    status: RecordingStatus = RecordingStatus.VALIDATED
    date_from: date | None = None
    date_to: date | None = None
    search: str | None = None

    def query_args(self) -> dict[str, Any]:
        """Arguments de `RecordingRepository.dataset_query` (jours en heure locale, bornes converties en UTC)."""
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValidationError("La date de début doit précéder la date de fin.", details={"field": "dateFrom"})
        zone = ZoneInfo(settings.TIMEZONE)

        def midnight(day: date) -> datetime:
            return datetime.combine(day, time.min, zone).astimezone(UTC)

        return {
            "language_code": self.language_code,
            "status": self.status,
            "recorded_from": midnight(self.date_from) if self.date_from else None,
            "recorded_until": midnight(self.date_to + timedelta(days=1)) if self.date_to else None,
            "search": self.search,
        }

    def label(self) -> str:
        """Résumé lisible pour le journal des exports."""
        parts = [self.language_code or "toutes langues", str(self.status)]
        if self.date_from or self.date_to:
            parts.append(f"{self.date_from or '…'} au {self.date_to or '…'}")
        if self.search and self.search.strip():
            parts.append(f"« {self.search.strip()} »")
        return " · ".join(parts)


def _hours(ms: int) -> float:
    return round(ms / 3_600_000, 2)


def _manifest_row(r: Recording) -> tuple[Any, ...]:
    """Ligne du manifeste d'une voix, dans l'ordre de EXPORT_HEADERS."""
    return (
        r.id,
        r.prompt_id,
        r.prompt.word_fr if r.prompt else "",
        r.prompt.sentence_fr if r.prompt else "",
        r.language_code,
        r.audio_path,
        r.duration_ms,
        r.mime_type,
        r.prompt.kind if r.prompt else "",
        r.prompt.theme if r.prompt else "",
        r.prompt.text_native if r.prompt else "",
        r.prompt.text_fr if r.prompt else "",
        r.transcription,
        r.speaker_age_range,
        r.speaker_gender,
        r.speaker_region,
        r.speaker_dialect,
        r.votes_yes,
        r.votes_no,
        r.recorded_at,
        r.checksum_sha256,
    )


def dataset_row(r: Recording) -> dict[str, Any]:
    """Ligne « Données » : les colonnes du CSV (EXPORT_HEADERS) en champs, plus l'adresse d'écoute du back-office."""
    row = dict(zip(EXPORT_HEADERS, _manifest_row(r), strict=True))
    row["audio_url"] = f"{settings.API_V1_PREFIX}/admin/recordings/{r.id}/audio" if r.audio_path else None
    return row


def _write_archive(entries: Sequence[tuple[Path | None, str, int, tuple[Any, ...]]], scope: str, status: str) -> Path:
    """Écrit le ZIP de l'export dans un fichier temporaire (audio/, metadata.csv, README.md).

    Args:
        entries: par voix, (fichier sur disque ou None, langue, durée en ms, ligne du manifeste).
        scope: langue demandée, ou « toutes langues ».
        status: statut exporté.

    Returns:
        Le chemin du fichier temporaire, à supprimer par l'appelant.
    """
    handle = tempfile.NamedTemporaryFile(prefix="kumakaan-export-", suffix=".zip", delete=False)  # noqa: SIM115
    handle.close()
    target = Path(handle.name)
    kept: list[tuple[Any, ...]] = []
    languages: set[str] = set()
    total_ms = 0
    missing = 0
    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, language, duration_ms, row in entries:
                if path is None or not path.is_file():
                    missing += 1
                    continue
                name = f"audio/{path.name}"
                archive.write(path, name, compress_type=zipfile.ZIP_STORED)  # audio is already compressed
                kept.append((name, *row))
                languages.add(language)
                total_ms += duration_ms
            archive.writestr(
                "metadata.csv", build_csv(("file_name", *EXPORT_HEADERS), kept, delimiter=",", encoding="utf-8")
            )
            now = datetime.now(ZoneInfo(settings.TIMEZONE)).strftime("%d/%m/%Y %H:%M")
            readme = [
                "# Export Kumakaan",
                "",
                f"- Date : {now}",
                f"- Langue(s) : {', '.join(sorted(languages)) or scope}",
                f"- Statut exporté : {status}",
                f"- Nombre de voix : {len(kept)}",
                f"- Heures : {_hours(total_ms)}",
                f"- Fichiers audio introuvables (ignorés) : {missing}",
                "",
                "Les fichiers audio sont dans `audio/`. `metadata.csv` (UTF-8, séparateur « , ») décrit chaque voix ;",
                "sa colonne `file_name` donne le chemin du fichier dans l'archive (format « audiofolder » de Hugging Face).",
                "",
            ]
            archive.writestr("README.md", "\n".join(readme))
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


class DashboardService:
    """Statistiques et export."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.recordings = RecordingRepository(session)

    async def dashboard(self) -> dict:
        """Volumes par langue et équilibre des voix (genre, âge, région)."""
        per_language: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        totals: dict[str, int] = defaultdict(int)
        for code, status, n, ms in await self.recordings.totals_by(Recording.language_code):
            per_language[code]["recordings"] += n
            per_language[code]["ms"] += ms
            totals[status] += n
            totals["ms"] += ms
            if status == RecordingStatus.VALIDATED:
                per_language[code]["validated"] += n
                per_language[code]["validated_ms"] += ms
                totals["validated_ms"] += ms

        async def breakdown(column) -> dict[str, int]:
            counts: dict[str, int] = defaultdict(int)
            for value, _status, n, _ms in await self.recordings.totals_by(column):
                counts[value or "inconnu"] += n
            return dict(sorted(counts.items()))

        def rows(totals: list[tuple]) -> list[dict]:
            acc: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for value, status, n, ms in totals:
                row = acc[str(value or "inconnu")]
                row["recordings"] += n
                row["ms"] += ms
                if status == RecordingStatus.VALIDATED:
                    row["validated"] += n
                    row["validated_ms"] += ms
            return [
                {
                    "key": key,
                    "recordings": v["recordings"],
                    "recordings_validated": v["validated"],
                    "hours_recorded": _hours(v["ms"]),
                    "hours_validated": _hours(v["validated_ms"]),
                }
                for key, v in sorted(acc.items())
            ]

        breakdowns = {
            "regions": rows(await self.recordings.totals_by(Recording.speaker_region)),
            "genders": rows(await self.recordings.totals_by(Recording.speaker_gender)),
            "age_ranges": rows(await self.recordings.totals_by(Recording.speaker_age_range)),
            "modes": rows(await self.recordings.totals_by_mode()),
        }
        today = datetime.now(UTC).date()
        days = [today - timedelta(days=offset) for offset in range(DAILY_DAYS - 1, -1, -1)]
        # Day in UTC whatever the database session time zone (SQLite stores naive UTC values).
        created_at = (
            func.timezone("UTC", Recording.created_at)
            if self.session.get_bind().dialect.name == "postgresql"
            else Recording.created_at
        )
        per_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for day, status, n, ms in await self.recordings.totals_by(func.date(created_at)):
            row = per_day[str(day)[:10]]  # SQLite returns text, PostgreSQL a date
            row["recordings"] += n
            row["ms"] += ms
            if status == RecordingStatus.VALIDATED:
                row["validated_ms"] += ms
        daily = [
            {
                "date": day,
                "recordings": per_day[day.isoformat()]["recordings"],
                "hours_recorded": _hours(per_day[day.isoformat()]["ms"]),
                "hours_validated": _hours(per_day[day.isoformat()]["validated_ms"]),
            }
            for day in days
        ]
        contributors = await ContributorRepository(self.session).count_by_language()
        published = await PromptRepository(self.session).count_published()
        languages = await LanguageRepository(self.session).list_ordered(active_only=False)
        return {
            "contributors": sum(contributors.values()),
            "recordings": sum(v["recordings"] for v in per_language.values()),
            "recordings_pending": totals[RecordingStatus.PENDING],
            "recordings_validated": totals[RecordingStatus.VALIDATED],
            "recordings_rejected": totals[RecordingStatus.REJECTED],
            "hours_recorded": _hours(totals["ms"]),
            "hours_validated": _hours(totals["validated_ms"]),
            "validations": await ValidationRepository(self.session).count(),
            "languages": [
                {
                    "code": lang.code,
                    "name": lang.name,
                    "contributors": contributors.get(lang.code, 0),
                    "recordings": per_language[lang.code]["recordings"],
                    "recordings_validated": per_language[lang.code]["validated"],
                    "hours_recorded": _hours(per_language[lang.code]["ms"]),
                    "hours_validated": _hours(per_language[lang.code]["validated_ms"]),
                    "prompts_published": published.get(lang.code, 0),
                }
                for lang in languages
            ],
            "by_gender": await breakdown(Recording.speaker_gender),
            "by_age_range": await breakdown(Recording.speaker_age_range),
            "by_region": await breakdown(Recording.speaker_region),
            "breakdowns": breakdowns,
            "daily": daily,
        }

    async def list_dataset(self, filters: DatasetFilters, *, offset: int, limit: int) -> dict:
        """Une page des voix du jeu de données (mêmes lignes que les exports), les plus récentes d'abord."""
        stmt = self.recordings.dataset_query(**filters.query_args())
        rows, total = await self.recordings.paginate(stmt, offset=offset, limit=limit)
        return {"items": [dataset_row(r) for r in rows], "total": total, "offset": offset, "limit": limit}

    async def export_manifest(self, filters: DatasetFilters, user: AuthenticatedUser) -> bytes:
        """Manifeste CSV du jeu de données (une ligne par voix ; jamais les voix retirées). Tracé au journal."""
        rows = await self._export_rows(filters, user, archive=False)
        return build_csv(EXPORT_HEADERS, (_manifest_row(r) for r in rows))

    async def export_archive(self, filters: DatasetFilters, user: AuthenticatedUser) -> Path:
        """ZIP du jeu de données avec les fichiers audio (jamais les voix retirées). Tracé au journal.

        Un fichier audio absent du disque est ignoré et compté dans README.md, sans faire échouer l'export.

        Returns:
            Le chemin d'un fichier temporaire, à supprimer une fois envoyé.
        """
        rows = await self._export_rows(filters, user, archive=True)
        entries = []
        for r in rows:
            try:
                path = recording_file(r.audio_path) if r.audio_path else None
            except ValidationError:
                path = None
            entries.append((path, r.language_code, r.duration_ms, _manifest_row(r)))
        return await asyncio.to_thread(
            _write_archive, entries, filters.language_code or "toutes langues", filters.status
        )

    async def _export_rows(
        self, filters: DatasetFilters, user: AuthenticatedUser, *, archive: bool
    ) -> Sequence[Recording]:
        """Voix à exporter, et trace de l'export au journal."""
        rows = await self.recordings.export_rows(**filters.query_args())
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.EXPORT,
            module="Jeu de données",
            resource=f"{filters.label()}{' · avec audios' if archive else ''}",
            level=LogLevel.WARNING,
            ip_address=user.ip,
            details={"rows": len(rows)},
        )
        return rows
