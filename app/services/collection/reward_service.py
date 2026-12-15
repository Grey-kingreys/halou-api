"""Ce fichier sert à attribuer, confirmer et compter les points (CHA-05 à CHA-07, API-11).

Règle : un point n'est **confirmé** que lorsque la voix qui l'a fait naître est jugée.
- voix validée : 10 points à son auteur, et le bonus de série qu'elle a apporté ;
- avis : 2 points si l'avis va dans le sens de la décision finale (« oui » sur une voix validée, « non » sur une
  voix rejetée), rien sinon ;
- voix rejetée ou retirée : ses points sont annulés.
Tant que la voix n'est pas jugée, les points sont « en attente » : le téléphone les affiche ainsi (CHA-07).
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import RecordingStatus, RewardKind, RewardStatus, Vote
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.collection.recording_repository import ValidationRepository
from app.database.repositories.collection.reward_repository import RewardRepository


def local_day(moment: datetime) -> date:
    """Jour calendaire à Conakry d'un instant (la série se compte en jours locaux).

    Args:
        moment: instant, avec ou sans fuseau (UTC si naïf).

    Returns:
        La date locale.
    """
    return as_utc(moment).astimezone(ZoneInfo(settings.TIMEZONE)).date()  # type: ignore[union-attr]


def streak_ending(days: set[date], last: date) -> int:
    """Nombre de jours consécutifs avec au moins une voix, en remontant depuis `last`.

    Args:
        days: jours où la personne a enregistré.
        last: jour de départ.

    Returns:
        La longueur de la série (0 si `last` n'en fait pas partie).
    """
    length = 0
    while last - timedelta(days=length) in days:
        length += 1
    return length


def streak_bonus(length: int) -> int:
    """Bonus de série : 2e jour +2, 3e jour +4…, plafonné (10 par défaut).

    Args:
        length: longueur de la série.

    Returns:
        Les points de bonus.
    """
    if length < 2:
        return 0
    return min((length - 1) * settings.STREAK_BONUS_PER_DAY, settings.STREAK_BONUS_MAX)


class RewardService:
    """Règles des points."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.rewards = RewardRepository(session)

    async def on_recording(self, recording: Recording) -> None:
        """Voix reçue : 10 points en attente, et le bonus de série si elle ouvre un nouveau jour."""
        await self._add(recording.contributor_id, recording.id, RewardKind.RECORDING, settings.POINTS_RECORDING)
        day = local_day(recording.recorded_at)
        recent = await self.rewards.recorded_days(
            recording.contributor_id, as_utc(recording.recorded_at) - timedelta(days=60)
        )
        same_day = sum(1 for moment in recent if local_day(moment) == day)
        if same_day > 1:
            return  # le bonus du jour a déjà été donné par une autre voix
        bonus = streak_bonus(streak_ending({local_day(m) for m in recent}, day))
        if bonus:
            await self._add(recording.contributor_id, recording.id, RewardKind.STREAK, bonus)

    async def on_vote(self, validation: Validation) -> None:
        """Avis reçu : 2 points en attente pour l'auditeur."""
        await self._add(
            validation.contributor_id, validation.recording_id, RewardKind.VALIDATION, settings.POINTS_VALIDATION
        )

    async def settle(self, recording: Recording) -> None:
        """Confirme ou annule les points liés à une voix selon son statut (rejouable sans effet de bord)."""
        events = await self.rewards.for_recording(recording.id)
        if not events:
            return
        votes = {v.contributor_id: v.vote for v in await ValidationRepository(self.session).for_recording(recording.id)}
        now = utcnow()
        for event in events:
            status = self._decide(recording.status, event, votes.get(event.contributor_id))
            if event.status != status:
                event.status = status
                event.decided_at = None if status == RewardStatus.PENDING else now
        await self.session.flush()

    @staticmethod
    def _decide(recording_status: str, event, vote: str | None) -> RewardStatus:
        if recording_status == RecordingStatus.PENDING:
            return RewardStatus.PENDING
        if recording_status == RecordingStatus.WITHDRAWN:
            return RewardStatus.CANCELLED
        validated = recording_status == RecordingStatus.VALIDATED
        if event.kind == RewardKind.VALIDATION:
            agrees = (vote == Vote.YES) == validated
            return RewardStatus.CONFIRMED if vote is not None and agrees else RewardStatus.CANCELLED
        return RewardStatus.CONFIRMED if validated else RewardStatus.CANCELLED

    async def summary(self, contributor: Contributor) -> dict:
        """Points confirmés et en attente, série en cours, derniers mouvements."""
        totals = await self.rewards.totals(contributor.id)
        today = local_day(utcnow())
        recent = await self.rewards.recorded_days(contributor.id, utcnow() - timedelta(days=400))
        days = {local_day(moment) for moment in recent}
        # La série reste « en cours » si la personne a parlé hier mais pas encore aujourd'hui
        current = streak_ending(days, today) or streak_ending(days, today - timedelta(days=1))
        return {
            "mode": contributor.mode,
            "points_confirmed": totals.get(RewardStatus.CONFIRMED, 0),
            "points_pending": totals.get(RewardStatus.PENDING, 0),
            "streak_days": current,
            "spoke_today": today in days,
            # Bonus du prochain jour de série : aujourd'hui si la personne n'a pas encore parlé, sinon demain
            "next_streak_bonus": streak_bonus(current + 1),
            "events": await self.rewards.recent(contributor.id),
        }

    async def _add(self, contributor_id: str, recording_id: str, kind: str, points: int) -> None:
        try:
            async with self.session.begin_nested():
                await self.rewards.create(
                    contributor_id=contributor_id, recording_id=recording_id, kind=kind, points=points
                )
        except IntegrityError:
            return  # déjà attribué (renvoi)
