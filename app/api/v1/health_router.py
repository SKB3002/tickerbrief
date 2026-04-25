"""Health check router for the Equity Research Agent API.

Provides a single GET /health endpoint that load balancers, Docker health checks,
and uptime monitors can poll to verify the service is running.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Return a simple liveness indicator.

    Returns:
        A dict with ``status`` and ``message`` keys confirming the service is up.
    """
    return {"status": "ok", "message": "Service is healthy"}
