"""Tests for local Scikit-Learn ML wait-time engine, <5 ms latency, cold-start, and no-regression guard."""

from __future__ import annotations

import hashlib
import random
import time

import numpy as np
import pytest

from app.db import get_pool
from app.ml_predictor import compute_fallback_wait, model_cache, predict_wait_mins
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_ml_cold_start_latency_and_retraining_no_regression(api_client):
    # 1. Cold-start fallback (< 30 logs)
    est, mode = predict_wait_mins(
        queue_id="00000000-0000-0000-0000-000000000999",
        people_ahead=6,
        active_counters=2,
        service_type_code=0,
        default_service_mins=5.0,
        rolling_avg_service_mins=5.0,
        completed_logs_count=10,
    )
    assert mode == "COLD_START"
    assert est == compute_fallback_wait(6, 2, 5.0) == 15.0

    # 2. Owner trains queue model on seeded clean 50 logs
    owner = await login_as(api_client, "owner@nexq.app")
    dash = (await api_client.get("/api/v1/owner/dashboard", headers=owner["headers"])).json()
    q1_id = dash["queues"][0]["queue_id"]

    rt1 = await api_client.post(
        f"/api/v1/owner/queues/{q1_id}/retrain", headers=owner["headers"]
    )
    assert rt1.status_code == 200, rt1.text
    d1 = rt1.json()
    assert d1["deployed"] is True
    assert len(d1["candidates_evaluated"]) == 3

    model_path = model_cache.model_file_path(q1_id)
    assert model_path.exists()
    sha_before = hashlib.sha256(model_path.read_bytes()).hexdigest()

    # 3. 100 consecutive predictions -> p99 < 5 ms
    predict_wait_mins(q1_id, 4, 2, 0, 6.0, 6.0, 50)
    latencies = []
    for i in range(100):
        t0 = time.perf_counter()
        _, pred_mode = predict_wait_mins(q1_id, (i % 15) + 1, 2, 0, 6.0, 6.0, 50)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        assert pred_mode == "MODEL"
    assert float(np.percentile(latencies, 99)) < 5.0

    # 4. Inject noisy logs worsening MAE -> deployed .joblib MUST NOT be overwritten
    rng = random.Random(123)
    async with get_pool().connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT business_id FROM queues WHERE queue_id = %s", (q1_id,))
            biz_id = (await cur.fetchone())["business_id"]
            await cur.execute("SELECT customer_id FROM customer_profiles LIMIT 1")
            cust_id = (await cur.fetchone())["customer_id"]
            for _ in range(60):
                await cur.execute(
                    """
                    INSERT INTO service_logs_and_feedback (
                        queue_id, customer_id, business_id,
                        actual_wait_mins, actual_service_mins,
                        people_ahead_at_join, active_counters_at_join,
                        service_type_code, hour_of_day, day_of_week,
                        rolling_avg_service_mins
                    ) VALUES (%s, %s, %s, %s, 6.0, %s, 2, 0, %s, %s, 6.0);
                    """,
                    (
                        q1_id,
                        cust_id,
                        biz_id,
                        rng.uniform(1.0, 50.0),
                        rng.randint(1, 15),
                        rng.randint(9, 19),
                        rng.randint(0, 6),
                    ),
                )
        await conn.commit()

    rt2 = await api_client.post(
        f"/api/v1/owner/queues/{q1_id}/retrain", headers=owner["headers"]
    )
    assert rt2.status_code == 200
    assert rt2.json()["deployed"] is False
    assert hashlib.sha256(model_path.read_bytes()).hexdigest() == sha_before
