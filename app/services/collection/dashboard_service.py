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
    "id", "fichier", "langue", "duree_ms", "format", "type_consigne", "theme", "texte_langue", "texte_fr",
    "transcription", "age", "genre", "region", "variante", "votes_oui", "votes_non", "enregistre_le", "sha256",
)  # fmt: skip


def _hours(ms: int) -> float:
    return round(ms / 3_600_000, 4)


def _group(rows: list[tuple]) -> dict[str, dict]:
    """Regroupe des agrégats (valeur, statut, nombre, durée) en volumes collectés et validés par valeur."""
    groups: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for value, status, count, ms in rows:
        group = groups[value or "inconnu"]
        group["recordings"] += count
        group["ms"] += ms
        if status == RecordingStatus.VALIDATED:
            group["validated_ms"] += ms
    return {
        key: {
            "recordings": group["recordings"],
            "hours_recorded": _hours(group["ms"]),
            "hours_validated": _hours(group["validated_ms"]),
        }
        for key, group in sorted(groups.items())
    }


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

        async def breakdown(column) -> dict[str, dict]:
            rows = await self.recordings.totals_by_mode() if column is None else await self.recordings.totals_by(column)
            return _group(rows)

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
            "by_mode": await breakdown(None),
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
                    r.audio_path,
                    r.language_code,
                    r.duration_ms,
                    r.mime_type,
                    r.prompt.kind if r.prompt else "",
                    r.prompt.theme if r.prompt else "",
                    _native_text(r),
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


def _native_text(recording: Recording) -> str:
    audio = recording.prompt.audio_for(recording.language_code) if recording.prompt else None
    return (audio.text_native or "") if audio else ""


async def export_huggingface(
    session: AsyncSession, language_code: str | None, status: RecordingStatus, user: AuthenticatedUser
):
    """Archive Hugging Face (WEB-04) des voix au statut demandé, tracée au journal en Avertissement.

    Returns:
        (chemin du zip temporaire, nombre de voix).
    """
    from app.services.collection.huggingface_export import build_archive

    rows = list(await RecordingRepository(session).export_rows(language_code=language_code, status=status))
    path, written = build_archive(rows, language_code, status)
    await AuditService(session).log(
        actor=user.full_name,
        actor_id=user.id,
        action=AuditAction.EXPORT,
        module="Jeu de données",
        resource=f"Hugging Face · {language_code or 'toutes langues'} · {status}",
        level=LogLevel.WARNING,
        ip_address=user.ip,
        details={"rows": written},
    )
    return path, written
