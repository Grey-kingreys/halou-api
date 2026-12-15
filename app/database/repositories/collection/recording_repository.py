"""Ce fichier sert à lire et écrire les enregistrements et les écoutes de validation."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, select, update

from app.core.constants import RecordingStatus
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.base import BaseRepository


class RecordingRepository(BaseRepository[Recording]):
    """Accès aux enregistrements."""

    model = Recording
    label = "Enregistrement"

    def admin_query(self, **filters: Any) -> Select:
        """Requête filtrée du back-office (les plus récents d'abord)."""
        return self._apply_filters(select(Recording), filters).order_by(Recording.received_at.desc())

    async def existing_ids(self, ids: list[str], contributor_id: str) -> list[str]:
        """Parmi ces identifiants, ceux que ce contributeur a déjà envoyés."""
        if not ids:
            return []
        stmt = select(Recording.id).where(Recording.id.in_(ids), Recording.contributor_id == contributor_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def validation_tasks(self, *, language_code: str, contributor_id: str, limit: int) -> Sequence[Recording]:
        """Enregistrements d'autres personnes à écouter, les moins écoutés d'abord."""
        voted = select(Validation.recording_id).where(Validation.contributor_id == contributor_id)
        stmt = (
            select(Recording)
            .where(
                Recording.language_code == language_code,
                Recording.status == RecordingStatus.PENDING,
                Recording.contributor_id != contributor_id,
                Recording.id.not_in(voted),
            )
            .order_by(Recording.votes_yes + Recording.votes_no, Recording.received_at)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def ids_of(self, contributor_id: str) -> list[str]:
        """Identifiants des voix d'un contributeur."""
        stmt = select(Recording.id).where(Recording.contributor_id == contributor_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def withdraw_all(self, contributor_id: str) -> list[str | None]:
        """Marque « retiré » tous les enregistrements d'un contributeur et renvoie les fichiers à supprimer."""
        paths = (
            (await self.session.execute(select(Recording.audio_path).where(Recording.contributor_id == contributor_id)))
            .scalars()
            .all()
        )
        await self.session.execute(
            update(Recording)
            .where(Recording.contributor_id == contributor_id)
            .values(status=RecordingStatus.WITHDRAWN, audio_path=None, transcription=None)
        )
        return list(paths)

    async def stats_for_contributor(self, contributor_id: str) -> dict[str, Any]:
        """Compteurs d'un contributeur (nombre par statut, durée totale)."""
        stmt = (
            select(Recording.status, func.count(), func.coalesce(func.sum(Recording.duration_ms), 0))
            .where(Recording.contributor_id == contributor_id)
            .group_by(Recording.status)
        )
        by_status = {status: (int(n), int(ms)) for status, n, ms in (await self.session.execute(stmt)).all()}
        return by_status

    async def totals_by(self, column: Any, *, exclude_withdrawn: bool = True) -> list[tuple[Any, str, int, int]]:
        """Agrégats (valeur de colonne, statut, nombre, durée en ms) pour le tableau de bord."""
        stmt = select(column, Recording.status, func.count(), func.coalesce(func.sum(Recording.duration_ms), 0))
        if exclude_withdrawn:
            stmt = stmt.where(Recording.status != RecordingStatus.WITHDRAWN)
        stmt = stmt.group_by(column, Recording.status)
        return [(value, status, int(n), int(ms)) for value, status, n, ms in (await self.session.execute(stmt)).all()]

    async def totals_by_mode(self) -> list[tuple[str, str, int, int]]:
        """Agrégats par parcours (simple ou Challenger) de l'auteur, pour le tableau de bord (WEB-02)."""
        stmt = (
            select(Contributor.mode, Recording.status, func.count(), func.coalesce(func.sum(Recording.duration_ms), 0))
            .join(Contributor, Contributor.id == Recording.contributor_id)
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(Contributor.mode, Recording.status)
        )
        return [(mode, status, int(n), int(ms)) for mode, status, n, ms in (await self.session.execute(stmt)).all()]

    async def export_rows(self, *, language_code: str | None, status: str) -> Sequence[Recording]:
        """Enregistrements à exporter (jamais les retirés)."""
        stmt = select(Recording).where(Recording.status == status, Recording.audio_path.is_not(None))
        if language_code:
            stmt = stmt.where(Recording.language_code == language_code)
        return (await self.session.execute(stmt.order_by(Recording.received_at))).unique().scalars().all()


class ValidationRepository(BaseRepository[Validation]):
    """Accès aux écoutes de validation."""

    model = Validation
    label = "Écoute"

    async def get_by_listener(self, recording_id: str, contributor_id: str) -> Validation | None:
        """Avis déjà donné par cet auditeur sur cet enregistrement."""
        stmt = select(Validation).where(
            Validation.recording_id == recording_id, Validation.contributor_id == contributor_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def existing_ids(self, ids: list[str], contributor_id: str) -> list[str]:
        """Parmi ces identifiants, ceux que ce contributeur a déjà envoyés."""
        if not ids:
            return []
        stmt = select(Validation.id).where(Validation.id.in_(ids), Validation.contributor_id == contributor_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def for_recording(self, recording_id: str) -> Sequence[Validation]:
        """Avis donnés sur une voix."""
        stmt = select(Validation).where(Validation.recording_id == recording_id)
        return (await self.session.execute(stmt)).scalars().all()

    async def count_by_contributor(self, contributor_id: str) -> int:
        """Nombre d'avis donnés par un contributeur."""
        return await self.count(contributor_id=contributor_id)
