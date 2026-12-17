"""Ce fichier sert à regrouper toutes les routes de l'API v1 dans un seul routeur."""

from fastapi import APIRouter

from app.api.v1 import auth, health
from app.api.v1.admin import router as admin_router
from app.api.v1.app import router as app_router
from app.api.v1.collaborator import router as collaborator_router


api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(app_router)
api_router.include_router(admin_router)
api_router.include_router(collaborator_router)
