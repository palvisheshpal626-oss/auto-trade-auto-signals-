"""API routes for dynamic Level 0-5 Readiness Certification Matrix."""
from __future__ import annotations

from fastapi import APIRouter

from app.core.readiness_certification_engine import compute_readiness_matrix

router = APIRouter(prefix="/api/v1/readiness-certification", tags=["Readiness Certification"])


@router.get("/matrix")
def get_readiness_certification_matrix():
    """Return live evidence-computed Level 0-5 readiness certification matrix."""
    return compute_readiness_matrix()
