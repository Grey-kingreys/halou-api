"""Ce fichier sert à regrouper les routes de l'application mobile (contributeurs, sans compte)."""

from fastapi import APIRouter

from app.api.v1.app import challenger, collection, contributors, languages, rewards


router = APIRouter()
router.include_router(languages.router)
router.include_router(contributors.router)
router.include_router(challenger.router)
router.include_router(collection.router)
router.include_router(rewards.router)
