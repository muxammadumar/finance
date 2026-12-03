"""Aggregate all API sub-routers into a single router."""

from __future__ import annotations

from fastapi import APIRouter

from backend.api.internal import router as internal_router
from backend.api.ingest import router as ingest_router
from backend.api.webapp import router as webapp_router

router = APIRouter()
router.include_router(internal_router)
router.include_router(ingest_router)
router.include_router(webapp_router)
