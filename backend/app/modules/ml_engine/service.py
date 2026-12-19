"""Monthly per-queue Scikit-Learn model retraining & owner analytics dashboard."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import joblib
import numpy as np
import pandas as pd
from psycopg import AsyncConnection
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.errors import AppError
from app.ml_predictor import FEATURE_NAMES, model_cache
from app.modules.discovery.service import normalize_sector_code


def _build_candidates() -> list[tuple[str, Any]]:
    return [
        ("Ridge", make_pipeline(StandardScaler(), Ridge(alpha=1.0))),
        (
            "RandomForestRegressor",
            RandomForestRegressor(
                n_estimators=40,
                max_depth=6,
                random_state=42,
                n_jobs=1,
            ),
        ),
        (
            "GradientBoostingRegressor",
            GradientBoostingRegressor(
                n_estimators=60,
                max_depth=3,
                learning_rate=0.08,
                random_state=42,
            ),
        ),
    ]


async def get_owner_dashboard(
    conn: AsyncConnection,
    owner_user_id: UUID,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT business_id, name, category::text AS category, address,
                   is_open, operating_hours, reputation_score, total_ratings
            FROM businesses
            WHERE owner_id = %s
            ORDER BY created_at ASC;
            """,
            (owner_user_id,),
        )
        businesses = await cur.fetchall()
        biz_ids = [b["business_id"] for b in businesses]

        if not biz_ids:
            return {
                "businesses": [],
                "metrics": {
                    "served_today": 0,
                    "no_shows_today": 0,
                    "active_waiting": 0,
                    "active_counters": 0,
                    "avg_wait_mins": 0.0,
                    "avg_service_mins": 0.0,
                },
                "queues": [],
                "recent_reviews": [],
                "qr_rejections": [],
            }

        await cur.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE qt.status = 'COMPLETED' AND qt.completed_at >= CURRENT_DATE)::int AS served_today,
                COUNT(*) FILTER (WHERE qt.status = 'NO_SHOW' AND qt.completed_at >= CURRENT_DATE)::int AS no_shows_today,
                COUNT(*) FILTER (WHERE qt.status = 'WAITING')::int AS active_waiting
            FROM queue_tickets qt
            JOIN queues q ON q.queue_id = qt.queue_id
            WHERE q.business_id = ANY(%s);
            """,
            (biz_ids,),
        )
        ticket_stats = await cur.fetchone()

        await cur.execute(
            """
            SELECT COUNT(*)::int AS active_counters
            FROM counters
            WHERE business_id = ANY(%s) AND status = 'ACTIVE';
            """,
            (biz_ids,),
        )
        counter_stats = await cur.fetchone()

        await cur.execute(
            """
            SELECT
                COALESCE(ROUND(AVG(actual_wait_mins)::numeric, 2), 0.0)::float AS avg_wait_mins,
                COALESCE(ROUND(AVG(actual_service_mins)::numeric, 2), 0.0)::float AS avg_service_mins
            FROM service_logs_and_feedback
            WHERE business_id = ANY(%s) AND created_at >= NOW() - INTERVAL '30 days';
            """,
            (biz_ids,),
        )
        log_stats = await cur.fetchone()

        await cur.execute(
            """
            SELECT
                q.queue_id, q.queue_number, q.business_id, b.name AS business_name,
                q.service_type, q.service_type_code, q.default_service_mins,
                q.rolling_avg_service_mins, q.is_gatekeeper_paused, q.waiting_count,
                COALESCE(ac.cnt, 0)::int AS active_counters,
                COALESCE(sl.total_cnt, 0)::int AS total_logs,
                COALESCE(sl.last30_cnt, 0)::int AS logs_last_30_days,
                m.algorithm, m.mae, m.rmse, m.sample_count, m.last_trained_date
            FROM queues q
            JOIN businesses b ON b.business_id = q.business_id
            LEFT JOIN (
                SELECT queue_id, COUNT(*) AS cnt
                FROM counters WHERE status = 'ACTIVE' GROUP BY queue_id
            ) ac ON ac.queue_id = q.queue_id
            LEFT JOIN (
                SELECT
                    queue_id,
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '30 days') AS last30_cnt
                FROM service_logs_and_feedback
                GROUP BY queue_id
            ) sl ON sl.queue_id = q.queue_id
            LEFT JOIN per_queue_regression_models m ON m.queue_id = q.queue_id
            WHERE q.business_id = ANY(%s)
            ORDER BY q.queue_number ASC;
            """,
            (biz_ids,),
        )
        queues = await cur.fetchall()

        await cur.execute(
            """
            SELECT sl.log_id, b.name AS business_name, u.name AS customer_name,
                   sl.star_rating, sl.comment, sl.created_at
            FROM service_logs_and_feedback sl
            JOIN businesses b ON b.business_id = sl.business_id
            JOIN customer_profiles cp ON cp.customer_id = sl.customer_id
            JOIN users u ON u.user_id = cp.user_id
            WHERE sl.business_id = ANY(%s) AND sl.star_rating IS NOT NULL
            ORDER BY sl.created_at DESC
            LIMIT 10;
            """,
            (biz_ids,),
        )
        reviews = await cur.fetchall()

        await cur.execute(
            """
            SELECT a.audit_id, a.ticket_id, a.outcome, a.reason, a.created_at
            FROM qr_verification_audit a
            LEFT JOIN queue_tickets qt ON qt.ticket_id = a.ticket_id
            LEFT JOIN queues q ON q.queue_id = qt.queue_id
            WHERE a.outcome != 'VERIFIED'
              AND (q.business_id = ANY(%s) OR a.ticket_id IS NULL)
            ORDER BY a.created_at DESC
            LIMIT 10;
            """,
            (biz_ids,),
        )
        qr_rejections = await cur.fetchall()

    return {
        "businesses": [
            {
                "business_id": str(b["business_id"]),
                "name": b["name"],
                "category": b["category"],
                "address": b["address"],
                "is_open": bool(b["is_open"]),
                "operating_hours": b["operating_hours"],
                "reputation_score": float(b["reputation_score"]),
                "total_ratings": int(b["total_ratings"]),
            }
            for b in businesses
        ],
        "metrics": {
            "served_today": int(ticket_stats["served_today"]),
            "no_shows_today": int(ticket_stats["no_shows_today"]),
            "active_waiting": int(ticket_stats["active_waiting"]),
            "active_counters": int(counter_stats["active_counters"]),
            "avg_wait_mins": float(log_stats["avg_wait_mins"]),
            "avg_service_mins": float(log_stats["avg_service_mins"]),
        },
        "queues": [
            {
                "queue_id": str(q["queue_id"]),
                "queue_number": int(q["queue_number"]),
                "business_id": str(q["business_id"]),
                "business_name": q["business_name"],
                "service_type": q["service_type"],
                "waiting_count": int(q["waiting_count"]),
                "active_counters": int(q["active_counters"]),
                "rolling_avg_service_mins": round(float(q["rolling_avg_service_mins"]), 2),
                "is_gatekeeper_paused": bool(q["is_gatekeeper_paused"]),
                "total_logs": int(q["total_logs"]),
                "logs_last_30_days": int(q["logs_last_30_days"]),
                "ml_model": {
                    "algorithm": q["algorithm"] or "ColdStart",
                    "mae": float(q["mae"]) if q["mae"] is not None else None,
                    "rmse": float(q["rmse"]) if q["rmse"] is not None else None,
                    "sample_count": int(q["sample_count"] or 0),
                    "last_trained_date": q["last_trained_date"].isoformat() if q["last_trained_date"] else None,
                    "model_deployed": model_cache.model_file_path(q["queue_id"]).exists(),
                },
            }
            for q in queues
        ],
        "recent_reviews": [
            {
                "log_id": str(r["log_id"]),
                "business_name": r["business_name"],
                "customer_name": r["customer_name"],
                "star_rating": int(r["star_rating"]),
                "comment": r["comment"],
                "created_at": r["created_at"].isoformat(),
            }
            for r in reviews
        ],
        "qr_rejections": [
            {
                "audit_id": str(a["audit_id"]),
                "ticket_id": a["ticket_id"],
                "outcome": a["outcome"],
                "reason": a["reason"],
                "created_at": a["created_at"].isoformat(),
            }
            for a in qr_rejections
        ],
    }


async def retrain_queue_model(
    conn: AsyncConnection,
    queue_id: UUID,
    owner_user_id: UUID,
) -> dict[str, Any]:
    """
    Monthly owner-triggered retraining pipeline (Section 4.7 B & GEMINI.md #7):
      1. Verify owner owns queue's business.
      2. Pull last 30 days of service_logs_and_feedback for queue_id.
      3. Filter outliers where |z-score| > 3.0 on actual_wait_mins.
      4. 80/20 split, fit Ridge, RandomForestRegressor, GradientBoostingRegressor.
      5. Compare validation MAE & RMSE; pick lowest validation MAE candidate.
      6. Atomically overwrite models/model_{queue_id}.joblib ONLY if validation MAE
         strictly improves over currently deployed model.
    """
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT q.queue_id, q.service_type, b.owner_id,
                   m.algorithm AS prev_algorithm, m.mae AS prev_mae, m.rmse AS prev_rmse,
                   m.last_trained_date AS prev_last_trained_date
            FROM queues q
            JOIN businesses b ON b.business_id = q.business_id
            LEFT JOIN per_queue_regression_models m ON m.queue_id = q.queue_id
            WHERE q.queue_id = %s;
            """,
            (queue_id,),
        )
        q_row = await cur.fetchone()
        if q_row is None:
            raise AppError("NOT_FOUND", "Queue not found.", 404)
        if q_row["owner_id"] != owner_user_id:
            raise AppError("FORBIDDEN", "Only the business owner can retrain this queue model.", 403)

        await cur.execute(
            """
            SELECT
                people_ahead_at_join,
                active_counters_at_join,
                service_type_code,
                hour_of_day,
                day_of_week,
                rolling_avg_service_mins,
                actual_wait_mins
            FROM service_logs_and_feedback
            WHERE queue_id = %s
              AND created_at >= NOW() - INTERVAL '30 days'
            ORDER BY created_at ASC;
            """,
            (queue_id,),
        )
        rows = await cur.fetchall()

    total_samples = len(rows)
    if total_samples < 30:
        raise AppError(
            "INSUFFICIENT_TRAINING_DATA",
            f"Need at least 30 completed service logs in the last 30 days to train; found {total_samples}.",
            422,
        )

    df = pd.DataFrame(rows)
    wait_series = df["actual_wait_mins"].astype(float)
    std_val = float(wait_series.std(ddof=0))
    if std_val > 1e-9:
        z_scores = (wait_series - float(wait_series.mean())) / std_val
        clean_df = df[z_scores.abs() <= 3.0].copy()
    else:
        clean_df = df.copy()

    outliers_removed = total_samples - len(clean_df)
    if len(clean_df) < 30:
        raise AppError(
            "INSUFFICIENT_TRAINING_DATA",
            f"Need at least 30 non-outlier logs after |z-score| > 3.0 filtering; {len(clean_df)} remain.",
            422,
        )

    feature_cols = [
        "people_ahead_at_join",
        "active_counters_at_join",
        "service_type_code",
        "hour_of_day",
        "day_of_week",
        "rolling_avg_service_mins",
    ]
    X = clean_df[feature_cols].to_numpy(dtype=np.float64)
    y = clean_df["actual_wait_mins"].to_numpy(dtype=np.float64)

    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    candidates_evaluated: list[dict[str, Any]] = []
    best_name = ""
    best_estimator: Any = None
    best_mae = float("inf")
    best_rmse = float("inf")

    for name, est in _build_candidates():
        est.fit(X_train, y_train)
        preds = est.predict(X_val)
        mae = round(float(mean_absolute_error(y_val, preds)), 4)
        rmse = round(float(root_mean_squared_error(y_val, preds)), 4)
        candidates_evaluated.append({"algorithm": name, "mae": mae, "rmse": rmse})
        if mae < best_mae:
            best_mae = mae
            best_rmse = rmse
            best_name = name
            best_estimator = est

    model_path = model_cache.model_file_path(queue_id)
    existing_artifact = model_cache.get_artifact(queue_id)
    previous_mae = (
        float(existing_artifact["mae"])
        if existing_artifact is not None and "mae" in existing_artifact
        else (float(q_row["prev_mae"]) if q_row["prev_mae"] is not None else None)
    )
    previous_rmse = (
        float(existing_artifact["rmse"])
        if existing_artifact is not None and "rmse" in existing_artifact
        else (float(q_row["prev_rmse"]) if q_row["prev_rmse"] is not None else None)
    )

    should_deploy = (
        previous_mae is None
        or not model_path.exists()
        or best_mae < previous_mae
    )

    today = datetime.now(timezone.utc).date()
    deployed_date = (
        today.isoformat()
        if should_deploy
        else (q_row["prev_last_trained_date"].isoformat() if q_row["prev_last_trained_date"] else None)
    )

    if should_deploy:
        artifact = {
            "queue_id": str(queue_id),
            "algorithm": best_name,
            "estimator": best_estimator,
            "feature_names": FEATURE_NAMES,
            "mae": best_mae,
            "rmse": best_rmse,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "sample_count": int(len(clean_df)),
        }
        model_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(model_path.parent),
            prefix=f".tmp_model_{queue_id}_",
            suffix=".joblib",
        )
        os.close(fd)
        try:
            joblib.dump(artifact, tmp_path, compress=3)
            os.replace(tmp_path, model_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

        model_cache.put_artifact(queue_id, model_path.stat().st_mtime, artifact)

        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO per_queue_regression_models (
                    queue_id, model_file, algorithm, mae, rmse, sample_count, last_trained_date, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (queue_id) DO UPDATE SET
                    model_file = EXCLUDED.model_file,
                    algorithm = EXCLUDED.algorithm,
                    mae = EXCLUDED.mae,
                    rmse = EXCLUDED.rmse,
                    sample_count = EXCLUDED.sample_count,
                    last_trained_date = EXCLUDED.last_trained_date,
                    updated_at = NOW();
                """,
                (
                    queue_id,
                    f"models/model_{queue_id}.joblib",
                    best_name,
                    best_mae,
                    best_rmse,
                    int(len(clean_df)),
                    today,
                ),
            )
        await conn.commit()
        reason = (
            f"Deployed {best_name} (MAE {best_mae:.4f} < previous {previous_mae:.4f})."
            if previous_mae is not None
            else f"Deployed initial {best_name} model (MAE {best_mae:.4f}, RMSE {best_rmse:.4f})."
        )
    else:
        reason = (
            f"Kept existing deployed model ({q_row['prev_algorithm']} MAE {previous_mae:.4f}); "
            f"candidate {best_name} MAE {best_mae:.4f} did not strictly improve."
        )

    return {
        "queue_id": str(queue_id),
        "deployed": should_deploy,
        "reason": reason,
        "previous_algorithm": q_row["prev_algorithm"],
        "previous_mae": previous_mae,
        "previous_rmse": previous_rmse,
        "candidate_algorithm": best_name,
        "candidate_mae": best_mae,
        "candidate_rmse": best_rmse,
        "candidates_evaluated": candidates_evaluated,
        "outliers_removed": int(outliers_removed),
        "total_samples": int(total_samples),
        "trained_samples": int(len(X_train)),
        "validation_samples": int(len(X_val)),
        "last_trained_date": deployed_date,
    }


async def create_owner_business(
    conn: AsyncConnection,
    owner_user_id: UUID,
    name: str,
    sector_name: str,
    address: str,
    lat: float,
    lng: float,
    operating_hours: str,
    service_type: str,
    default_service_mins: float,
    num_counters: int,
) -> dict[str, Any]:
    """Create a business, auto-registering any new custom sector, plus initial queue & counters."""
    clean_sector = sector_name.strip()
    sector_code = normalize_sector_code(clean_sector)

    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO sectors (sector_code, display_name, default_service_mins, is_custom)
            VALUES (%s, %s, %s, TRUE)
            ON CONFLICT (sector_code) DO NOTHING;
            """,
            (sector_code, clean_sector, default_service_mins),
        )

        await cur.execute(
            """
            INSERT INTO businesses
                (owner_id, name, category, address, location, is_open, operating_hours)
            VALUES (
                %s, %s, %s, %s,
                ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
                TRUE, %s
            )
            RETURNING business_id, name, category, address, operating_hours;
            """,
            (owner_user_id, name.strip(), sector_code, address.strip(), lng, lat, operating_hours.strip()),
        )
        biz = await cur.fetchone()

        await cur.execute(
            """
            INSERT INTO queues (
                business_id, service_type, service_type_code,
                default_service_mins, rolling_avg_service_mins
            )
            VALUES (%s, %s, 0, %s, %s)
            RETURNING queue_id, queue_number, service_type, default_service_mins;
            """,
            (biz["business_id"], service_type.strip(), default_service_mins, default_service_mins),
        )
        queue = await cur.fetchone()

        for c_num in range(1, num_counters + 1):
            await cur.execute(
                """
                INSERT INTO counters (business_id, queue_id, counter_number, label, status)
                VALUES (%s, %s, %s, %s, %s::counter_status);
                """,
                (
                    biz["business_id"],
                    queue["queue_id"],
                    c_num,
                    f"Counter {c_num}",
                    "ACTIVE" if c_num == 1 else "IDLE",
                ),
            )

        await cur.execute(
            """
            INSERT INTO per_queue_regression_models (queue_id, model_file, algorithm, sample_count)
            VALUES (%s, %s, 'ColdStart', 0)
            ON CONFLICT (queue_id) DO NOTHING;
            """,
            (queue["queue_id"], f"models/model_{queue['queue_id']}.joblib"),
        )

    await conn.commit()
    return {
        "business": {
            "business_id": str(biz["business_id"]),
            "name": biz["name"],
            "category": biz["category"],
            "address": biz["address"],
            "lat": lat,
            "lng": lng,
            "operating_hours": biz["operating_hours"],
        },
        "queue": {
            "queue_id": str(queue["queue_id"]),
            "queue_number": int(queue["queue_number"]),
            "service_type": queue["service_type"],
            "default_service_mins": float(queue["default_service_mins"]),
        },
        "sector_code": sector_code,
    }
