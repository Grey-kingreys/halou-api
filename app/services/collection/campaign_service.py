"""Collaborator campaigns: creation, progress, status changes, and voice samples to listen to.

Rules:
- A collaborator sees and changes only the campaigns they created; any other campaign is "not found" for them.
- A collaborator writes a draft and sends it (soumise). Only an administrator activates a submitted campaign or
  finishes it; an active campaign can only be finished. Every action is recorded in the audit log.
- Progress counts the voices of the linked missions, or of the campaign language and theme when no mission is
  linked, received between the start and end dates. The committed budget is the share of the budget equal to the
  share of the goal reached (capped at the budget). No payment goes through the platform.
- Samples are validated voices with no open flag, served without anything about the person who speaks.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.constants import (
    CAMPAIGN_ADMIN_TRANSITIONS,
    CAMPAIGN_OWNER_TRANSITIONS,
    AuditAction,
    CampaignStatus,
)
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.storage import recording_file
from app.database.models.collection.campaign import Campaign
from app.database.repositories.collection.campaign_repository import CampaignRepository
from app.database.repositories.collection.language_repository import LanguageRepository
from app.schemas.collection.campaign import CampaignCreate, CampaignUpdate
from app.services.common.audit_service import AuditService


MODULE = "Campagnes"
DAILY_DAYS = 30
SAMPLES_COUNT = 6


def _hours(ms: int) -> float:
    return round(ms / 3_600_000, 2)


class CampaignService:
    """Campaign rules."""

    def __init__(self, session: AsyncSession) -> None:
        """Set up the service with the request session."""
        self.session = session
        self.campaigns = CampaignRepository(session)

    # ------------------------------------------------------------------ progress
    async def with_progress(self, campaign: Campaign, today: date | None = None) -> dict[str, Any]:
        """Campaign fields plus its computed progress and its hours per day."""
        today = today or datetime.now(UTC).date()
        missions = await self.campaigns.linked_missions(campaign.id)
        linked = missions > 0
        recorded_ms, validated_ms = await self.campaigns.totals(campaign, linked)
        validated = validated_ms / 3_600_000
        share = validated / campaign.target_hours if campaign.target_hours else 0.0

        last = min(campaign.ends_on, today)
        first = max(campaign.starts_on, last - timedelta(days=DAILY_DAYS - 1))
        daily: list[dict[str, Any]] = []
        if first <= last:
            per_day = await self.campaigns.daily_totals(campaign, linked, first)
            for offset in range((last - first).days + 1):
                day = first + timedelta(days=offset)
                day_recorded, day_validated = per_day.get(day.isoformat(), (0, 0))
                daily.append(
                    {"date": day, "hours_recorded": _hours(day_recorded), "hours_validated": _hours(day_validated)}
                )

        return {
            "id": campaign.id,
            "organization": campaign.organization,
            "title": campaign.title,
            "language_code": campaign.language_code,
            "theme": campaign.theme,
            "target_hours": campaign.target_hours,
            "budget_gnf": campaign.budget_gnf,
            "starts_on": campaign.starts_on,
            "ends_on": campaign.ends_on,
            "status": campaign.status,
            "created_by_name": campaign.created_by_name,
            "created_at": campaign.created_at,
            "updated_at": campaign.updated_at,
            "missions_count": missions,
            "hours_recorded": _hours(recorded_ms),
            "hours_validated": _hours(validated_ms),
            "progress_percent": round(share * 100),
            "budget_committed_gnf": round(campaign.budget_gnf * min(1.0, share)),
            "daily": daily,
        }

    async def _page(self, stmt: Any, offset: int, limit: int) -> dict:
        items, total = await self.campaigns.paginate(stmt, offset=offset, limit=limit)
        return {
            "items": [await self.with_progress(item) for item in items],
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    # ------------------------------------------------------------------ collaborator
    async def own_page(self, user: AuthenticatedUser, *, offset: int, limit: int) -> dict:
        """Page of the campaigns created by the collaborator, with their progress."""
        return await self._page(self.campaigns.owner_query(user.id), offset, limit)

    async def own(self, campaign_id: str, user: AuthenticatedUser) -> Campaign:
        """A campaign of the collaborator.

        Raises:
            NotFoundError: unknown campaign, or a campaign of someone else (never revealed).
        """
        campaign = await self.campaigns.get(campaign_id)
        if campaign is None or campaign.created_by_id != user.id:
            raise NotFoundError("Campagne introuvable.", details={"id": campaign_id})
        return campaign

    async def create(self, payload: CampaignCreate, user: AuthenticatedUser) -> Campaign:
        """Create a draft campaign, or send it at once when `submit` is true."""
        data = payload.model_dump(exclude={"submit"})
        await self._check_language(data["language_code"])
        status = CampaignStatus.SUBMITTED if payload.submit else CampaignStatus.DRAFT
        campaign = await self.campaigns.create(
            **data, status=status, created_by_id=user.id, created_by_name=user.full_name
        )
        await self._log(user, AuditAction.CREATE, campaign, {"statut": str(status)})
        return campaign

    async def update(self, campaign_id: str, payload: CampaignUpdate, user: AuthenticatedUser) -> Campaign:
        """Change a draft campaign of the collaborator.

        Raises:
            ConflictError: the campaign was already sent.
            ValidationError: unknown language, or end date before the start date.
        """
        campaign = await self.own(campaign_id, user)
        if campaign.status != CampaignStatus.DRAFT:
            raise ConflictError(
                "Cette campagne a déjà été envoyée : elle ne peut plus être modifiée.",
                details={"status": campaign.status},
            )
        changes = payload.model_dump(exclude_unset=True)
        if "language_code" in changes:
            await self._check_language(changes["language_code"])
        starts_on = changes.get("starts_on", campaign.starts_on)
        ends_on = changes.get("ends_on", campaign.ends_on)
        if ends_on < starts_on:
            raise ValidationError("La date de fin doit venir après la date de début.", details={"field": "endsOn"})
        await self.campaigns.update(campaign, **changes)
        await self._log(user, AuditAction.UPDATE, campaign, {key: str(value) for key, value in changes.items()})
        return campaign

    async def submit(self, campaign_id: str, user: AuthenticatedUser) -> Campaign:
        """Send a draft campaign to the administrators."""
        campaign = await self.own(campaign_id, user)
        return await self._move(campaign, CampaignStatus.SUBMITTED, CAMPAIGN_OWNER_TRANSITIONS, user)

    # ------------------------------------------------------------------ back office
    async def admin_page(self, *, status: CampaignStatus | None, offset: int, limit: int) -> dict:
        """Page of every campaign, filtered by status, with their progress."""
        return await self._page(self.campaigns.admin_query(status), offset, limit)

    async def change_status(self, campaign_id: str, status: CampaignStatus, user: AuthenticatedUser) -> Campaign:
        """Activate a submitted campaign, or finish a submitted or active one.

        Raises:
            NotFoundError: unknown campaign.
            ConflictError: change not allowed from the current status.
        """
        campaign = await self.campaigns.get_for_update(campaign_id)
        if campaign is None:
            raise NotFoundError("Campagne introuvable.", details={"id": campaign_id})
        return await self._move(campaign, status, CAMPAIGN_ADMIN_TRANSITIONS, user)

    # ------------------------------------------------------------------ samples
    async def samples(self, language_code: str, theme: str | None) -> list[dict[str, Any]]:
        """A few validated voices of a language (and theme), without anything about who speaks."""
        await self._check_language(language_code)
        voices = await self.campaigns.validated_samples(language_code, theme, SAMPLES_COUNT)
        return [
            {
                "id": voice.id,
                "language_code": voice.language_code,
                "theme": voice.prompt.theme if voice.prompt else None,
                "duration_ms": voice.duration_ms,
                "prompt_text_fr": voice.prompt.text_fr if voice.prompt else None,
            }
            for voice in voices
        ]

    async def sample_audio(self, recording_id: str) -> tuple[str, str]:
        """File of a validated voice (any other voice is "not found").

        Raises:
            NotFoundError: unknown voice, not validated, withdrawn, or file missing.
        """
        voice = await self.campaigns.get_validated_sample(recording_id)
        if voice is None or not voice.audio_path:
            raise NotFoundError("Échantillon introuvable.", details={"id": recording_id})
        path = recording_file(voice.audio_path)
        if not path.exists():
            raise NotFoundError("Fichier audio introuvable.", details={"id": recording_id})
        return str(path), voice.mime_type

    # ------------------------------------------------------------------ helpers
    async def _check_language(self, code: str) -> None:
        language = await LanguageRepository(self.session).get(code)
        if language is None or not language.is_active:
            raise ValidationError("Choisissez une langue ouverte à la collecte.", details={"field": "languageCode"})

    async def _move(
        self,
        campaign: Campaign,
        status: CampaignStatus,
        allowed: dict[CampaignStatus, set[CampaignStatus]],
        user: AuthenticatedUser,
    ) -> Campaign:
        current = CampaignStatus(campaign.status)
        if status not in allowed.get(current, set()):
            raise ConflictError(
                "Ce changement n'est pas possible pour cette campagne dans son état actuel.",
                details={"status": str(current), "requested": str(status)},
            )
        await self.campaigns.update(campaign, status=status)
        await self._log(user, AuditAction.STATUS, campaign, {"de": str(current), "vers": str(status)})
        return campaign

    async def _log(
        self, user: AuthenticatedUser, action: AuditAction, campaign: Campaign, details: dict | None = None
    ) -> None:
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=action,
            module=MODULE,
            resource=campaign.title,
            ip_address=user.ip,
            details=details,
        )
