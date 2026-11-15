"""Per-agent concurrency limiter for BaseExecutor.

Tracks how many executions of a given agent are currently running per org in
Redis. Falls back to an in-process counter if Redis is unavailable, so agents
never get hard-blocked by an infrastructure outage.
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from app.integrations.redis_client import get_redis
except Exception:  # pragma: no cover - redis client import failure
    get_redis = None

_inprocess_counts: dict[tuple[str, str], int] = {}

MAX_CONCURRENT_EXECUTIONS_PER_AGENT = int(
    getattr(__import__("app.config.config", fromlist=["settings"]).settings,
            "AGENT_MAX_CONCURRENCY", 5)
)

_KEY_PREFIX = "agent_concurrency"
_KEY_TTL_S = 3600


def _key(agent_name: str, org_id: str) -> str:
    return f"{_KEY_PREFIX}:{org_id}:{agent_name}"


async def check_executor_concurrency(agent_name: str, org_id: Optional[str]) -> bool:
    """Return True if the agent may start another execution for this org."""
    if not org_id:
        return True

    key = _key(agent_name, org_id)
    try:
        if get_redis is not None:
            redis = await get_redis()
            if redis is not None:
                current = await redis.get(key)
                if current is not None and int(current) >= MAX_CONCURRENT_EXECUTIONS_PER_AGENT:
                    return False
                await redis.set(key, int(current or 0) + 1, ex=_KEY_TTL_S)
                return True
    except Exception as exc:
        logger.debug("agent_rate_limiter_redis_unavailable", extra={"error": str(exc)})

    # In-process fallback
    current = _inprocess_counts.get((agent_name, org_id), 0)
    if current >= MAX_CONCURRENT_EXECUTIONS_PER_AGENT:
        return False
    _inprocess_counts[(agent_name, org_id)] = current + 1
    return True


async def release_executor_slot(agent_name: str, org_id: Optional[str]) -> None:
    """Release a previously acquired concurrency slot."""
    if not org_id:
        return
    key = _key(agent_name, org_id)
    try:
        if get_redis is not None:
            redis = await get_redis()
            if redis is not None:
                current = await redis.get(key)
                if current is not None:
                    value = max(int(current) - 1, 0)
                    if value == 0:
                        await redis.delete(key)
                    else:
                        await redis.set(key, value, ex=_KEY_TTL_S)
                return
    except Exception:
        pass

    current = _inprocess_counts.get((agent_name, org_id), 0)
    if current <= 1:
        _inprocess_counts.pop((agent_name, org_id), None)
    else:
        _inprocess_counts[(agent_name, org_id)] = current - 1
