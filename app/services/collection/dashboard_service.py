"""Ce fichier sert à calculer le tableau de bord de la collecte et à exporter le jeu de données."""

from collections import defaultdict

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.constants import AuditAction, LogLevel, RecordingStatus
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


def _hours(ms: int) -> float:
    return round(ms / 3_600_000, 2)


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
        }

    async def export_manifest(
        self, language_code: str | None, status: RecordingStatus, user: AuthenticatedUser
    ) -> bytes:
        """Manifeste CSV du jeu de données (une ligne par voix ; jamais les voix retirées). Tracé au journal."""
        rows = await self.recordings.export_rows(language_code=language_code, status=status)
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.EXPORT,
            module="Jeu de données",
            resource=f"{language_code or 'toutes langues'} · {status}",
            level=LogLevel.WARNING,
            ip_address=user.ip,
            details={"rows": len(rows)},
        )
        return build_csv(
            EXPORT_HEADERS,
            (
                (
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
                for r in rows
            ),
        )
