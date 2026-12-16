"""Ce fichier sert à créditer les points des contributeurs et à calculer le total, les points en attente et la série.

Règles :
- Les points ne sont crédités qu'à la validation d'une voix (par 3 avis concordants ou par un linguiste) :
  10 points à son auteur, 2 points à chaque personne qui l'a jugée correcte (vote « oui » ; un « non » ne rapporte rien).
- Une ligne de points est unique par voix, personne et origine : valider deux fois ne crédite pas deux fois.
- Les points d'un téléphone sans compte sont « en attente » ; ils deviennent « confirmés » dès que le téléphone
  est rattaché à un compte Challenger. Pour un compte, le total réunit tous ses téléphones.
- Exchanging points for a reward debits them at once (negative line); a refused exchange gives them back.
- Série de jours : jours consécutifs (à l'heure de Conakry) avec au moins une voix envoyée ou un avis donné. Elle
  reste en vie jusqu'à la fin du lendemain du dernier jour de contribution. Bonus : 1 point par jour à partir du
  deuxième, plafonné à 7. Il est calculé à la demande, affiché à part et jamais ajouté au total confirmé.
"""

import hashlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import PointKind
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording
from app.database.models.collection.reward import Redemption
from app.database.repositories.collection.account_repository import AccountRepository, PointRepository
from app.database.repositories.collection.recording_repository import ValidationRepository


STREAK_LOOKBACK_DAYS = 400
LEADERBOARD_SIZE = 10


def public_name(account_id: str, display_name: str | None) -> str:
    """Nom montrable aux autres : prénom + initiale du dernier mot (« Mariama D. »), sinon « Contributeur 4F2A »."""
    words = (display_name or "").split()
    if not words:
        return f"Contributeur {hashlib.sha256(account_id.encode()).hexdigest()[:4].upper()}"
    if len(words) == 1:
        return words[0]
    return f"{words[0]} {words[-1][0].upper()}."


def week_start(now: datetime) -> datetime:
    """Lundi 00h00 de la semaine en cours, à l'heure de Conakry."""
    local = now.astimezone(ZoneInfo(settings.TIMEZONE))
    return (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


class PointsService:
    """Crédit et lecture des points."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.points = PointRepository(session)

    async def award_for_validated(self, recording: Recording) -> None:
        """Crédite l'auteur et les auditeurs d'une voix qui vient d'être validée (idempotent).

        Args:
            recording: voix passée au statut « valide ».
        """
        already = await self.points.credited(recording.id)
        if (recording.contributor_id, PointKind.RECORDING) not in already:
            await self.points.create(
                contributor_id=recording.contributor_id,
                recording_id=recording.id,
                kind=PointKind.RECORDING,
                points=settings.POINTS_PER_VALIDATED_RECORDING,
            )
        for listener_id in await ValidationRepository(self.session).yes_listener_ids(recording.id):
            if (listener_id, PointKind.LISTENING) not in already:
                await self.points.create(
                    contributor_id=listener_id,
                    recording_id=recording.id,
                    kind=PointKind.LISTENING,
                    points=settings.POINTS_PER_LISTENING,
                )

    async def account_total(self, account_id: str) -> int:
        """Confirmed points of a Challenger account (all its phones), exchanges already deducted."""
        return await self.points.total(await AccountRepository(self.session).contributor_ids(account_id))

    async def debit_for(self, redemption: Redemption) -> None:
        """Debit the points of an exchange request (negative line)."""
        await self.points.create(
            contributor_id=redemption.contributor_id,
            redemption_id=redemption.id,
            kind=PointKind.REDEMPTION,
            points=-redemption.points,
        )

    async def refund_for(self, redemption: Redemption) -> None:
        """Give back the points of a refused exchange request."""
        await self.points.create(
            contributor_id=redemption.contributor_id,
            redemption_id=redemption.id,
            kind=PointKind.REFUND,
            points=redemption.points,
        )

    async def summary(self, contributor: Contributor) -> dict:
        """Points et série du téléphone (ou de son compte, s'il est Challenger).

        Returns:
            confirmed_points, pending_points, streak_days, streak_bonus_points, contributed_today.
        """
        if contributor.account_id:
            ids = await AccountRepository(self.session).contributor_ids(contributor.account_id)
        else:
            ids = [contributor.id]
        total = await self.points.total(ids)
        pending_voices, pending_votes = await self.points.pending_points_inputs(ids)
        # Potential points of decisions not taken yet: an author earns when his voice is validated, a listener earns
        # when the voice he judged is validated and he said yes (his agreement is unknown while the voice is pending).
        potential = (
            pending_voices * settings.POINTS_PER_VALIDATED_RECORDING + pending_votes * settings.POINTS_PER_LISTENING
        )
        streak_days, today = await self._streak(ids)
        return {
            "confirmed_points": total if contributor.account_id else 0,
            # A device without account also keeps the points it already earned here: they are waiting for an account.
            "pending_points": potential if contributor.account_id else total + potential,
            "streak_days": streak_days,
            "streak_bonus_points": min(
                max(streak_days - 1, 0) * settings.STREAK_BONUS_PER_DAY, settings.STREAK_BONUS_MAX
            ),
            "contributed_today": today,
        }

    async def _streak(self, contributor_ids: list[str]) -> tuple[int, bool]:
        zone = ZoneInfo(settings.TIMEZONE)
        now = utcnow()
        times = await self.points.contribution_times(contributor_ids, now - timedelta(days=STREAK_LOOKBACK_DAYS))
        days = {as_utc(t).astimezone(zone).date() for t in times if t is not None}  # type: ignore[union-attr]
        today = now.astimezone(zone).date()
        day = today if today in days else today - timedelta(days=1)
        streak = 0
        while day in days:
            streak += 1
            day -= timedelta(days=1)
        return streak, today in days

    async def leaderboard(self, contributor: Contributor, period: str) -> dict:
        """Classement de tous les comptes Challenger (0 point compris) par points gagnés sur la période.

        Égalité : même rang (1, 2, 2, 4) ; dans la liste, celui qui a atteint son total le premier passe devant.
        """
        since = week_start(utcnow()) if period == "week" else None
        repo = AccountRepository(self.session)
        top = await self.points.top_accounts(since, LEADERBOARD_SIZE)
        entries: list[dict] = []
        for index, (account_id, display_name, points) in enumerate(top):
            rank = entries[-1]["rank"] if entries and entries[-1]["points"] == points else index + 1
            entries.append(
                {
                    "rank": rank,
                    "name": public_name(account_id, display_name),
                    "points": points,
                    "is_me": account_id == contributor.account_id,
                }
            )
        mine = await self.points.account_rank(contributor.account_id, since) if contributor.account_id else None
        me = None
        if mine is not None:  # always the case for a Challenger: every account with a device is on the board
            account = await repo.get(contributor.account_id)
            me = {"rank": mine[0], "name": public_name(contributor.account_id, account.display_name), "points": mine[1]}
        return {"period": period, "entries": entries, "me": me}
