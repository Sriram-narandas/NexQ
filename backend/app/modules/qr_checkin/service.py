"""Atomic single-use HMAC-SHA256 QR check-in verification with replay logging."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.config import get_settings
from app.errors import AppError
from app.modules.rewards_feedback.service import evaluate_badges
from app.security import parse_and_verify_qr_token


async def _record_qr_audit(
    conn: AsyncConnection,
    qr_token: str,
    outcome: str,
    reason: str,
    staff_id: UUID | None = None,
    ticket_id: str | None = None,
    appointment_id: UUID | None = None,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO qr_verification_audit
                (qr_token, ticket_id, appointment_id, outcome, reason, scanned_by_staff_id)
            VALUES (%s, %s, %s, %s, %s, %s);
            """,
            (qr_token, ticket_id, appointment_id, outcome, reason, staff_id),
        )
    await conn.commit()


async def verify_qr_checkin(
    conn: AsyncConnection,
    qr_token: str,
    user: dict[str, Any],
) -> tuple[dict[str, Any], UUID]:
    settings = get_settings()
    staff_id = user.get("staff_id")
    token_clean = qr_token.strip()

    # 1. Verify HMAC-SHA256 signature and timestamp before locking DB
    valid, parsed, fail_code = parse_and_verify_qr_token(token_clean, settings.SECRET_KEY)
    if not valid:
        parsed_ticket = (
            parsed["subject_id"]
            if parsed and not str(parsed["subject_id"]).startswith("APPT-")
            else None
        )
        await _record_qr_audit(
            conn,
            token_clean,
            "EXPIRED" if fail_code == "QR_EXPIRED" else "INVALID_SIGNATURE",
            f"Cryptographic verification failed: {fail_code}",
            staff_id=staff_id,
            ticket_id=parsed_ticket,
        )
        if fail_code == "QR_EXPIRED":
            raise AppError("QR_EXPIRED", "QR check-in token has expired.", 401)
        raise AppError("QR_INVALID_SIGNATURE", "Invalid or tampered QR check-in signature.", 401)

    now = datetime.now(timezone.utc)

    # 2. Single atomic PostgreSQL transaction with SELECT ... FOR UPDATE
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT qr.pass_id, qr.qr_token, qr.ticket_id, qr.appointment_id,
                   qr.queue_id, qr.customer_id, qr.expires_at, qr.is_used,
                   q.business_id, b.owner_id
            FROM qr_checkin_passes qr
            JOIN queues q ON q.queue_id = qr.queue_id
            JOIN businesses b ON b.business_id = q.business_id
            WHERE qr.qr_token = %s
            FOR UPDATE OF qr;
            """,
            (token_clean,),
        )
        pass_row = await cur.fetchone()

        if pass_row is None:
            await conn.rollback()
            await _record_qr_audit(
                conn,
                token_clean,
                "NOT_FOUND",
                "Signed QR token does not match any issued pass.",
                staff_id=staff_id,
            )
            raise AppError("QR_INVALID_SIGNATURE", "QR check-in pass not recognized.", 401)

        if user["role"] == "STAFF" and user.get("staff_business_id") != pass_row["business_id"]:
            await conn.rollback()
            raise AppError("FORBIDDEN", "Staff member cannot verify QR passes for another business.", 403)
        if user["role"] == "OWNER" and pass_row["owner_id"] != user["user_id"]:
            await conn.rollback()
            raise AppError("FORBIDDEN", "Owner cannot verify QR passes for another business.", 403)

        if pass_row["expires_at"] < now:
            await conn.rollback()
            await _record_qr_audit(
                conn,
                token_clean,
                "EXPIRED",
                "Pass expiration timestamp has elapsed.",
                staff_id=staff_id,
                ticket_id=pass_row["ticket_id"],
                appointment_id=pass_row["appointment_id"],
            )
            raise AppError("QR_EXPIRED", "QR check-in token has expired.", 401)

        if pass_row["is_used"]:
            await conn.rollback()
            await _record_qr_audit(
                conn,
                token_clean,
                "REPLAY_ATTEMPT",
                "Single-use QR check-in pass already redeemed.",
                staff_id=staff_id,
                ticket_id=pass_row["ticket_id"],
                appointment_id=pass_row["appointment_id"],
            )
            raise AppError(
                "QR_REPLAY_DETECTED",
                "Replay attempt rejected: this single-use QR pass has already been used.",
                401,
            )

        # Mark single-use pass consumed
        await cur.execute(
            """
            UPDATE qr_checkin_passes
            SET is_used = TRUE, used_at = %s
            WHERE pass_id = %s;
            """,
            (now, pass_row["pass_id"]),
        )

        # Confirm arrival on ticket or appointment
        if pass_row["ticket_id"]:
            await cur.execute(
                "UPDATE queue_tickets SET arrived_verified = TRUE WHERE ticket_id = %s;",
                (pass_row["ticket_id"],),
            )
            subject_type = "TICKET"
        else:
            await cur.execute(
                "UPDATE appointments SET status = 'CHECKED_IN' WHERE appointment_id = %s;",
                (pass_row["appointment_id"],),
            )
            subject_type = "APPOINTMENT"

        # Credit +10 loyalty points, increment on_time_streak, and check badge milestones
        await cur.execute(
            """
            SELECT cp.loyalty_points, cp.on_time_streak, cp.badges, u.name AS customer_name
            FROM customer_profiles cp
            JOIN users u ON u.user_id = cp.user_id
            WHERE cp.customer_id = %s
            FOR UPDATE OF cp;
            """,
            (pass_row["customer_id"],),
        )
        cp = await cur.fetchone()
        new_points = int(cp["loyalty_points"]) + 10
        new_streak = int(cp["on_time_streak"]) + 1
        updated_badges, new_badges = evaluate_badges(new_points, new_streak, cp["badges"])

        await cur.execute(
            """
            UPDATE customer_profiles
            SET loyalty_points = %s, on_time_streak = %s, badges = %s::jsonb, updated_at = NOW()
            WHERE customer_id = %s;
            """,
            (new_points, new_streak, json.dumps(updated_badges), pass_row["customer_id"]),
        )

        await cur.execute(
            """
            INSERT INTO qr_verification_audit
                (qr_token, ticket_id, appointment_id, outcome, reason, scanned_by_staff_id)
            VALUES (%s, %s, %s, 'VERIFIED', 'Arrival confirmed and points credited.', %s);
            """,
            (token_clean, pass_row["ticket_id"], pass_row["appointment_id"], staff_id),
        )

    await conn.commit()
    return (
        {
            "verified": True,
            "subject_type": subject_type,
            "ticket_id": pass_row["ticket_id"],
            "appointment_id": str(pass_row["appointment_id"]) if pass_row["appointment_id"] else None,
            "queue_id": str(pass_row["queue_id"]),
            "customer_id": str(pass_row["customer_id"]),
            "customer_name": cp["customer_name"],
            "points_awarded": 10,
            "new_loyalty_points": new_points,
            "on_time_streak": new_streak,
            "new_badges": new_badges,
        },
        pass_row["queue_id"],
    )
