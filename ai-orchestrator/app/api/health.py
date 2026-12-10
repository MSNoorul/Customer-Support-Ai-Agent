import logging

import psycopg
from fastapi import APIRouter, Request, Response, status

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def liveness() -> dict:
    """Process is up. Never checks dependencies, so a DB outage doesn't trigger restarts."""
    return {"status": "ok"}


@router.get("/readyz")
async def readiness(request: Request, response: Response) -> dict:
    """Service can do useful work: the conversation store is reachable."""
    try:
        await request.app.state.db.ping()
    except (psycopg.Error, OSError):
        # The exception can contain connection details; log it, never return it.
        logger.warning("readiness check failed: postgres", exc_info=True)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "checks": {"postgres": "unavailable"}}
    return {"status": "ready", "checks": {"postgres": "ok"}}
