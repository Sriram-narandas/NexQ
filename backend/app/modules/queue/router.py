"""Virtual Queue & Appointment REST endpoints."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg import AsyncConnection

from app.db import get_db
from app.modules.notifications.hub import notification_hub
from app.modules.queue import service
from app.modules.queue.schemas import BookAppointmentRequest, JoinQueueRequest
from app.security import get_current_user, require_role

router = APIRouter(prefix="/api/v1", tags=["Queue & Appointments"])


@router.post("/queues/{queue_id}/join", status_code=201)
async def join_queue(
    queue_id: UUID,
    req: JoinQueueRequest = JoinQueueRequest(),
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.join_queue(
        conn, user["customer_id"], queue_id, req.is_priority_pass
    )
    await notification_hub.publish_queue_snapshot(queue_id, snapshot)
    return result


@router.get("/tickets/my")
async def my_tickets(
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    tickets = await service.list_my_tickets(conn, user["customer_id"])
    return {"tickets": tickets}


@router.get("/tickets/{ticket_id}")
async def get_ticket(
    ticket_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.get_ticket_detail(conn, ticket_id, user)


@router.post("/tickets/{ticket_id}/leave")
async def leave_ticket(
    ticket_id: str,
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    result, snapshot = await service.leave_ticket(conn, user["customer_id"], ticket_id)
    await notification_hub.publish_queue_snapshot(snapshot["queue_id"], snapshot)
    return result


@router.get("/queues/{queue_id}/slots")
async def queue_slots(
    queue_id: UUID,
    slot_date: date = Query(default_factory=lambda: datetime.now(timezone.utc).date()),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.get_queue_slots(conn, queue_id, slot_date)


@router.post("/appointments", status_code=201)
async def create_appointment(
    req: BookAppointmentRequest,
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.book_appointment(conn, user["customer_id"], req)


@router.get("/appointments/my")
async def my_appointments(
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    appointments = await service.list_my_appointments(conn, user["customer_id"])
    return {"appointments": appointments}


@router.post("/appointments/{appointment_id}/cancel")
async def cancel_appointment(
    appointment_id: UUID,
    user: dict[str, Any] = Depends(require_role("CUSTOMER")),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.cancel_appointment(conn, user["customer_id"], appointment_id)
