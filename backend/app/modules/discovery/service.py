"""PostGIS geospatial business discovery and live crowd enrichment."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.errors import AppError
from app.ml_predictor import classify_crowd_pin, predict_wait_mins


def normalize_sector_code(name: str) -> str:
    code = re.sub(r"[^A-Z0-9]+", "_", name.strip().upper()).strip("_")[:64]
    if not code:
        raise AppError("VALIDATION_ERROR", "Sector name must contain alphanumeric characters.", 422)
    return code


async def list_sectors(conn: AsyncConnection) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT s.sector_code, s.display_name, s.default_service_mins, s.is_custom,
                   COUNT(b.business_id)::int AS venue_count
            FROM sectors s
            LEFT JOIN businesses b ON b.category = s.sector_code
            GROUP BY s.sector_code, s.display_name, s.default_service_mins, s.is_custom
            ORDER BY venue_count DESC, s.display_name ASC;
            """
        )
        rows = await cur.fetchall()
    return {
        "count": len(rows),
        "sectors": [
            {
                "sector_code": r["sector_code"],
                "display_name": r["display_name"],
                "default_service_mins": float(r["default_service_mins"]),
                "is_custom": bool(r["is_custom"]),
                "venue_count": int(r["venue_count"]),
            }
            for r in rows
        ],
    }


async def create_sector(
    conn: AsyncConnection,
    display_name: str,
    default_service_mins: float = 6.0,
) -> dict[str, Any]:
    clean_name = display_name.strip()
    if len(clean_name) < 2:
        raise AppError("VALIDATION_ERROR", "Sector display name must be at least 2 characters.", 422)
    code = normalize_sector_code(clean_name)
    async with conn.cursor() as cur:
        await cur.execute("SELECT sector_code FROM sectors WHERE sector_code = %s;", (code,))
        if await cur.fetchone() is not None:
            raise AppError("SECTOR_EXISTS", f"Sector '{code}' already exists.", 409)
        await cur.execute(
            """
            INSERT INTO sectors (sector_code, display_name, default_service_mins, is_custom)
            VALUES (%s, %s, %s, TRUE)
            RETURNING sector_code, display_name, default_service_mins, is_custom;
            """,
            (code, clean_name, default_service_mins),
        )
        row = await cur.fetchone()
    await conn.commit()
    return {
        "sector": {
            "sector_code": row["sector_code"],
            "display_name": row["display_name"],
            "default_service_mins": float(row["default_service_mins"]),
            "is_custom": bool(row["is_custom"]),
            "venue_count": 0,
        }
    }


async def _enrich_queues_for_businesses(
    conn: AsyncConnection,
    business_ids: list[UUID],
) -> dict[UUID, list[dict[str, Any]]]:
    if not business_ids:
        return {}

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT
                q.queue_id,
                q.queue_number,
                q.business_id,
                q.service_type,
                q.service_type_code,
                q.default_service_mins,
                q.rolling_avg_service_mins,
                q.is_gatekeeper_paused,
                q.morning_slot_capacity,
                q.afternoon_slot_capacity,
                COALESCE(wt.waiting_cnt, 0)::int AS waiting_count,
                COALESCE(ac.active_cnt, 0)::int AS active_counters,
                COALESCE(sl.log_cnt, 0)::int AS completed_logs_count,
                m.algorithm AS ml_algorithm,
                m.mae AS ml_mae,
                m.rmse AS ml_rmse,
                m.last_trained_date
            FROM queues q
            LEFT JOIN (
                SELECT queue_id, COUNT(*) AS waiting_cnt
                FROM queue_tickets
                WHERE status = 'WAITING'
                GROUP BY queue_id
            ) wt ON wt.queue_id = q.queue_id
            LEFT JOIN (
                SELECT queue_id, COUNT(*) AS active_cnt
                FROM counters
                WHERE status = 'ACTIVE'
                GROUP BY queue_id
            ) ac ON ac.queue_id = q.queue_id
            LEFT JOIN (
                SELECT queue_id, COUNT(*) AS log_cnt
                FROM service_logs_and_feedback
                GROUP BY queue_id
            ) sl ON sl.queue_id = q.queue_id
            LEFT JOIN per_queue_regression_models m ON m.queue_id = q.queue_id
            WHERE q.business_id = ANY(%s)
            ORDER BY q.queue_number ASC;
            """,
            (business_ids,),
        )
        rows = await cur.fetchall()

    by_biz: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        waiting = int(row["waiting_count"])
        active_cnt = int(row["active_counters"])
        est_wait, ml_mode = predict_wait_mins(
            queue_id=row["queue_id"],
            people_ahead=waiting,
            active_counters=active_cnt,
            service_type_code=int(row["service_type_code"]),
            default_service_mins=float(row["default_service_mins"]),
            rolling_avg_service_mins=float(row["rolling_avg_service_mins"]),
            completed_logs_count=int(row["completed_logs_count"]),
        )
        pin = classify_crowd_pin(waiting, est_wait)
        by_biz[row["business_id"]].append(
            {
                "queue_id": str(row["queue_id"]),
                "queue_number": int(row["queue_number"]),
                "service_type": row["service_type"],
                "service_type_code": int(row["service_type_code"]),
                "is_gatekeeper_paused": bool(row["is_gatekeeper_paused"]),
                "waiting_count": waiting,
                "active_counters": active_cnt,
                "default_service_mins": float(row["default_service_mins"]),
                "rolling_avg_service_mins": round(float(row["rolling_avg_service_mins"]), 2),
                "est_wait_mins": est_wait,
                "crowd_pin": pin,
                "ml_mode": ml_mode,
                "ml_algorithm": row["ml_algorithm"] or "ColdStart",
                "ml_mae": row["ml_mae"],
                "ml_rmse": row["ml_rmse"],
                "morning_slot_capacity": int(row["morning_slot_capacity"]),
                "afternoon_slot_capacity": int(row["afternoon_slot_capacity"]),
            }
        )
    return by_biz


async def discover_businesses(
    conn: AsyncConnection,
    lat: float,
    lng: float,
    radius_km: float = 15.0,
    category: str | None = None,
    open_only: bool = False,
) -> dict[str, Any]:
    radius_meters = max(radius_km, 0.1) * 1000.0
    clauses = [
        "ST_DWithin(b.location, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)"
    ]
    params: list[Any] = [lng, lat, radius_meters]

    if category:
        clauses.append("b.category = %s")
        params.append(normalize_sector_code(category))
    if open_only:
        clauses.append("b.is_open = TRUE")

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT
            b.business_id,
            b.name,
            b.category::text AS category,
            b.address,
            ST_Y(b.location::geometry) AS lat,
            ST_X(b.location::geometry) AS lng,
            ROUND(
                ST_Distance(
                    b.location,
                    ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography
                )::numeric,
                1
            )::float AS distance_meters,
            b.is_open,
            b.operating_hours,
            b.reputation_score,
            b.total_ratings
        FROM businesses b
        WHERE {where_sql}
        ORDER BY distance_meters ASC;
    """
    query_params = [lng, lat, *params]

    async with conn.cursor() as cur:
        await cur.execute(sql, query_params)
        businesses = await cur.fetchall()

    biz_ids = [b["business_id"] for b in businesses]
    queues_map = await _enrich_queues_for_businesses(conn, biz_ids)

    enriched: list[dict[str, Any]] = []
    for b in businesses:
        queues = queues_map.get(b["business_id"], [])
        primary = queues[0] if queues else None
        total_waiting = sum(q["waiting_count"] for q in queues)
        primary_wait = primary["est_wait_mins"] if primary else 0.0
        primary_pin = primary["crowd_pin"] if primary else "GREEN"

        enriched.append(
            {
                "business_id": str(b["business_id"]),
                "name": b["name"],
                "category": b["category"],
                "address": b["address"],
                "lat": float(b["lat"]),
                "lng": float(b["lng"]),
                "distance_meters": float(b["distance_meters"]),
                "distance_km": round(float(b["distance_meters"]) / 1000.0, 2),
                "is_open": bool(b["is_open"]),
                "operating_hours": b["operating_hours"],
                "reputation_score": float(b["reputation_score"]),
                "total_ratings": int(b["total_ratings"]),
                "waiting_count": total_waiting,
                "est_wait_mins": primary_wait,
                "crowd_pin": primary_pin,
                "queues": queues,
            }
        )

    return {
        "center": {"lat": lat, "lng": lng, "radius_km": radius_km},
        "count": len(enriched),
        "businesses": enriched,
    }


async def get_business_detail(conn: AsyncConnection, business_id: UUID) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT
                b.business_id,
                b.name,
                b.category::text AS category,
                b.address,
                ST_Y(b.location::geometry) AS lat,
                ST_X(b.location::geometry) AS lng,
                b.is_open,
                b.operating_hours,
                b.reputation_score,
                b.total_ratings
            FROM businesses b
            WHERE b.business_id = %s;
            """,
            (business_id,),
        )
        biz = await cur.fetchone()
        if biz is None:
            raise AppError("NOT_FOUND", "Business not found.", 404)

        await cur.execute(
            """
            SELECT counter_id, queue_id, counter_number, label, status::text AS status, current_ticket_id
            FROM counters
            WHERE business_id = %s
            ORDER BY counter_number ASC;
            """,
            (business_id,),
        )
        counters = await cur.fetchall()

        await cur.execute(
            """
            SELECT
                sl.log_id,
                sl.star_rating,
                sl.comment,
                sl.created_at,
                u.name AS customer_name
            FROM service_logs_and_feedback sl
            JOIN customer_profiles cp ON cp.customer_id = sl.customer_id
            JOIN users u ON u.user_id = cp.user_id
            WHERE sl.business_id = %s AND sl.star_rating IS NOT NULL
            ORDER BY sl.created_at DESC
            LIMIT 10;
            """,
            (business_id,),
        )
        reviews = await cur.fetchall()

    queues_map = await _enrich_queues_for_businesses(conn, [biz["business_id"]])
    queues = queues_map.get(biz["business_id"], [])

    return {
        "business": {
            "business_id": str(biz["business_id"]),
            "name": biz["name"],
            "category": biz["category"],
            "address": biz["address"],
            "lat": float(biz["lat"]),
            "lng": float(biz["lng"]),
            "is_open": bool(biz["is_open"]),
            "operating_hours": biz["operating_hours"],
            "reputation_score": float(biz["reputation_score"]),
            "total_ratings": int(biz["total_ratings"]),
        },
        "queues": queues,
        "counters": [
            {
                "counter_id": c["counter_id"],
                "queue_id": str(c["queue_id"]),
                "counter_number": c["counter_number"],
                "label": c["label"],
                "status": c["status"],
                "current_ticket_id": c["current_ticket_id"],
            }
            for c in counters
        ],
        "recent_reviews": [
            {
                "log_id": str(r["log_id"]),
                "star_rating": int(r["star_rating"]),
                "comment": r["comment"],
                "customer_name": r["customer_name"],
                "created_at": r["created_at"].isoformat(),
            }
            for r in reviews
        ],
    }
