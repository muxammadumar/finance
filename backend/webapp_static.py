"""Serve the built Telegram Mini App (webapp/, a static Nuxt SPA) under /app/.

The files hold no data (that comes from /api/app/*, which needs Telegram's
initData), so they are public. Unknown paths get the SPA shell so client-side
routes like /app/debts/Ali survive a reload.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEBAPP_DIR = Path(os.getenv("WEBAPP_DIR", str(_PROJECT_ROOT / "webapp" / ".output" / "public")))

# Hashed build assets never change; the HTML must always be fresh.
_IMMUTABLE = "public, max-age=31536000, immutable"
_NO_CACHE = "no-cache"

router = APIRouter(include_in_schema=False)


@router.get("/app")
async def app_root_redirect():
    return RedirectResponse("/app/", status_code=308)


@router.get("/app/{path:path}")
async def serve_app(path: str):
    root = WEBAPP_DIR.resolve()
    if not root.is_dir():
        raise HTTPException(status_code=503, detail="The app is not built yet.")

    if path:
        target = (root / path).resolve()
        # resolve() collapses "..", so this rejects anything outside the build.
        if root in target.parents and target.is_file():
            cache = _IMMUTABLE if path.startswith("_nuxt/") else _NO_CACHE
            return FileResponse(target, headers={"Cache-Control": cache})

    shell = root / ("index.html" if not path else "200.html")
    if not shell.is_file():
        shell = root / "index.html"
    return FileResponse(shell, headers={"Cache-Control": _NO_CACHE})
