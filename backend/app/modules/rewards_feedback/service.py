"""Loyalty points, punctuality streaks, badge milestones, reward redemption, and 5-star reviews."""

from __future__ import annotations

import json
import secrets
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.errors import AppError

BADGE_MILESTONES: list[tuple[str, str, int]] = [
    ("First Check-In", "points", 10),
    ("Streak Starter", "streak", 3),
    ("Punctuality Pro", "streak", 5),
    ("Queue Champion", "points", 100),
    ("VIP Regular", "points", 200),
]


def evaluate_badges(
    loyalty_points: int,
    on_time_streak: int,
    existing_badges: list[str] | None,
) -> tuple[list[str], list[str]]:
    current = list(existing_badges or [])
    existing_set = set(current)
    newly_unlocked: list[str] = []

    for badge_name, metric, threshold in BADGE_MILESTONES:
        if badge_name in existing_set:
            continue
        value = loyalty_points if metric == "points" else on_time_streak
        if value >= threshold:
            current.append(badge_name)
            existing_set.add(badge_name)
            newly_unlocked.append(badge_name)

    return current, newly_unlocked


async def get_rewards_overview(
    conn: AsyncConnection,
    customer_id: UUID | None = None,
    business_id: UUID | None = None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        if business_id:
            await cur.execute(
                """
                SELECT r.reward_id, r.business_id, b.name AS business_name,
                       r.name, r.points_required, r.type::text AS type, r.description
                FROM rewards r
                LEFT JOIN businesses b ON b.business_id = r.business_id
                WHERE r.is_active = TRUE AND (r.business_id IS NULL OR r.business_id = %s)
                ORDER BY r.points_required ASC;
                """,
                (business_id,),
            )
        else:
            await cur.execute(
                """
                SELECT r.reward_id, r.business_id, b.name AS business_name,
                       r.name, r.points_required, r.type::text AS type, r.description
                FROM rewards r
                LEFT JOIN businesses b ON b.business_id = r.business_id
                WHERE r.is_active = TRUE
                ORDER BY r.points_required ASC;
                """
            )
        reward_rows = await cur.fetchall()

        customer_summary = None
        if customer_id:
            await cur.execute(
                """
                SELECT loyalty_points, on_time_streak, badges
                FROM customer_profiles
                WHERE customer_id = %s;
                """,
                (customer_id,),
            )
            cp = await cur.fetchone()
            await cur.execute(
                """
                SELECT rr.redemption_id, rr.voucher_code, rr.points_spent, rr.redeemed_at,
                       r.name AS reward_name, r.type::text AS reward_type
                FROM reward_redemptions rr
                JOIN rewards r ON r.reward_id = rr.reward_id
                WHERE rr.customer_id = %s
                ORDER BY rr.redeemed_at DESC
                LIMIT 20;
                """,
                (customer_id,),
            )
            redemptions = await cur.fetchall()
            if cp:
                customer_summary = {
                    "loyalty_points": int(cp["loyalty_points"]),
                    "on_time_streak": int(cp["on_time_streak"]),
                    "badges": list(cp["badges"] or []),
                    "redemptions": [
                        {
                            "redemption_id": str(rd["redemption_id"]),
                            "voucher_code": rd["voucher_code"],
                            "points_spent": int(rd["points_spent"]),
                            "reward_name": rd["reward_name"],
                            "reward_type": rd["reward_type"],
                            "redeemed_at": rd["redeemed_at"].isoformat(),
                        }
                        for rd in redemptions
                    ],
                }

    return {
        "rewards": [
            {
                "reward_id": str(r["reward_id"]),
                "business_id": str(r["business_id"]) if r["business_id"] else None,
                "business_name": r["business_name"],
                "name": r["name"],
                "points_required": int(r["points_required"]),
                "type": r["type"],
                "description": r["description"],
            }
            for r in reward_rows
        ],
        "customer_summary": customer_summary,
    }


async def redeem_reward(
    conn: AsyncConnection,
    customer_id: UUID,
    reward_id: UUID,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT reward_id, name, points_required, is_active
            FROM rewards
            WHERE reward_id = %s;
            """,
            (reward_id,),
        )
        reward = await cur.fetchone()
        if reward is None or not reward["is_active"]:
            raise AppError("NOT_FOUND", "Reward not found or inactive.", 404)

        await cur.execute(
            """
            SELECT customer_id, loyalty_points
            FROM customer_profiles
            WHERE customer_id = %s
            FOR UPDATE;
            """,
            (customer_id,),
        )
        cp = await cur.fetchone()
        if cp is None:
            raise AppError("NOT_FOUND", "Customer profile not found.", 404)

        cost = int(reward["points_required"])
        balance = int(cp["loyalty_points"])
        if balance < cost:
            raise AppError(
                "INSUFFICIENT_POINTS",
                f"Need {cost} points to redeem {reward['name']}, but current balance is {balance}.",
                409,
            )

        new_balance = balance - cost
        await cur.execute(
            """
            UPDATE customer_profiles
            SET loyalty_points = %s, updated_at = NOW()
            WHERE customer_id = %s;
            """,
            (new_balance, customer_id),
        )

        voucher_code = f"NQ-VOUCH-{secrets.token_hex(4).upper()}"
        await cur.execute(
            """
            INSERT INTO reward_redemptions (customer_id, reward_id, voucher_code, points_spent)
            VALUES (%s, %s, %s, %s)
            RETURNING redemption_id, redeemed_at;
            """,
            (customer_id, reward_id, voucher_code, cost),
        )
        rd = await cur.fetchone()

    await conn.commit()
    return {
        "redemption": {
            "redemption_id": str(rd["redemption_id"]),
            "reward_id": str(reward_id),
            "reward_name": reward["name"],
            "voucher_code": voucher_code,
            "points_spent": cost,
            "redeemed_at": rd["redeemed_at"].isoformat(),
        },
        "remaining_points": new_balance,
    }


async def submit_feedback(
    conn: AsyncConnection,
    customer_id: UUID,
    ticket_id: str,
    star_rating: int,
    comment: str | None = None,
) -> tuple[dict[str, Any], UUID]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT qt.ticket_id, qt.queue_id, qt.customer_id, qt.status::text AS status,
                   q.business_id
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            WHERE qt.ticket_id = %s
            FOR UPDATE OF qt;
            """,
            (ticket_id,),
        )
        ticket = await cur.fetchone()
        if ticket is None:
            raise AppError("NOT_FOUND", "Ticket not found.", 404)
        if ticket["customer_id"] != customer_id:
            raise AppError("FORBIDDEN", "You can only rate your own completed visits.", 403)
        if ticket["status"] != "COMPLETED":
            raise AppError(
                "TICKET_NOT_COMPLETED",
                "Feedback can only be submitted after your service is completed.",
                409,
            )

        await cur.execute(
            """
            SELECT log_id, star_rating
            FROM service_logs_and_feedback
            WHERE ticket_id = %s
            FOR UPDATE;
            """,
            (ticket_id,),
        )
        log = await cur.fetchone()
        if log is None:
            raise AppError("NOT_FOUND", "Service log for ticket not found.", 404)
        if log["star_rating"] is not None:
            raise AppError(
                "DUPLICATE_FEEDBACK",
                "Feedback has already been submitted for this ticket.",
                409,
            )

        await cur.execute(
            """
            UPDATE service_logs_and_feedback
            SET star_rating = %s, comment = %s
            WHERE log_id = %s;
            """,
            (star_rating, comment, log["log_id"]),
        )

        # Credit +10 loyalty points & evaluate badges
        await cur.execute(
            """
            SELECT loyalty_points, on_time_streak, badges
            FROM customer_profiles
            WHERE customer_id = %s
            FOR UPDATE;
            """,
            (customer_id,),
        )
        cp = await cur.fetchone()
        new_points = int(cp["loyalty_points"]) + 10
        streak = int(cp["on_time_streak"])
        updated_badges, new_badges = evaluate_badges(new_points, streak, cp["badges"])

        await cur.execute(
            """
            UPDATE customer_profiles
            SET loyalty_points = %s, badges = %s::jsonb, updated_at = NOW()
            WHERE customer_id = %s;
            """,
            (new_points, json.dumps(updated_badges), customer_id),
        )

        # Recalculate Business.reputation_score and total_ratings dynamically
        business_id = ticket["business_id"]
        await cur.execute(
            """
            UPDATE businesses
            SET
                reputation_score = sub.avg_score,
                total_ratings = sub.total_cnt
            FROM (
                SELECT
                    ROUND(AVG(star_rating)::numeric, 2)::float AS avg_score,
                    COUNT(*)::int AS total_cnt
                FROM service_logs_and_feedback
                WHERE business_id = %s AND star_rating IS NOT NULL
            ) sub
            WHERE business_id = %s
            RETURNING reputation_score, total_ratings;
            """,
            (business_id, business_id),
        )
        biz_row = await cur.fetchone()

    await conn.commit()
    return (
        {
            "log_id": str(log["log_id"]),
            "ticket_id": ticket_id,
            "star_rating": star_rating,
            "points_awarded": 10,
            "new_loyalty_points": new_points,
            "new_badges": new_badges,
            "business_reputation_score": float(biz_row["reputation_score"]),
            "business_total_ratings": int(biz_row["total_ratings"]),
        },
        ticket["queue_id"],
    )
