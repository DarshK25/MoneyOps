from fastapi import APIRouter, Query
from app.services.market_intelligence_service import get_market_intelligence_payload

# Mounted by app/main.py under the shared "/api/v1" prefix, so the effective
# path is "/api/v1/market/intelligence" (never "/api/v1/api/v1/...").
router = APIRouter(prefix="/market", tags=["market"])

@router.get("/intelligence")
async def get_market_intelligence(
    org_uuid: str = Query(...),
    business_id: int = Query(default=1),
    user_id: str = Query(default=""),
    force_refresh: bool = Query(default=False),
):
    return await get_market_intelligence_payload(
        org_uuid=org_uuid,
        business_id=business_id,
        user_id=user_id,
        force_refresh=force_refresh,
    )
