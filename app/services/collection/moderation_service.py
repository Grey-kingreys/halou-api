"""Ce fichier sert à repérer ce qui demande l'œil d'un modérateur : voix signalées, comptes suspects, validateurs croisés.

Les comptes suspects et les validateurs croisés sont calculés à chaque lecture, sans table : les seuils sont les
constantes ci-dessous. Retirer une voix réutilise le retrait du consentement : audio supprimé, statut « retire »,
jamais exportée.
"""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.constants import (
    AuditAction,
    FlagDecision,
    FlagReason,
    FlagStatus,
    LogLevel,
    RecordingStatus,
    SuspicionReason,
)
from app.core.exceptions import ConflictError
from app.core.storage import delete_recording_file
from app.database.base import utcnow
from app.database.models.collection.recording import Recording, RecordingFlag
from app.database.repositories.collection.moderation_repository import RecordingFlagRepository
from app.database.repositories.collection.recording_repository import RecordingRepository
from app.schemas.collection.moderation import FlagResolutionIn
from app.services.common.audit_service import AuditService


MODULE = "Modération"

# Suspicious accounts
DAILY_RECORDINGS_LIMIT = 50  # voix enregistrées en un seul jour au-delà desquelles le volume est anormal
REJECTION_MIN_RECORDINGS = 10  # le taux de rejet n'est jugé qu'à partir de ce nombre de voix
REJECTION_RATE_LIMIT = 0.5  # part de voix rejetées à partir de laquelle le compte est suspect
SAME_DURATION_TOLERANCE_MS = 150  # deux durées à moins de 150 ms l'une de l'autre sont « quasi identiques »
SAME_DURATION_STREAK = 5  # nombre de voix d'affilée de durée quasi identique qui rend le compte suspect

# Cross validators
CROSS_MIN_VOTES = 5  # « oui » minimum dans chaque sens
CROSS_MIN_SHARE = 0.5  # part minimale des avis de chacun donnés aux voix de l'autre


def is_split(recording: Recording) -> bool:
    """Avis partagés : voix encore en attente avec au moins un « oui » et un « non »."""
    return recording.status == RecordingStatus.PENDING and recording.votes_yes > 0 and recording.votes_no > 0


def longest_same_duration_streak(durations: Sequence[int]) -> int:
    """Plus longue série de durées consécutives à moins de `SAME_DURATION_TOLERANCE_MS` de la première de la série."""
    best = run = 0
    start = None
    for duration in durations:
        if start is not None and abs(duration - start) <= SAME_DURATION_TOLERANCE_MS:
            run += 1
        else:
            start, run = duration, 1
        best = max(best, run)
    return best


class ModerationService:
    """Règles de la modération."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.flags = RecordingFlagRepository(session)
        self.recordings = RecordingRepository(session)

    # ------------------------------------------------------------------ voix signalées
    async def flagged_page(
        self,
        *,
        status: FlagStatus,
        reason: FlagReason | None,
        language_code: str | None,
        offset: int,
        limit: int,
    ) -> dict:
        """Page de voix signalées, chacune avec ses raisons et ses signalements."""
        stmt = self.flags.flagged_query(status=status, reason=reason, language_code=language_code)
        recordings, total = await self.flags.paginate(stmt, offset=offset, limit=limit)
        items = await self._describe(list(recordings), status)
        return {"items": items, "total": total, "offset": offset, "limit": limit}

    async def _describe(self, recordings: list[Recording], status: FlagStatus) -> list[dict]:
        by_recording: dict[str, list[RecordingFlag]] = {r.id: [] for r in recordings}
        for flag in await self.flags.for_recordings(list(by_recording)):
            by_recording[flag.recording_id].append(flag)
        items = []
        for recording in recordings:
            flags = by_recording[recording.id]
            reasons = []
            decided_split = status == FlagStatus.RESOLVED and any(
                flag.source == FlagReason.SPLIT_VOTES for flag in flags
            )
            if is_split(recording) or decided_split:
                reasons.append(FlagReason.SPLIT_VOTES)
            if any(flag.source == FlagReason.MANUAL for flag in flags):
                reasons.append(FlagReason.MANUAL)
            items.append({"recording": recording, "status": status, "reasons": reasons, "flags": flags})
        return items

    async def flag(self, recording_id: str, reason: str, user: AuthenticatedUser) -> RecordingFlag:
        """Signale une voix à la main.

        Raises:
            NotFoundError: voix inconnue.
            ConflictError: voix retirée, ou déjà signalée et pas encore traitée.
        """
        recording = await self.recordings.get_or_404(recording_id)
        if recording.status == RecordingStatus.WITHDRAWN:
            raise ConflictError("Cette voix est déjà retirée.")
        if await self.flags.open_for(recording.id):
            raise ConflictError("Cette voix est déjà signalée et attend une décision.")
        flag = await self.flags.create(
            recording_id=recording.id,
            source=FlagReason.MANUAL,
            reason=reason,
            status=FlagStatus.OPEN,
            created_by_id=user.id,
            created_by_name=user.full_name,
            created_at=utcnow(),
        )
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.CREATE,
            module=MODULE,
            resource=recording.id,
            ip_address=user.ip,
            details={"motif": reason},
        )
        return flag

    async def resolve(self, recording_id: str, payload: FlagResolutionIn, user: AuthenticatedUser) -> dict:
        """Garde ou retire une voix signalée ; ferme tous ses signalements ouverts.

        Raises:
            NotFoundError: voix inconnue.
            ConflictError: la voix n'est pas signalée, ou déjà retirée.
        """
        recording = await self.recordings.get_or_404(recording_id)
        if recording.status == RecordingStatus.WITHDRAWN:
            raise ConflictError("Cette voix est déjà retirée.")
        open_flags = list(await self.flags.open_for(recording.id))
        split_pending = is_split(recording) and not await self.flags.has_resolved(recording.id)
        if not open_flags and not split_pending:
            raise ConflictError("Cette voix n'est pas signalée.")

        now = utcnow()
        resolution = {
            "status": FlagStatus.RESOLVED,
            "decision": payload.decision,
            "resolution_note": payload.note,
            "resolved_by_id": user.id,
            "resolved_by_name": user.full_name,
            "resolved_at": now,
        }
        for flag in open_flags:
            await self.flags.update(flag, **resolution)
        if split_pending and not open_flags:
            # Keeps the decision so that a voice with split votes does not come back in the list
            await self.flags.create(
                recording_id=recording.id, source=FlagReason.SPLIT_VOTES, created_at=now, **resolution
            )

        if payload.decision == FlagDecision.REMOVE:
            for path in await self.recordings.withdraw_one(recording.id):
                delete_recording_file(path)
            await self.session.refresh(recording)
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.STATUS,
            module=MODULE,
            resource=recording.id,
            level=LogLevel.WARNING if payload.decision == FlagDecision.REMOVE else LogLevel.INFO,
            ip_address=user.ip,
            details={"decision": str(payload.decision), "note": payload.note or ""},
        )
        return (await self._describe([recording], FlagStatus.RESOLVED))[0]

    # ------------------------------------------------------------------ comptes suspects
    async def suspicious_contributors(self) -> list[dict]:
        """Contributeurs au volume anormal, au taux de rejet élevé ou aux durées identiques en série."""
        totals = await self.flags.contributor_totals()
        per_day = await self.flags.max_recordings_per_day()
        candidates = [cid for cid, _, count, _ in totals if count >= SAME_DURATION_STREAK]
        durations: dict[str, list[int]] = {}
        for cid, duration in await self.flags.durations_in_order(candidates):
            durations.setdefault(cid, []).append(duration)

        rows = []
        for cid, language_code, count, rejected in totals:
            rate = rejected / count if count else 0.0
            max_day = per_day.get(cid, 0)
            streak = longest_same_duration_streak(durations.get(cid, []))
            reasons = []
            if max_day >= DAILY_RECORDINGS_LIMIT:
                reasons.append(SuspicionReason.DAILY_VOLUME)
            if count >= REJECTION_MIN_RECORDINGS and rate >= REJECTION_RATE_LIMIT:
                reasons.append(SuspicionReason.REJECTION_RATE)
            if streak >= SAME_DURATION_STREAK:
                reasons.append(SuspicionReason.SAME_DURATION)
            if not reasons:
                continue
            rows.append(
                {
                    "contributor_id": cid,
                    "language_code": language_code,
                    "reason": reasons[0],
                    "reasons": reasons,
                    "recordings": count,
                    "rejected": rejected,
                    "rejection_rate": round(rate, 3),
                    "max_recordings_per_day": max_day,
                    "same_duration_streak": streak,
                }
            )
        severity = list(SuspicionReason)
        rows.sort(key=lambda row: (severity.index(row["reason"]), -len(row["reasons"]), -row["recordings"]))
        return rows

    # ------------------------------------------------------------------ validateurs croisés
    async def validator_pairs(self) -> list[dict]:
        """Paires de contributeurs qui donnent surtout leurs « oui » aux voix l'un de l'autre."""
        yes = {(listener, author): n for listener, author, n in await self.flags.yes_votes_by_pair(CROSS_MIN_VOTES)}
        pairs = sorted({tuple(sorted(key)) for key in yes if key[0] != key[1] and (key[1], key[0]) in yes})
        people = sorted({cid for pair in pairs for cid in pair})
        totals = await self.flags.votes_by_listener(people)
        languages = await self.flags.languages_of(people)
        rows = []
        for a, b in pairs:
            a_to_b, b_to_a = yes[(a, b)], yes[(b, a)]
            share_a, share_b = a_to_b / totals[a], b_to_a / totals[b]
            if share_a < CROSS_MIN_SHARE or share_b < CROSS_MIN_SHARE:
                continue
            crossed = a_to_b + b_to_a
            rows.append(
                {
                    "contributor_a": a,
                    "contributor_b": b,
                    "language_code": languages.get(a, ""),
                    "votes_a_to_b": a_to_b,
                    "votes_b_to_a": b_to_a,
                    "share_a_to_b": round(share_a, 3),
                    "share_b_to_a": round(share_b, 3),
                    "crossed_votes": crossed,
                    "rate": round(crossed / (totals[a] + totals[b]), 3),
                }
            )
        rows.sort(key=lambda row: (-row["rate"], -row["crossed_votes"]))
        return rows
