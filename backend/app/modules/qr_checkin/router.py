"""QR Check-In REST endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from psycopg import AsyncConnection

from app.db import get_db
from app.modules.notifications.hub import notification_hub
from app.modules.qr_checkin import service
from app.modules.qr_checkin.schemas import QRVerifyRequest
from app.security import require_role

router = APIRouter(prefix="/api/v1/qr", tags=["QR Check-In"])


@router.post("/verify")
async def verify_qr(
    req: QRVerifyRequest,
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, queue_id = await service.verify_qr_checkin(conn, req.qr_token, user)
    await notification_hub.publish(
        queue_id,
        "points_awarded",
        {
            "customer_id": result["customer_id"],
            "ticket_id": result["ticket_id"],
            "points_awarded": result["points_awarded"],
            "new_loyalty_points": result["new_loyalty_points"],
            "on_time_streak": result["on_time_streak"],
            "new_badges": result["new_badges"],
        },
    )
    return result
