"""Aggregate all API sub-routers into a single router."""

from __future__ import annotations

from fastapi import APIRouter

from backend.api.transactions import router as transactions_router
from backend.api.analytics import router as analytics_router
from backend.api.internal import router as internal_router
from backend.api.ingest import router as ingest_router
from backend.api.webapp import router as webapp_router

router = APIRouter()
router.include_router(transactions_router)
router.include_router(analytics_router)
router.include_router(internal_router)
router.include_router(ingest_router)
router.include_router(webapp_router)
