"""Ce fichier sert à regrouper les routes du back-office, toutes préfixées par /admin et authentifiées."""

from fastapi import APIRouter

from app.api.v1.admin import (
    audit,
    campaigns,
    dashboard,
    languages,
    moderation,
    prompts,
    recordings,
    rewards,
    roles,
    users,
)


router = APIRouter(prefix="/admin")
router.include_router(dashboard.router)
router.include_router(languages.router)
router.include_router(prompts.router)
router.include_router(recordings.router)
router.include_router(moderation.router)
router.include_router(rewards.router)
router.include_router(campaigns.router)
router.include_router(users.router)
router.include_router(roles.router)
router.include_router(audit.router)
