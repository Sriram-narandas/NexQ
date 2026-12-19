"""Owner analytics, business/sector creation & ML model retraining REST endpoints."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from app.db import get_db
from app.modules.ml_engine import service
from app.security import require_role

router = APIRouter(prefix="/api/v1/owner", tags=["Owner & ML Retraining"])


class CreateBusinessRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    sector_name: str = Field(..., min_length=2, max_length=64)
    address: str = Field(..., min_length=3, max_length=300)
    lat: float = Field(17.3850, ge=-90.0, le=90.0)
    lng: float = Field(78.4867, ge=-180.0, le=180.0)
    operating_hours: str = Field("09:00 - 20:00", max_length=100)
    service_type: str = Field(..., min_length=2, max_length=120)
    default_service_mins: float = Field(6.0, gt=0.5, le=120.0)
    num_counters: int = Field(2, ge=1, le=10)


@router.get("/dashboard")
async def owner_dashboard(
    user: dict[str, Any] = Depends(require_role("OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.get_owner_dashboard(conn, user["user_id"])


@router.post("/businesses", status_code=201)
async def create_business(
    req: CreateBusinessRequest,
    user: dict[str, Any] = Depends(require_role("OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.create_owner_business(
        conn=conn,
        owner_user_id=user["user_id"],
        name=req.name,
        sector_name=req.sector_name,
        address=req.address,
        lat=req.lat,
        lng=req.lng,
        operating_hours=req.operating_hours,
        service_type=req.service_type,
        default_service_mins=req.default_service_mins,
        num_counters=req.num_counters,
    )


@router.post("/queues/{queue_id}/retrain")
async def retrain_queue(
    queue_id: UUID,
    user: dict[str, Any] = Depends(require_role("OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.retrain_queue_model(conn, queue_id, user["user_id"])
