"""Ce fichier sert à importer tous les modèles ORM (Alembic et les tests les découvrent ici)."""

from app.database.models.collection.account import Account, PointEntry, VerificationCode
from app.database.models.collection.campaign import Campaign
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.language import Language, VoiceGuide
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording, RecordingFlag, Validation
from app.database.models.collection.reward import Redemption, RewardOffer
from app.database.models.common.audit_log import AuditLog
from app.database.models.common.role import Role
from app.database.models.common.user import User
from app.database.models.common.user_invitation import UserInvitation


__all__ = [
    "Account",
    "AuditLog",
    "Campaign",
    "Contributor",
    "Language",
    "PointEntry",
    "Prompt",
    "Recording",
    "RecordingFlag",
    "Redemption",
    "RewardOffer",
    "Role",
    "User",
    "UserInvitation",
    "Validation",
    "VerificationCode",
    "VoiceGuide",
]
