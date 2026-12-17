"""Ce fichier sert à retrouver les votes perdus quand deux personnes écoutaient la même voix en même temps.

Usage, lancé à la main (dans le conteneur : `cd /app` puis la commande, sans `uv run`) :
  `python scripts/recount_votes.py`          liste les voix concernées, ne modifie rien
  `python scripts/recount_votes.py --apply`  corrige les compteurs, applique le consensus, verse les points
Le script affiche d'abord la base visée (hôte et nom, jamais l'utilisateur ni le mot de passe) et le mode.
Un vote perdu laisse le compteur de la voix inférieur au nombre réel de lignes de `validations` : seules ces voix sont
traitées. Une voix dont un compteur est supérieur au réel (données de démonstration) n'est jamais touchée.
Avec `--apply`, chaque voix est corrigée dans sa propre transaction, sous verrou, après un nouveau comptage : un vote
reçu entre la liste et la correction n'est jamais écrasé. Après correction, la règle de consensus et le versement des
points sont ceux du code existant (RecordingService, PointsService) ; un linguiste qui a déjà tranché l'emporte
toujours. Idempotent : un second passage ne trouve plus rien. Jamais lancé au démarrage.
"""

import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import RecordingStatus, Vote
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.collection.recording_repository import RecordingRepository
from app.database.session import dispose_engine, session_scope
from app.services.collection.points_service import PointsService
from app.services.collection.recording_service import RecordingService


@dataclass
class LostVotes:
    """A voice whose counters are below the real number of votes."""

    recording_id: str
    votes_yes: int
    votes_no: int
    real_yes: int
    real_no: int
    status: str


def _is_lost(votes_yes: int, votes_no: int, real_yes: int, real_no: int) -> bool:
    """At least one counter below the real count and none above it."""
    return votes_yes <= real_yes and votes_no <= real_no and (votes_yes < real_yes or votes_no < real_no)


async def find_lost_votes(session: AsyncSession) -> list[LostVotes]:
    """Affected voices, ordered by voice id (the lock order used by `RecordingService.vote_batch`)."""
    real = (
        select(
            Validation.recording_id.label("recording_id"),
            func.count().filter(Validation.vote == Vote.YES).label("real_yes"),
            func.count().filter(Validation.vote == Vote.NO).label("real_no"),
        )
        .group_by(Validation.recording_id)
        .subquery()
    )
    stmt = (
        select(Recording.id, Recording.votes_yes, Recording.votes_no, real.c.real_yes, real.c.real_no, Recording.status)
        .join(real, real.c.recording_id == Recording.id)
        .where(
            Recording.votes_yes <= real.c.real_yes,
            Recording.votes_no <= real.c.real_no,
            (Recording.votes_yes < real.c.real_yes) | (Recording.votes_no < real.c.real_no),
        )
        .order_by(Recording.id)
    )
    return [LostVotes(*row) for row in (await session.execute(stmt)).all()]


async def fix_voice(session: AsyncSession, recording_id: str) -> LostVotes | None:
    """Lock one voice, recount its validations and fix it if it is still affected.

    Returns:
        The voice with the recounted totals, or None when it was left untouched.
    """
    recording = await RecordingRepository(session).get_for_update(recording_id)
    if recording is None:
        return None
    counts = select(
        func.count().filter(Validation.vote == Vote.YES), func.count().filter(Validation.vote == Vote.NO)
    ).where(Validation.recording_id == recording_id)
    real_yes, real_no = (await session.execute(counts)).one()
    if not _is_lost(recording.votes_yes, recording.votes_no, real_yes, real_no):
        return None
    lost = LostVotes(recording_id, recording.votes_yes, recording.votes_no, real_yes, real_no, recording.status)
    recording.votes_yes, recording.votes_no = real_yes, real_no
    was_validated = recording.status == RecordingStatus.VALIDATED
    RecordingService._apply_consensus(recording)
    await session.flush()
    if recording.status == RecordingStatus.VALIDATED and not was_validated:
        await PointsService(session).award_for_validated(recording)
    return lost


async def recount_votes(*, apply: bool) -> list[LostVotes]:
    """List the affected voices and, with `apply`, fix them one transaction per voice.

    Returns:
        Without `apply`, the voices found. With it, only the voices really fixed (totals recounted under the lock).
    """
    async with session_scope() as session:
        found = await find_lost_votes(session)
    if not apply:
        return found
    fixed = []
    for lost in found:
        async with session_scope() as session:
            result = await fix_voice(session, lost.recording_id)
        if result is not None:
            fixed.append(result)
    return fixed


async def main(apply: bool) -> None:
    """Print the target and the mode, then the affected voices; fix them when `apply` is set."""
    url = make_url(settings.DATABASE_URL)
    print(f"Base visée : {url.host or 'fichier local'} / {url.database}")
    print("Mode : correction (--apply)" if apply else "Mode : lecture seule, rien n'est modifié")
    try:
        found = await recount_votes(apply=apply)
        for lost in found:
            print(
                f"{lost.recording_id} [{lost.status}] oui {lost.votes_yes} -> {lost.real_yes}, "
                f"non {lost.votes_no} -> {lost.real_no}"
            )
        verb = "corrigée(s)" if apply else "à corriger (relancer avec --apply)"
        print(f"{len(found)} voix {verb}.")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Retrouve les votes perdus par des écoutes simultanées.")
    parser.add_argument("--apply", action="store_true", help="corrige (sans cette option, rien n'est modifié)")
    asyncio.run(main(parser.parse_args().apply))
