"""Routes of the collaborator space (labs, NGOs, operators), all under /collaborator and authenticated."""

from fastapi import APIRouter

from app.api.v1.collaborator import campaigns


router = APIRouter(prefix="/collaborator")
router.include_router(campaigns.router)
