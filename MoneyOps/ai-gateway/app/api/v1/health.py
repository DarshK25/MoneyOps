"""
Health check endpoints
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, Any
import time

from app.config import settings
from app.integrations.redis_client import get_redis
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)

# Track startup time
startup_time = time.time()


class HealthResponse(BaseModel):
    """Health check response model"""
    status: str
    version: str
    environment: str
    uptime_seconds: float
    checks: Dict[str, Any]

@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    Basic health check endpoint
    Returns service health and version info
    """
    uptime = time.time() - startup_time
    
    # Perform health checks
    checks = {
        "api": "healthy",
        "redis": "checking...",
        "backend": "checking...",
    }
    redis_client = await get_redis()
    if redis_client is not None:
        try:
            checks["redis"] = await redis_client.ping()
        except Exception:
            checks["redis"] = False
    else:
        checks["redis"] = False

    import httpx
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(settings.BACKEND_BASE_URL.rstrip('/') + '/api/invoices?limit=1')
            # We probe an auth-protected endpoint without a token on purpose:
            # 401/403 prove the API layer is alive and enforcing security.
            # Only connection errors / 5xx mean the backend is actually down.
            checks["backend"] = resp.status_code in (200, 401, 403)
    except Exception:
        checks["backend"] = False

    return HealthResponse(
        status="healthy",
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        uptime_seconds=round(uptime, 2),
        checks=checks,
    )


@router.get("/health/ready")
async def readiness_check():
    """
    Kubernetes readiness probe
    Checks if service can accept traffic
    """
    # Check dependencies
    checks = {
        "api": True,
    }
    try:
        redis_client = await get_redis()
        checks["redis"] = await redis_client.ping()
    except Exception:
        checks["redis"] = False

    import httpx
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(settings.BACKEND_BASE_URL.rstrip('/') + '/api/invoices?limit=1')
            # Same contract as /health: 401/403 == up & secured, network error/5xx == down.
            checks["backend"] = resp.status_code in (200, 401, 403)
    except Exception:
        checks["backend"] = False
    
    all_healthy = all(checks.values())
    
    if not all_healthy:
        raise HTTPException(status_code=503, detail="Service not ready")
    
    return {"status": "ready", "checks": checks}


@router.get("/health/live")
async def liveness_check():
    """
    Kubernetes liveness probe
    Simple check that process is alive
    """
    return {"status": "alive"}