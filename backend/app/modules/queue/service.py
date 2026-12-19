"""Virtual queueing, Priority Pass ordering, and advance appointment slot locking."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, AsyncCursor

from app.config import get_settings
from app.errors import AppError
from app.ml_predictor import classify_crowd_pin, predict_wait_mins
from app.modules.queue.schemas import BookAppointmentRequest
from app.security import sign_qr_token


async def recalculate_queue_positions(
    cur: AsyncCursor[Any],
    queue_id: UUID | str,
) -> dict[str, Any]:
    """
    Recompute position_in_line and est_wait_mins for all WAITING tickets in queue_id.
    Priority Pass tickets strictly precede standard WAITING tickets and NEVER displace CALLED tickets.
    """
    await cur.execute(
        """
        SELECT queue_id, service_type_code, default_service_mins,
               rolling_avg_service_mins, is_gatekeeper_paused
        FROM queues
        WHERE queue_id = %s;
        """,
        (queue_id,),
    )
    q = await cur.fetchone()
    if q is None:
        raise AppError("NOT_FOUND", "Queue not found.", 404)

    await cur.execute(
        "SELECT COUNT(*)::int AS cnt FROM counters WHERE queue_id = %s AND status = 'ACTIVE';",
        (queue_id,),
    )
    active_counters = int((await cur.fetchone())["cnt"])

    await cur.execute(
        "SELECT COUNT(*)::int AS cnt FROM service_logs_and_feedback WHERE queue_id = %s;",
        (queue_id,),
    )
    completed_logs_count = int((await cur.fetchone())["cnt"])

    await cur.execute(
        """
        SELECT ticket_id, customer_id, is_priority_pass, status::text AS status, counter_id
        FROM queue_tickets
        WHERE queue_id = %s AND status = 'WAITING'
        ORDER BY is_priority_pass DESC, joined_at ASC, seq_number ASC
        FOR UPDATE SKIP LOCKED;
        """,
        (queue_id,),
    )
    waiting_rows = await cur.fetchall()

    now = datetime.now(timezone.utc)
    snapshot_tickets: list[dict[str, Any]] = []

    for pos, row in enumerate(waiting_rows, start=1):
        people_ahead = pos - 1
        est_wait, _ = predict_wait_mins(
            queue_id=queue_id,
            people_ahead=people_ahead,
            active_counters=active_counters,
            service_type_code=int(q["service_type_code"]),
            default_service_mins=float(q["default_service_mins"]),
            rolling_avg_service_mins=float(q["rolling_avg_service_mins"]),
            completed_logs_count=completed_logs_count,
            at_time=now,
        )
        await cur.execute(
            """
            UPDATE queue_tickets
            SET position_in_line = %s, est_wait_mins = %s
            WHERE ticket_id = %s AND status = 'WAITING';
            """,
            (pos, est_wait, row["ticket_id"]),
        )
        snapshot_tickets.append(
            {
                "ticket_id": row["ticket_id"],
                "customer_id": str(row["customer_id"]),
                "position_in_line": pos,
                "est_wait_mins": est_wait,
                "status": "WAITING",
                "is_priority_pass": bool(row["is_priority_pass"]),
                "counter_id": row["counter_id"],
            }
        )

    waiting_count = len(waiting_rows)
    await cur.execute(
        "UPDATE queues SET waiting_count = %s WHERE queue_id = %s;",
        (waiting_count, queue_id),
    )

    queue_est_wait, _ = predict_wait_mins(
        queue_id=queue_id,
        people_ahead=waiting_count,
        active_counters=active_counters,
        service_type_code=int(q["service_type_code"]),
        default_service_mins=float(q["default_service_mins"]),
        rolling_avg_service_mins=float(q["rolling_avg_service_mins"]),
        completed_logs_count=completed_logs_count,
        at_time=now,
    )
    return {
        "queue_id": str(queue_id),
        "waiting_count": waiting_count,
        "active_counters": active_counters,
        "is_gatekeeper_paused": bool(q["is_gatekeeper_paused"]),
        "est_wait_mins": queue_est_wait,
        "crowd_pin": classify_crowd_pin(waiting_count, queue_est_wait),
        "tickets": snapshot_tickets,
    }


async def join_queue(
    conn: AsyncConnection,
    customer_id: UUID,
    queue_id: UUID,
    is_priority_pass: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.QR_EXPIRY_MINUTES)

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT queue_id, queue_number, business_id, service_type, service_type_code,
                   default_service_mins, rolling_avg_service_mins, is_gatekeeper_paused, ticket_seq
            FROM queues
            WHERE queue_id = %s
            FOR UPDATE;
            """,
            (queue_id,),
        )
        queue_row = await cur.fetchone()
        if queue_row is None:
            raise AppError("NOT_FOUND", "Queue not found.", 404)

        if queue_row["is_gatekeeper_paused"]:
            raise AppError(
                "QUEUE_GATEKEEPER_PAUSED",
                "This queue is temporarily paused by the Queue Gatekeeper. Please book an advance slot or retry shortly.",
                409,
            )

        await cur.execute(
            """
            SELECT ticket_id FROM queue_tickets
            WHERE queue_id = %s AND customer_id = %s AND status IN ('WAITING', 'CALLED');
            """,
            (queue_id, customer_id),
        )
        if await cur.fetchone() is not None:
            raise AppError(
                "ALREADY_IN_QUEUE",
                "You already hold an active ticket in this queue.",
                409,
            )

        await cur.execute(
            """
            UPDATE queues
            SET ticket_seq = ticket_seq + 1
            WHERE queue_id = %s
            RETURNING ticket_seq, queue_number;
            """,
            (queue_id,),
        )
        seq_row = await cur.fetchone()
        seq_num = int(seq_row["ticket_seq"])
        ticket_id = f"NQ-{seq_row['queue_number']}-{seq_num}"

        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM counters WHERE queue_id = %s AND status = 'ACTIVE';",
            (queue_id,),
        )
        active_counters = max(int((await cur.fetchone())["cnt"]), 1)

        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM queue_tickets
            WHERE queue_id = %s AND status = 'WAITING'
              AND (%s = FALSE OR is_priority_pass = TRUE);
            """,
            (queue_id, is_priority_pass),
        )
        people_ahead_join = int((await cur.fetchone())["cnt"])

        await cur.execute(
            """
            INSERT INTO queue_tickets (
                ticket_id, queue_id, customer_id, seq_number, is_priority_pass,
                position_in_line, est_wait_mins, status,
                people_ahead_at_join, active_counters_at_join, rolling_avg_at_join, joined_at
            )
            VALUES (%s, %s, %s, %s, %s, 1, 0.0, 'WAITING', %s, %s, %s, %s);
            """,
            (
                ticket_id,
                queue_id,
                customer_id,
                seq_num,
                is_priority_pass,
                people_ahead_join,
                active_counters,
                float(queue_row["rolling_avg_service_mins"]),
                now,
            ),
        )

        snapshot = await recalculate_queue_positions(cur, queue_id)

        qr_token, nonce = sign_qr_token(ticket_id, queue_id, expires_at, settings.SECRET_KEY)
        await cur.execute(
            """
            INSERT INTO qr_checkin_passes (
                qr_token, ticket_id, queue_id, customer_id, nonce, expires_at, is_used
            )
            VALUES (%s, %s, %s, %s, %s, %s, FALSE)
            RETURNING pass_id, qr_token, expires_at, is_used;
            """,
            (qr_token, ticket_id, queue_id, customer_id, nonce, expires_at),
        )
        qr_row = await cur.fetchone()

        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.seq_number,
                   qt.is_priority_pass, qt.position_in_line, qt.est_wait_mins,
                   qt.status::text AS status, qt.arrived_verified, qt.joined_at,
                   q.service_type, q.queue_number, b.business_id, b.name AS business_name
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            JOIN businesses b ON b.business_id = q.business_id
            WHERE qt.ticket_id = %s;
            """,
            (ticket_id,),
        )
        ticket_row = await cur.fetchone()

    await conn.commit()
    return {
        "ticket": _serialize_ticket(ticket_row),
        "qr_pass": {
            "pass_id": str(qr_row["pass_id"]),
            "qr_token": qr_row["qr_token"],
            "expires_at": qr_row["expires_at"].isoformat(),
            "is_used": bool(qr_row["is_used"]),
        },
    }, snapshot


async def list_my_tickets(conn: AsyncConnection, customer_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.counter_id,
                   qt.seq_number, qt.is_priority_pass, qt.position_in_line,
                   qt.est_wait_mins, qt.status::text AS status, qt.arrived_verified,
                   qt.joined_at, qt.called_at, qt.completed_at,
                   q.service_type, q.queue_number, q.is_gatekeeper_paused,
                   b.business_id, b.name AS business_name, b.category::text AS category,
                   c.label AS counter_label,
                   qr.pass_id, qr.qr_token, qr.expires_at AS qr_expires_at, qr.is_used AS qr_is_used,
                   sl.star_rating AS submitted_rating
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            JOIN businesses b ON b.business_id = q.business_id
            LEFT JOIN counters c ON c.counter_id = qt.counter_id
            LEFT JOIN qr_checkin_passes qr ON qr.ticket_id = qt.ticket_id
            LEFT JOIN service_logs_and_feedback sl ON sl.ticket_id = qt.ticket_id
            WHERE qt.customer_id = %s
            ORDER BY qt.joined_at DESC
            LIMIT 25;
            """,
            (customer_id,),
        )
        rows = await cur.fetchall()

    result = []
    for r in rows:
        item = _serialize_ticket(r)
        item["counter_label"] = r["counter_label"]
        item["category"] = r["category"]
        item["is_gatekeeper_paused"] = bool(r["is_gatekeeper_paused"])
        item["submitted_rating"] = r["submitted_rating"]
        item["qr_pass"] = (
            {
                "pass_id": str(r["pass_id"]),
                "qr_token": r["qr_token"],
                "expires_at": r["qr_expires_at"].isoformat(),
                "is_used": bool(r["qr_is_used"]),
            }
            if r["qr_token"]
            else None
        )
        result.append(item)
    return result


async def get_ticket_detail(
    conn: AsyncConnection,
    ticket_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.counter_id,
                   qt.seq_number, qt.is_priority_pass, qt.position_in_line,
                   qt.est_wait_mins, qt.status::text AS status, qt.arrived_verified,
                   qt.joined_at, qt.called_at, qt.completed_at,
                   q.service_type, q.queue_number, b.business_id, b.name AS business_name,
                   c.label AS counter_label,
                   qr.pass_id, qr.qr_token, qr.expires_at AS qr_expires_at, qr.is_used AS qr_is_used
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            JOIN businesses b ON b.business_id = q.business_id
            LEFT JOIN counters c ON c.counter_id = qt.counter_id
            LEFT JOIN qr_checkin_passes qr ON qr.ticket_id = qt.ticket_id
            WHERE qt.ticket_id = %s;
            """,
            (ticket_id,),
        )
        row = await cur.fetchone()

    if row is None:
        raise AppError("NOT_FOUND", "Ticket not found.", 404)
    if user["role"] == "CUSTOMER" and row["customer_id"] != user["customer_id"]:
        raise AppError("FORBIDDEN", "You do not own this ticket.", 403)

    return {
        "ticket": _serialize_ticket(row),
        "qr_pass": (
            {
                "pass_id": str(row["pass_id"]),
                "qr_token": row["qr_token"],
                "expires_at": row["qr_expires_at"].isoformat(),
                "is_used": bool(row["qr_is_used"]),
            }
            if row["qr_token"]
            else None
        ),
    }


async def leave_ticket(
    conn: AsyncConnection,
    customer_id: UUID,
    ticket_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT ticket_id, queue_id, customer_id, status::text AS status
            FROM queue_tickets
            WHERE ticket_id = %s
            FOR UPDATE;
            """,
            (ticket_id,),
        )
        row = await cur.fetchone()
        if row is None:
            raise AppError("NOT_FOUND", "Ticket not found.", 404)
        if row["customer_id"] != customer_id:
            raise AppError("FORBIDDEN", "You do not own this ticket.", 403)
        if row["status"] != "WAITING":
            raise AppError(
                "TICKET_NOT_WAITING",
                f"Cannot leave a ticket with status {row['status']}.",
                409,
            )

        await cur.execute(
            """
            UPDATE queue_tickets
            SET status = 'CANCELLED', completed_at = NOW(), position_in_line = 0
            WHERE ticket_id = %s;
            """,
            (ticket_id,),
        )
        snapshot = await recalculate_queue_positions(cur, row["queue_id"])

        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.seq_number,
                   qt.is_priority_pass, qt.position_in_line, qt.est_wait_mins,
                   qt.status::text AS status, qt.arrived_verified, qt.joined_at,
                   qt.completed_at, q.service_type, q.queue_number,
                   b.business_id, b.name AS business_name
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            JOIN businesses b ON b.business_id = q.business_id
            WHERE qt.ticket_id = %s;
            """,
            (ticket_id,),
        )
        updated = await cur.fetchone()

    await conn.commit()
    return {"ticket": _serialize_ticket(updated)}, snapshot


async def get_queue_slots(
    conn: AsyncConnection,
    queue_id: UUID,
    slot_date: date,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT queue_id, morning_slot_capacity, afternoon_slot_capacity
            FROM queues
            WHERE queue_id = %s;
            """,
            (queue_id,),
        )
        q = await cur.fetchone()
        if q is None:
            raise AppError("NOT_FOUND", "Queue not found.", 404)

        await cur.execute(
            """
            SELECT slot_period::text AS slot_period, COUNT(*)::int AS booked
            FROM appointments
            WHERE queue_id = %s AND slot_date = %s AND status != 'CANCELLED'
            GROUP BY slot_period;
            """,
            (queue_id, slot_date),
        )
        counts = {r["slot_period"]: int(r["booked"]) for r in await cur.fetchall()}

    morning_cap = int(q["morning_slot_capacity"])
    afternoon_cap = int(q["afternoon_slot_capacity"])
    morning_booked = counts.get("MORNING", 0)
    afternoon_booked = counts.get("AFTERNOON", 0)
    return {
        "queue_id": str(queue_id),
        "slot_date": slot_date.isoformat(),
        "slots": {
            "MORNING": {
                "capacity": morning_cap,
                "booked": morning_booked,
                "remaining": max(morning_cap - morning_booked, 0),
            },
            "AFTERNOON": {
                "capacity": afternoon_cap,
                "booked": afternoon_booked,
                "remaining": max(afternoon_cap - afternoon_booked, 0),
            },
        },
    }


async def book_appointment(
    conn: AsyncConnection,
    customer_id: UUID,
    req: BookAppointmentRequest,
) -> dict[str, Any]:
    settings = get_settings()
    if req.slot_date < datetime.now(timezone.utc).date():
        raise AppError("VALIDATION_ERROR", "Cannot book an appointment in the past.", 422)

    slot_clock = time(9, 30) if req.slot_period == "MORNING" else time(14, 30)
    slot_time = datetime.combine(req.slot_date, slot_clock, tzinfo=timezone.utc)
    expires_at = datetime.combine(req.slot_date, time(23, 59), tzinfo=timezone.utc)

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT q.queue_id, q.business_id, q.service_type,
                   q.morning_slot_capacity, q.afternoon_slot_capacity,
                   b.name AS business_name
            FROM queues q
            JOIN businesses b ON b.business_id = q.business_id
            WHERE q.queue_id = %s
            FOR UPDATE OF q;
            """,
            (req.queue_id,),
        )
        q = await cur.fetchone()
        if q is None:
            raise AppError("NOT_FOUND", "Queue not found.", 404)

        capacity = (
            int(q["morning_slot_capacity"])
            if req.slot_period == "MORNING"
            else int(q["afternoon_slot_capacity"])
        )
        await cur.execute(
            """
            SELECT COUNT(*)::int AS booked
            FROM appointments
            WHERE queue_id = %s AND slot_date = %s
              AND slot_period = %s::slot_period AND status != 'CANCELLED';
            """,
            (req.queue_id, req.slot_date, req.slot_period),
        )
        booked = int((await cur.fetchone())["booked"])
        if booked >= capacity:
            raise AppError(
                "SLOT_FULL",
                f"The {req.slot_period} slot on {req.slot_date.isoformat()} is full.",
                409,
            )

        await cur.execute(
            """
            INSERT INTO appointments (
                customer_id, business_id, queue_id, slot_date,
                slot_period, slot_time, is_priority_pass, status
            )
            VALUES (%s, %s, %s, %s, %s::slot_period, %s, %s, 'BOOKED')
            RETURNING appointment_id, customer_id, business_id, queue_id,
                      slot_date, slot_period::text AS slot_period, slot_time,
                      is_priority_pass, status::text AS status, created_at;
            """,
            (
                customer_id,
                q["business_id"],
                req.queue_id,
                req.slot_date,
                req.slot_period,
                slot_time,
                req.is_priority_pass,
            ),
        )
        appt = await cur.fetchone()

        subject_id = f"APPT-{appt['appointment_id']}"
        qr_token, nonce = sign_qr_token(subject_id, req.queue_id, expires_at, settings.SECRET_KEY)
        await cur.execute(
            """
            INSERT INTO qr_checkin_passes (
                qr_token, appointment_id, queue_id, customer_id, nonce, expires_at, is_used
            )
            VALUES (%s, %s, %s, %s, %s, %s, FALSE)
            RETURNING pass_id, qr_token, expires_at, is_used;
            """,
            (qr_token, appt["appointment_id"], req.queue_id, customer_id, nonce, expires_at),
        )
        qr_row = await cur.fetchone()

    await conn.commit()
    return {
        "appointment": {
            "appointment_id": str(appt["appointment_id"]),
            "customer_id": str(appt["customer_id"]),
            "business_id": str(appt["business_id"]),
            "business_name": q["business_name"],
            "queue_id": str(appt["queue_id"]),
            "service_type": q["service_type"],
            "slot_date": appt["slot_date"].isoformat(),
            "slot_period": appt["slot_period"],
            "slot_time": appt["slot_time"].isoformat(),
            "is_priority_pass": bool(appt["is_priority_pass"]),
            "status": appt["status"],
            "created_at": appt["created_at"].isoformat(),
        },
        "qr_pass": {
            "pass_id": str(qr_row["pass_id"]),
            "qr_token": qr_row["qr_token"],
            "expires_at": qr_row["expires_at"].isoformat(),
            "is_used": bool(qr_row["is_used"]),
        },
    }


async def list_my_appointments(conn: AsyncConnection, customer_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT a.appointment_id, a.customer_id, a.business_id, a.queue_id,
                   a.slot_date, a.slot_period::text AS slot_period, a.slot_time,
                   a.is_priority_pass, a.status::text AS status, a.created_at,
                   b.name AS business_name, q.service_type,
                   qr.pass_id, qr.qr_token, qr.expires_at AS qr_expires_at, qr.is_used AS qr_is_used
            FROM appointments a
            JOIN businesses b ON b.business_id = a.business_id
            JOIN queues q ON q.queue_id = a.queue_id
            LEFT JOIN qr_checkin_passes qr ON qr.appointment_id = a.appointment_id
            WHERE a.customer_id = %s
            ORDER BY a.slot_date DESC, a.created_at DESC
            LIMIT 25;
            """,
            (customer_id,),
        )
        rows = await cur.fetchall()

    return [
        {
            "appointment_id": str(r["appointment_id"]),
            "business_id": str(r["business_id"]),
            "business_name": r["business_name"],
            "queue_id": str(r["queue_id"]),
            "service_type": r["service_type"],
            "slot_date": r["slot_date"].isoformat(),
            "slot_period": r["slot_period"],
            "slot_time": r["slot_time"].isoformat(),
            "is_priority_pass": bool(r["is_priority_pass"]),
            "status": r["status"],
            "qr_pass": (
                {
                    "pass_id": str(r["pass_id"]),
                    "qr_token": r["qr_token"],
                    "expires_at": r["qr_expires_at"].isoformat(),
                    "is_used": bool(r["qr_is_used"]),
                }
                if r["qr_token"]
                else None
            ),
        }
        for r in rows
    ]


async def cancel_appointment(
    conn: AsyncConnection,
    customer_id: UUID,
    appointment_id: UUID,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT appointment_id, customer_id, status::text AS status
            FROM appointments
            WHERE appointment_id = %s
            FOR UPDATE;
            """,
            (appointment_id,),
        )
        row = await cur.fetchone()
        if row is None:
            raise AppError("NOT_FOUND", "Appointment not found.", 404)
        if row["customer_id"] != customer_id:
            raise AppError("FORBIDDEN", "You do not own this appointment.", 403)
        if row["status"] != "BOOKED":
            raise AppError("APPOINTMENT_NOT_BOOKED", f"Cannot cancel appointment with status {row['status']}.", 409)

        await cur.execute(
            """
            UPDATE appointments
            SET status = 'CANCELLED'
            WHERE appointment_id = %s
            RETURNING appointment_id, status::text AS status;
            """,
            (appointment_id,),
        )
        updated = await cur.fetchone()
    await conn.commit()
    return {
        "appointment": {
            "appointment_id": str(updated["appointment_id"]),
            "status": updated["status"],
        }
    }


def _serialize_ticket(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "ticket_id": row["ticket_id"],
        "queue_id": str(row["queue_id"]),
        "queue_number": int(row["queue_number"]),
        "business_id": str(row["business_id"]),
        "business_name": row["business_name"],
        "service_type": row["service_type"],
        "customer_id": str(row["customer_id"]),
        "counter_id": row.get("counter_id"),
        "seq_number": int(row["seq_number"]),
        "is_priority_pass": bool(row["is_priority_pass"]),
        "position_in_line": int(row["position_in_line"]),
        "est_wait_mins": float(row["est_wait_mins"]),
        "status": row["status"],
        "arrived_verified": bool(row["arrived_verified"]),
        "joined_at": row["joined_at"].isoformat(),
        "called_at": row["called_at"].isoformat() if row.get("called_at") else None,
        "completed_at": row["completed_at"].isoformat() if row.get("completed_at") else None,
    }
