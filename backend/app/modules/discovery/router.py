"""Discovery & Dynamic Sectors REST endpoints."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from app.db import get_db
from app.modules.discovery import service
from app.security import require_role

router = APIRouter(prefix="/api/v1", tags=["Discovery & Sectors"])


class CreateSectorRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    default_service_mins: float = Field(6.0, gt=0.5, le=120.0)


@router.get("/sectors")
async def get_sectors(conn: AsyncConnection = Depends(get_db)) -> dict[str, Any]:
    return await service.list_sectors(conn)


@router.post("/sectors", status_code=201)
async def create_sector(
    req: CreateSectorRequest,
    _: dict[str, Any] = Depends(require_role("OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.create_sector(conn, req.name, req.default_service_mins)


@router.get("/discover")
async def discover(
    lat: float = Query(17.3850, ge=-90.0, le=90.0),
    lng: float = Query(78.4867, ge=-180.0, le=180.0),
    radius_km: float = Query(15.0, gt=0.0, le=500.0),
    category: str | None = Query(None),
    open_only: bool = Query(False),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.discover_businesses(conn, lat, lng, radius_km, category, open_only)


@router.get("/businesses/{business_id}")
async def business_detail(
    business_id: UUID,
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.get_business_detail(conn, business_id)
