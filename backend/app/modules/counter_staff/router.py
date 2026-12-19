"""Multi-counter Staff & Gatekeeper REST endpoints."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg import AsyncConnection

from app.db import get_db
from app.modules.counter_staff import service
from app.modules.counter_staff.schemas import (
    CounterStatusRequest,
    GatekeeperToggleRequest,
    TicketActionRequest,
)
from app.modules.notifications.hub import notification_hub
from app.security import require_role

router = APIRouter(prefix="/api/v1/staff", tags=["Counter & Staff"])


@router.get("/workspace")
async def staff_workspace(
    business_id: UUID | None = Query(None),
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.get_staff_workspace(conn, user, business_id)


@router.patch("/counters/{counter_id}/status")
async def update_counter_status(
    counter_id: int,
    req: CounterStatusRequest,
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.update_counter_status(conn, counter_id, req.status, user)
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result


@router.post("/counters/{counter_id}/call-next")
async def call_next(
    counter_id: int,
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.call_next_ticket(conn, counter_id, user)
    await notification_hub.publish(
        snapshot["queue_id"],
        "ticket_called",
        {
            "ticket_id": result["ticket"]["ticket_id"],
            "customer_id": result["ticket"]["customer_id"],
            "counter_id": result["counter"]["counter_id"],
            "counter_label": result["counter"]["label"],
        },
    )
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result


@router.post("/counters/{counter_id}/complete")
async def complete_ticket(
    counter_id: int,
    req: TicketActionRequest = TicketActionRequest(),
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.complete_ticket(conn, counter_id, user, req.ticket_id)
    await notification_hub.publish(
        snapshot["queue_id"],
        "ticket_completed",
        {
            "ticket_id": result["ticket"]["ticket_id"],
            "customer_id": result["ticket"]["customer_id"],
            "business_id": result["ticket"]["business_id"],
            "prompt_feedback": True,
        },
    )
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result


@router.post("/counters/{counter_id}/no-show")
async def mark_no_show(
    counter_id: int,
    req: TicketActionRequest = TicketActionRequest(),
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.mark_no_show(conn, counter_id, user, req.ticket_id)
    await notification_hub.publish(
        snapshot["queue_id"],
        "ticket_no_show",
        {
            "ticket_id": result["ticket"]["ticket_id"],
            "customer_id": result["ticket"]["customer_id"],
        },
    )
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result


@router.patch("/queues/{queue_id}/gatekeeper")
async def toggle_gatekeeper(
    queue_id: UUID,
    req: GatekeeperToggleRequest,
    user: dict[str, Any] = Depends(require_role("STAFF", "OWNER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.toggle_gatekeeper(conn, queue_id, req.is_paused, user)
    await notification_hub.publish(
        queue_id,
        "gatekeeper_toggled",
        {"is_gatekeeper_paused": req.is_paused},
    )
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result
