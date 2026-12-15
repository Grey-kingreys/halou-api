"""Ce fichier sert à lire et écrire les réservations de missions."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select, update

from app.database.models.collection.assignment import Assignment
from app.database.repositories.base import BaseRepository


class AssignmentRepository(BaseRepository[Assignment]):
    """Accès aux réservations."""

    model = Assignment
    label = "Réservation"

    async def active_for(self, contributor_id: str, language_code: str, now: datetime) -> Sequence[Assignment]:
        """Réservations en cours (ni rendues ni expirées) d'un contributeur dans une langue."""
        stmt = (
            select(Assignment)
            .where(
                Assignment.contributor_id == contributor_id,
                Assignment.language_code == language_code,
                Assignment.completed_at.is_(None),
                Assignment.expires_at > now,
            )
            .order_by(Assignment.expires_at)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def complete(
        self, *, prompt_id: str, language_code: str, contributor_id: str, recording_id: str, now: datetime
    ) -> bool:
        """Marque la mission comme rendue (même après expiration : une voix arrivée tard reste précieuse).

        Returns:
            True si une réservation existait.
        """
        result = await self.session.execute(
            update(Assignment)
            .where(
                Assignment.prompt_id == prompt_id,
                Assignment.language_code == language_code,
                Assignment.contributor_id == contributor_id,
                Assignment.completed_at.is_(None),
            )
            .values(completed_at=now, recording_id=recording_id)
        )
        return bool(result.rowcount)
