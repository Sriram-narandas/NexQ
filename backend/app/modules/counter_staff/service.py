"""Multi-counter staff controls with FOR UPDATE SKIP LOCKED and EWMA updates."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, AsyncCursor

from app.errors import AppError
from app.modules.queue.service import recalculate_queue_positions


async def _resolve_accessible_business(
    cur: AsyncCursor[Any],
    user: dict[str, Any],
    requested_business_id: UUID | None = None,
) -> dict[str, Any]:
    if user["role"] == "STAFF":
        biz_id = user.get("staff_business_id")
        if biz_id is None:
            raise AppError("FORBIDDEN", "Staff account is not linked to any business.", 403)
        if requested_business_id and requested_business_id != biz_id:
            raise AppError("FORBIDDEN", "Staff can only access their assigned business.", 403)
        await cur.execute(
            "SELECT business_id, owner_id, name, category::text AS category, reputation_score, total_ratings FROM businesses WHERE business_id = %s;",
            (biz_id,),
        )
        biz = await cur.fetchone()
    else:
        if requested_business_id:
            await cur.execute(
                "SELECT business_id, owner_id, name, category::text AS category, reputation_score, total_ratings FROM businesses WHERE business_id = %s;",
                (requested_business_id,),
            )
            biz = await cur.fetchone()
            if biz is None:
                raise AppError("NOT_FOUND", "Business not found.", 404)
            if biz["owner_id"] != user["user_id"]:
                raise AppError("FORBIDDEN", "You do not own this business.", 403)
        else:
            await cur.execute(
                "SELECT business_id, owner_id, name, category::text AS category, reputation_score, total_ratings FROM businesses WHERE owner_id = %s ORDER BY created_at ASC LIMIT 1;",
                (user["user_id"],),
            )
            biz = await cur.fetchone()

    if biz is None:
        raise AppError("NOT_FOUND", "No business found for this account.", 404)
    return dict(biz)


async def _assert_business_permission(
    cur: AsyncCursor[Any],
    user: dict[str, Any],
    business_id: UUID,
    owner_id: UUID,
) -> None:
    if user["role"] == "STAFF" and user.get("staff_business_id") != business_id:
        raise AppError("FORBIDDEN", "Staff cannot operate counters of another business.", 403)
    if user["role"] == "OWNER" and owner_id != user["user_id"]:
        raise AppError("FORBIDDEN", "Owner cannot operate counters of another business.", 403)


async def get_staff_workspace(
    conn: AsyncConnection,
    user: dict[str, Any],
    business_id: UUID | None = None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        biz = await _resolve_accessible_business(cur, user, business_id)
        bid = biz["business_id"]

        await cur.execute(
            """
            SELECT q.queue_id, q.queue_number, q.service_type, q.service_type_code,
                   q.default_service_mins, q.rolling_avg_service_mins,
                   q.is_gatekeeper_paused, q.waiting_count
            FROM queues q
            WHERE q.business_id = %s
            ORDER BY q.queue_number ASC;
            """,
            (bid,),
        )
        queues = await cur.fetchall()

        await cur.execute(
            """
            SELECT c.counter_id, c.queue_id, c.counter_number, c.label,
                   c.staff_id, c.status::text AS status, c.current_ticket_id,
                   qt.customer_id AS current_customer_id,
                   u.name AS current_customer_name,
                   qt.arrived_verified AS current_arrived_verified,
                   qt.is_priority_pass AS current_is_priority_pass
            FROM counters c
            LEFT JOIN queue_tickets qt ON qt.ticket_id = c.current_ticket_id
            LEFT JOIN customer_profiles cp ON cp.customer_id = qt.customer_id
            LEFT JOIN users u ON u.user_id = cp.user_id
            WHERE c.business_id = %s
            ORDER BY c.counter_number ASC;
            """,
            (bid,),
        )
        counters = await cur.fetchall()

        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.counter_id,
                   qt.is_priority_pass, qt.position_in_line, qt.est_wait_mins,
                   qt.status::text AS status, qt.arrived_verified, qt.joined_at, qt.called_at,
                   u.name AS customer_name, q.service_type
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            JOIN customer_profiles cp ON cp.customer_id = qt.customer_id
            JOIN users u ON u.user_id = cp.user_id
            WHERE q.business_id = %s AND qt.status IN ('WAITING', 'CALLED')
            ORDER BY qt.status DESC, qt.is_priority_pass DESC, qt.joined_at ASC, qt.seq_number ASC;
            """,
            (bid,),
        )
        active_tickets = await cur.fetchall()

    waiting_tickets = [
        {
            "ticket_id": t["ticket_id"],
            "queue_id": str(t["queue_id"]),
            "service_type": t["service_type"],
            "customer_id": str(t["customer_id"]),
            "customer_name": t["customer_name"],
            "is_priority_pass": bool(t["is_priority_pass"]),
            "position_in_line": int(t["position_in_line"]),
            "est_wait_mins": float(t["est_wait_mins"]),
            "arrived_verified": bool(t["arrived_verified"]),
            "joined_at": t["joined_at"].isoformat(),
        }
        for t in active_tickets
        if t["status"] == "WAITING"
    ]
    called_tickets = [
        {
            "ticket_id": t["ticket_id"],
            "queue_id": str(t["queue_id"]),
            "service_type": t["service_type"],
            "counter_id": t["counter_id"],
            "customer_id": str(t["customer_id"]),
            "customer_name": t["customer_name"],
            "is_priority_pass": bool(t["is_priority_pass"]),
            "arrived_verified": bool(t["arrived_verified"]),
            "called_at": t["called_at"].isoformat() if t["called_at"] else None,
        }
        for t in active_tickets
        if t["status"] == "CALLED"
    ]

    return {
        "business": {
            "business_id": str(biz["business_id"]),
            "name": biz["name"],
            "category": biz["category"],
            "reputation_score": float(biz["reputation_score"]),
            "total_ratings": int(biz["total_ratings"]),
        },
        "queues": [
            {
                "queue_id": str(q["queue_id"]),
                "queue_number": int(q["queue_number"]),
                "service_type": q["service_type"],
                "is_gatekeeper_paused": bool(q["is_gatekeeper_paused"]),
                "waiting_count": int(q["waiting_count"]),
                "rolling_avg_service_mins": round(float(q["rolling_avg_service_mins"]), 2),
            }
            for q in queues
        ],
        "counters": [
            {
                "counter_id": c["counter_id"],
                "queue_id": str(c["queue_id"]),
                "counter_number": int(c["counter_number"]),
                "label": c["label"],
                "status": c["status"],
                "current_ticket_id": c["current_ticket_id"],
                "current_customer_name": c["current_customer_name"],
                "current_arrived_verified": bool(c["current_arrived_verified"]) if c["current_ticket_id"] else False,
                "current_is_priority_pass": bool(c["current_is_priority_pass"]) if c["current_ticket_id"] else False,
            }
            for c in counters
        ],
        "waiting_tickets": waiting_tickets,
        "called_tickets": called_tickets,
    }


async def update_counter_status(
    conn: AsyncConnection,
    counter_id: int,
    new_status: str,
    user: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT c.counter_id, c.business_id, c.queue_id, c.counter_number,
                   c.label, c.status::text AS status, c.current_ticket_id, b.owner_id
            FROM counters c
            JOIN businesses b ON b.business_id = c.business_id
            WHERE c.counter_id = %s
            FOR UPDATE OF c;
            """,
            (counter_id,),
        )
        c = await cur.fetchone()
        if c is None:
            raise AppError("NOT_FOUND", "Counter not found.", 404)
        await _assert_business_permission(cur, user, c["business_id"], c["owner_id"])

        staff_id = user.get("staff_id") if new_status == "ACTIVE" else None
        await cur.execute(
            """
            UPDATE counters
            SET status = %s::counter_status,
                staff_id = COALESCE(%s, staff_id),
                updated_at = NOW()
            WHERE counter_id = %s
            RETURNING counter_id, queue_id, counter_number, label, status::text AS status, current_ticket_id;
            """,
            (new_status, staff_id, counter_id),
        )
        updated = await cur.fetchone()
        snapshot = await recalculate_queue_positions(cur, c["queue_id"])

    await conn.commit()
    return (
        {
            "counter": {
                "counter_id": updated["counter_id"],
                "queue_id": str(updated["queue_id"]),
                "counter_number": int(updated["counter_number"]),
                "label": updated["label"],
                "status": updated["status"],
                "current_ticket_id": updated["current_ticket_id"],
            }
        },
        snapshot,
    )


async def call_next_ticket(
    conn: AsyncConnection,
    counter_id: int,
    user: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    now = datetime.now(timezone.utc)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT c.counter_id, c.business_id, c.queue_id, c.counter_number,
                   c.label, c.status::text AS status, c.current_ticket_id, b.owner_id
            FROM counters c
            JOIN businesses b ON b.business_id = c.business_id
            WHERE c.counter_id = %s
            FOR UPDATE OF c;
            """,
            (counter_id,),
        )
        c = await cur.fetchone()
        if c is None:
            raise AppError("NOT_FOUND", "Counter not found.", 404)
        await _assert_business_permission(cur, user, c["business_id"], c["owner_id"])

        if c["status"] == "CLOSED":
            raise AppError("COUNTER_CLOSED", "Cannot call next while counter is CLOSED.", 409)
        if c["current_ticket_id"] is not None:
            raise AppError(
                "COUNTER_BUSY",
                f"Counter already serving {c['current_ticket_id']}. Complete or mark No-Show first.",
                409,
            )

        # Concurrency-safe FOR UPDATE SKIP LOCKED selection
        await cur.execute(
            """
            SELECT ticket_id, customer_id, is_priority_pass
            FROM queue_tickets
            WHERE queue_id = %s AND status = 'WAITING'
            ORDER BY is_priority_pass DESC, joined_at ASC, seq_number ASC
            LIMIT 1
            FOR UPDATE SKIP LOCKED;
            """,
            (c["queue_id"],),
        )
        ticket = await cur.fetchone()
        if ticket is None:
            raise AppError("NO_WAITING_TICKETS", "No waiting tickets available in this queue.", 404)

        await cur.execute(
            """
            UPDATE queue_tickets
            SET status = 'CALLED', counter_id = %s, called_at = %s, position_in_line = 0
            WHERE ticket_id = %s
            RETURNING ticket_id, queue_id, customer_id, counter_id, is_priority_pass,
                      position_in_line, est_wait_mins, status::text AS status, arrived_verified, joined_at, called_at;
            """,
            (counter_id, now, ticket["ticket_id"]),
        )
        called_ticket = await cur.fetchone()

        await cur.execute(
            """
            UPDATE counters
            SET current_ticket_id = %s, status = 'ACTIVE',
                staff_id = COALESCE(%s, staff_id), updated_at = NOW()
            WHERE counter_id = %s
            RETURNING counter_id, queue_id, counter_number, label, status::text AS status, current_ticket_id;
            """,
            (ticket["ticket_id"], user.get("staff_id"), counter_id),
        )
        updated_counter = await cur.fetchone()

        snapshot = await recalculate_queue_positions(cur, c["queue_id"])

    await conn.commit()
    return (
        {
            "counter": {
                "counter_id": updated_counter["counter_id"],
                "queue_id": str(updated_counter["queue_id"]),
                "counter_number": int(updated_counter["counter_number"]),
                "label": updated_counter["label"],
                "status": updated_counter["status"],
                "current_ticket_id": updated_counter["current_ticket_id"],
            },
            "ticket": {
                "ticket_id": called_ticket["ticket_id"],
                "queue_id": str(called_ticket["queue_id"]),
                "customer_id": str(called_ticket["customer_id"]),
                "counter_id": called_ticket["counter_id"],
                "counter_label": updated_counter["label"],
                "is_priority_pass": bool(called_ticket["is_priority_pass"]),
                "status": called_ticket["status"],
                "arrived_verified": bool(called_ticket["arrived_verified"]),
                "called_at": called_ticket["called_at"].isoformat(),
            },
        },
        snapshot,
    )


async def complete_ticket(
    conn: AsyncConnection,
    counter_id: int,
    user: dict[str, Any],
    ticket_id_override: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    now = datetime.now(timezone.utc)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT c.counter_id, c.business_id, c.queue_id, c.label,
                   c.current_ticket_id, b.owner_id
            FROM counters c
            JOIN businesses b ON b.business_id = c.business_id
            WHERE c.counter_id = %s
            FOR UPDATE OF c;
            """,
            (counter_id,),
        )
        c = await cur.fetchone()
        if c is None:
            raise AppError("NOT_FOUND", "Counter not found.", 404)
        await _assert_business_permission(cur, user, c["business_id"], c["owner_id"])

        target_ticket_id = ticket_id_override or c["current_ticket_id"]
        if not target_ticket_id:
            raise AppError("NO_ACTIVE_TICKET", "Counter has no active ticket to complete.", 409)

        await cur.execute(
            """
            SELECT ticket_id, queue_id, customer_id, status::text AS status,
                   joined_at, called_at, people_ahead_at_join,
                   active_counters_at_join, rolling_avg_at_join
            FROM queue_tickets
            WHERE ticket_id = %s
            FOR UPDATE;
            """,
            (target_ticket_id,),
        )
        t = await cur.fetchone()
        if t is None:
            raise AppError("NOT_FOUND", "Ticket not found.", 404)
        if t["status"] != "CALLED":
            raise AppError("TICKET_NOT_CALLED", f"Ticket {target_ticket_id} is {t['status']}, expected CALLED.", 409)

        called_at = t["called_at"] or now
        actual_wait_mins = max(0.0, (called_at - t["joined_at"]).total_seconds() / 60.0)
        actual_service_mins = max(0.2, (now - called_at).total_seconds() / 60.0)

        await cur.execute(
            """
            UPDATE queue_tickets
            SET status = 'COMPLETED', completed_at = %s, position_in_line = 0
            WHERE ticket_id = %s;
            """,
            (now, target_ticket_id),
        )
        if c["current_ticket_id"] == target_ticket_id:
            await cur.execute(
                "UPDATE counters SET current_ticket_id = NULL, updated_at = NOW() WHERE counter_id = %s;",
                (counter_id,),
            )

        await cur.execute(
            """
            SELECT service_type_code, rolling_avg_service_mins
            FROM queues
            WHERE queue_id = %s
            FOR UPDATE;
            """,
            (t["queue_id"],),
        )
        q_row = await cur.fetchone()
        old_s_roll = float(q_row["rolling_avg_service_mins"])
        # EWMA update: S_roll = 0.85 * S_roll + 0.15 * S_actual
        new_s_roll = round(0.85 * old_s_roll + 0.15 * actual_service_mins, 4)
        await cur.execute(
            "UPDATE queues SET rolling_avg_service_mins = %s WHERE queue_id = %s;",
            (new_s_roll, t["queue_id"]),
        )

        # Record completed log for future local ML retraining
        await cur.execute(
            """
            INSERT INTO service_logs_and_feedback (
                queue_id, ticket_id, customer_id, business_id,
                actual_wait_mins, actual_service_mins,
                people_ahead_at_join, active_counters_at_join,
                service_type_code, hour_of_day, day_of_week,
                rolling_avg_service_mins
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING log_id;
            """,
            (
                t["queue_id"],
                target_ticket_id,
                t["customer_id"],
                c["business_id"],
                round(actual_wait_mins, 2),
                round(actual_service_mins, 2),
                int(t["people_ahead_at_join"]),
                int(t["active_counters_at_join"]),
                int(q_row["service_type_code"]),
                t["joined_at"].hour,
                t["joined_at"].weekday(),
                round(float(t["rolling_avg_at_join"]), 3),
            ),
        )
        log_row = await cur.fetchone()

        snapshot = await recalculate_queue_positions(cur, t["queue_id"])

    await conn.commit()
    return (
        {
            "counter": {
                "counter_id": counter_id,
                "current_ticket_id": None,
            },
            "ticket": {
                "ticket_id": target_ticket_id,
                "queue_id": str(t["queue_id"]),
                "business_id": str(c["business_id"]),
                "customer_id": str(t["customer_id"]),
                "status": "COMPLETED",
                "actual_wait_mins": round(actual_wait_mins, 2),
                "actual_service_mins": round(actual_service_mins, 2),
            },
            "log_id": str(log_row["log_id"]),
            "rolling_avg_service_mins": new_s_roll,
        },
        snapshot,
    )


async def mark_no_show(
    conn: AsyncConnection,
    counter_id: int,
    user: dict[str, Any],
    ticket_id_override: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    now = datetime.now(timezone.utc)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT c.counter_id, c.business_id, c.queue_id, c.current_ticket_id, b.owner_id
            FROM counters c
            JOIN businesses b ON b.business_id = c.business_id
            WHERE c.counter_id = %s
            FOR UPDATE OF c;
            """,
            (counter_id,),
        )
        c = await cur.fetchone()
        if c is None:
            raise AppError("NOT_FOUND", "Counter not found.", 404)
        await _assert_business_permission(cur, user, c["business_id"], c["owner_id"])

        target_ticket_id = ticket_id_override or c["current_ticket_id"]
        if not target_ticket_id:
            raise AppError("NO_ACTIVE_TICKET", "Counter has no active ticket.", 409)

        await cur.execute(
            """
            SELECT ticket_id, queue_id, customer_id, status::text AS status
            FROM queue_tickets
            WHERE ticket_id = %s
            FOR UPDATE;
            """,
            (target_ticket_id,),
        )
        t = await cur.fetchone()
        if t is None:
            raise AppError("NOT_FOUND", "Ticket not found.", 404)
        if t["status"] not in ("CALLED", "WAITING"):
            raise AppError("INVALID_TICKET_STATE", f"Ticket {target_ticket_id} is already {t['status']}.", 409)

        await cur.execute(
            """
            UPDATE queue_tickets
            SET status = 'NO_SHOW', completed_at = %s, position_in_line = 0
            WHERE ticket_id = %s;
            """,
            (now, target_ticket_id),
        )
        if c["current_ticket_id"] == target_ticket_id:
            await cur.execute(
                "UPDATE counters SET current_ticket_id = NULL, updated_at = NOW() WHERE counter_id = %s;",
                (counter_id,),
            )

        snapshot = await recalculate_queue_positions(cur, t["queue_id"])

    await conn.commit()
    return (
        {
            "counter": {"counter_id": counter_id, "current_ticket_id": None},
            "ticket": {
                "ticket_id": target_ticket_id,
                "queue_id": str(t["queue_id"]),
                "customer_id": str(t["customer_id"]),
                "status": "NO_SHOW",
            },
        },
        snapshot,
    )


async def toggle_gatekeeper(
    conn: AsyncConnection,
    queue_id: UUID,
    is_paused: bool,
    user: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT q.queue_id, q.business_id, b.owner_id
            FROM queues q
            JOIN businesses b ON b.business_id = q.business_id
            WHERE q.queue_id = %s
            FOR UPDATE OF q;
            """,
            (queue_id,),
        )
        q = await cur.fetchone()
        if q is None:
            raise AppError("NOT_FOUND", "Queue not found.", 404)
        await _assert_business_permission(cur, user, q["business_id"], q["owner_id"])

        await cur.execute(
            """
            UPDATE queues
            SET is_gatekeeper_paused = %s
            WHERE queue_id = %s
            RETURNING queue_id, queue_number, service_type, is_gatekeeper_paused, waiting_count;
            """,
            (is_paused, queue_id),
        )
        updated = await cur.fetchone()
        snapshot = await recalculate_queue_positions(cur, queue_id)

    await conn.commit()
    return (
        {
            "queue": {
                "queue_id": str(updated["queue_id"]),
                "queue_number": int(updated["queue_number"]),
                "service_type": updated["service_type"],
                "is_gatekeeper_paused": bool(updated["is_gatekeeper_paused"]),
                "waiting_count": int(updated["waiting_count"]),
            }
        },
        snapshot,
    )
