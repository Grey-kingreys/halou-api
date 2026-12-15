"""Ce fichier sert à importer tous les modèles ORM (Alembic et les tests les découvrent ici)."""

from app.database.models.collection.assignment import Assignment
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.language import Language, VoiceGuide
from app.database.models.collection.prompt import Prompt, PromptAudio
from app.database.models.collection.recording import Recording, Validation
from app.database.models.collection.reward import RewardEvent, VerificationCode
from app.database.models.common.audit_log import AuditLog
from app.database.models.common.role import Role
from app.database.models.common.user import User


__all__ = [
    "Assignment",
    "AuditLog",
    "Contributor",
    "Language",
    "Prompt",
    "PromptAudio",
    "Recording",
    "RewardEvent",
    "Role",
    "User",
    "Validation",
    "VerificationCode",
    "VoiceGuide",
]
