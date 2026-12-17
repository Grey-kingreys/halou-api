"""Ce fichier sert à lire et écrire les enregistrements et les écoutes de validation."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Select, case, func, or_, select, update

from app.core.constants import MISSION_FREED_BY, ContributorMode, RecordingStatus, Vote
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.base import BaseRepository
from app.database.repositories.collection.person import same_person


class RecordingRepository(BaseRepository[Recording]):
    """Accès aux enregistrements."""

    model = Recording
    label = "Enregistrement"

    def admin_query(self, **filters: Any) -> Select:
        """Requête filtrée du back-office (les plus récents d'abord)."""
        return self._apply_filters(select(Recording), filters).order_by(Recording.received_at.desc())

    async def get_for_update(self, recording_id: str) -> Recording | None:
        """Lock the voice row until the end of the transaction and re-read it (counters and status are fresh).

        `of=Recording` because the prompt is an outer join, which PostgreSQL cannot lock.
        """
        stmt = (
            select(Recording)
            .where(Recording.id == recording_id)
            .with_for_update(of=Recording)
            .execution_options(populate_existing=True)
        )
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()

    async def existing_ids(self, ids: list[str], contributor_id: str) -> list[str]:
        """Parmi ces identifiants, ceux que ce contributeur a déjà envoyés."""
        if not ids:
            return []
        stmt = select(Recording.id).where(Recording.id.in_(ids), Recording.contributor_id == contributor_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def prompt_done_by_person(self, contributor: Contributor, prompt_id: str) -> bool:
        """Vrai si cette personne (son compte et tous ses téléphones, ou son téléphone) a déjà enregistré cette consigne.

        Une voix rejetée par les votes ou retirée par un modérateur ne compte pas : la personne peut refaire la mission.
        """
        stmt = (
            select(Recording.id)
            .where(
                Recording.prompt_id == prompt_id,
                same_person(Recording.contributor_id, contributor),
                Recording.status.not_in(MISSION_FREED_BY),
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).first() is not None

    async def validation_tasks(
        self, *, language_code: str, contributor: Contributor, limit: int
    ) -> Sequence[Recording]:
        """Voix d'autres personnes à écouter, les moins écoutées d'abord.

        Jamais une voix déjà jugée par cette personne ni une voix qu'elle a enregistrée, quel que soit son téléphone.
        """
        voted = select(Validation.recording_id).where(same_person(Validation.contributor_id, contributor))
        stmt = (
            select(Recording)
            .where(
                Recording.language_code == language_code,
                Recording.status == RecordingStatus.PENDING,
                ~same_person(Recording.contributor_id, contributor),
                Recording.id.not_in(voted),
            )
            .order_by(Recording.votes_yes + Recording.votes_no, Recording.received_at)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def withdraw_all(self, contributor_id: str) -> list[str | None]:
        """Marque « retiré » tous les enregistrements d'un contributeur et renvoie les fichiers à supprimer."""
        return await self._withdraw(Recording.contributor_id == contributor_id)

    async def withdraw_one(self, recording_id: str) -> list[str | None]:
        """Mark one recording as withdrawn (moderation decision) and return the file to delete."""
        return await self._withdraw(Recording.id == recording_id)

    async def _withdraw(self, condition: Any) -> list[str | None]:
        paths = (await self.session.execute(select(Recording.audio_path).where(condition))).scalars().all()
        await self.session.execute(
            update(Recording)
            .where(condition)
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

    async def totals_by_mode(self) -> list[tuple[Any, str, int, int]]:
        """Comme `totals_by`, groupé par parcours du contributeur (challenger si son téléphone a un compte, sinon simple)."""
        mode = case((Contributor.account_id.is_not(None), ContributorMode.CHALLENGER), else_=ContributorMode.SIMPLE)
        stmt = (
            select(mode, Recording.status, func.count(), func.coalesce(func.sum(Recording.duration_ms), 0))
            .join(Contributor, Contributor.id == Recording.contributor_id)
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(mode, Recording.status)
        )
        return [(value, status, int(n), int(ms)) for value, status, n, ms in (await self.session.execute(stmt)).all()]

    def dataset_query(
        self,
        *,
        language_code: str | None,
        status: str,
        recorded_from: datetime | None = None,
        recorded_until: datetime | None = None,
        search: str | None = None,
    ) -> Select:
        """Voix du jeu de données (jamais les retirées), les plus récentes d'abord.

        Args:
            language_code: langue, ou None pour toutes.
            status: statut des voix.
            recorded_from: début inclus de la date d'enregistrement.
            recorded_until: fin exclue de la date d'enregistrement.
            search: texte cherché dans l'identifiant, la transcription et les textes de la consigne.
        """
        stmt = select(Recording).where(Recording.status == status, Recording.audio_path.is_not(None))
        if language_code:
            stmt = stmt.where(Recording.language_code == language_code)
        if recorded_from is not None:
            stmt = stmt.where(Recording.recorded_at >= recorded_from)
        if recorded_until is not None:
            stmt = stmt.where(Recording.recorded_at < recorded_until)
        if search and search.strip():
            pattern = self.like_pattern(search)
            matching_prompts = select(Prompt.id).where(
                or_(
                    *(
                        column.ilike(pattern, escape="\\")
                        for column in (
                            Prompt.word_fr,
                            Prompt.sentence_fr,
                            Prompt.text_fr,
                            Prompt.text_native,
                            Prompt.theme,
                        )
                    )
                )
            )
            stmt = stmt.where(
                or_(
                    Recording.id.ilike(pattern, escape="\\"),
                    Recording.transcription.ilike(pattern, escape="\\"),
                    Recording.prompt_id.in_(matching_prompts),
                )
            )
        return stmt.order_by(Recording.received_at.desc(), Recording.id)

    async def export_rows(self, **filters: Any) -> Sequence[Recording]:
        """Enregistrements à exporter (mêmes filtres que `dataset_query`), les plus anciens d'abord."""
        stmt = self.dataset_query(**filters).order_by(None).order_by(Recording.received_at, Recording.id)
        return (await self.session.execute(stmt)).unique().scalars().all()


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

    async def judged_by_person(self, contributor: Contributor, recording_id: str) -> bool:
        """Vrai si cette personne (compte ou téléphone) a déjà jugé cette voix, sur n'importe quel téléphone."""
        stmt = (
            select(Validation.id)
            .where(Validation.recording_id == recording_id, same_person(Validation.contributor_id, contributor))
            .limit(1)
        )
        return (await self.session.execute(stmt)).first() is not None

    async def existing_ids(self, ids: list[str], contributor_id: str) -> list[str]:
        """Parmi ces identifiants, ceux que ce contributeur a déjà envoyés."""
        if not ids:
            return []
        stmt = select(Validation.id).where(Validation.id.in_(ids), Validation.contributor_id == contributor_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def yes_listener_ids(self, recording_id: str) -> list[str]:
        """Auditeurs qui ont jugé cet enregistrement correct (vote « oui »)."""
        stmt = select(Validation.contributor_id).where(
            Validation.recording_id == recording_id, Validation.vote == Vote.YES
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def count_by_contributor(self, contributor_id: str) -> int:
        """Nombre d'avis donnés par un contributeur."""
        return await self.count(contributor_id=contributor_id)
