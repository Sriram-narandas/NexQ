"""Security and concurrency tests: QR replay, 50-way QR race, and multi-counter SKIP LOCKED."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.db import get_pool
from app.security import sign_qr_token
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_single_use_qr_replay_and_50_concurrent_scan_race(api_client):
    cust = await login_as(api_client, "customer@nexq.app")
    staff = await login_as(api_client, "staff@nexq.app")

    ws = (await api_client.get("/api/v1/staff/workspace", headers=staff["headers"])).json()
    q1_id = ws["queues"][0]["queue_id"]

    join_res = await api_client.post(
        f"/api/v1/queues/{q1_id}/join",
        json={"is_priority_pass": False},
        headers=cust["headers"],
    )
    assert join_res.status_code == 201
    qr_token = join_res.json()["qr_pass"]["qr_token"]
    initial_pts = cust["user"]["loyalty_points"]

    # Tampered signature -> 401
    tampered_resp = await api_client.post(
        "/api/v1/qr/verify",
        json={"qr_token": qr_token[:-4] + "ffff"},
        headers=staff["headers"],
    )
    assert tampered_resp.status_code == 401
    assert tampered_resp.json()["error"]["code"] == "QR_INVALID_SIGNATURE"

    # Expired token -> 401
    expired_tok, _ = sign_qr_token(
        join_res.json()["ticket"]["ticket_id"],
        q1_id,
        datetime.now(timezone.utc) - timedelta(minutes=5),
        get_settings().SECRET_KEY,
    )
    expired_resp = await api_client.post(
        "/api/v1/qr/verify",
        json={"qr_token": expired_tok},
        headers=staff["headers"],
    )
    assert expired_resp.status_code == 401
    assert expired_resp.json()["error"]["code"] == "QR_EXPIRED"

    # 50 concurrent verification calls on the exact same valid single-use QR pass
    results = await asyncio.gather(
        *[
            api_client.post("/api/v1/qr/verify", json={"qr_token": qr_token}, headers=staff["headers"])
            for _ in range(50)
        ]
    )
    statuses = [r.status_code for r in results]
    assert statuses.count(200) == 1, f"Expected exactly 1 success, got {statuses.count(200)}"
    assert statuses.count(401) == 49, f"Expected 49 replay rejections, got {statuses.count(401)}"

    # Verify points were credited strictly once (+10)
    me = (await api_client.get("/api/v1/auth/me", headers=cust["headers"])).json()["user"]
    assert me["loyalty_points"] == initial_pts + 10


@pytest.mark.asyncio
async def test_concurrent_multi_counter_call_next_and_feedback_reputation(api_client):
    staff = await login_as(api_client, "staff@nexq.app")
    cust = await login_as(api_client, "customer@nexq.app")
    c_extra = await login_as(api_client, "cust15@nexq.app")

    ws = (await api_client.get("/api/v1/staff/workspace", headers=staff["headers"])).json()
    q1_id = ws["queues"][0]["queue_id"]
    q1_counters = [c for c in ws["counters"] if c["queue_id"] == q1_id]

    # Ensure 3rd counter on Apollo OPD is ACTIVE and add 2 more customers so >= 4 waiting
    await api_client.patch(
        f"/api/v1/staff/counters/{q1_counters[2]['counter_id']}/status",
        json={"status": "ACTIVE"},
        headers=staff["headers"],
    )
    j_cust = (
        await api_client.post(
            f"/api/v1/queues/{q1_id}/join", json={"is_priority_pass": False}, headers=cust["headers"]
        )
    ).json()["ticket"]
    await api_client.post(
        f"/api/v1/queues/{q1_id}/join", json={"is_priority_pass": False}, headers=c_extra["headers"]
    )

    # Fire 3 concurrent Call Next calls across 3 counters simultaneously
    r1, r2, r3 = await asyncio.gather(
        *[
            api_client.post(
                f"/api/v1/staff/counters/{c['counter_id']}/call-next", headers=staff["headers"]
            )
            for c in q1_counters
        ]
    )
    assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 200
    claimed = [
        r1.json()["ticket"]["ticket_id"],
        r2.json()["ticket"]["ticket_id"],
        r3.json()["ticket"]["ticket_id"],
    ]
    assert len(set(claimed)) == 3, f"Duplicate ticket claimed across counters: {claimed}"

    # Complete customer's ticket if among the 3, otherwise complete counter 1 & call next
    target_cid = None
    for resp, c in zip((r1, r2, r3), q1_counters):
        if resp.json()["ticket"]["ticket_id"] == j_cust["ticket_id"]:
            target_cid = c["counter_id"]
    if target_cid is None:
        await api_client.post(
            f"/api/v1/staff/counters/{q1_counters[0]['counter_id']}/complete",
            json={},
            headers=staff["headers"],
        )
        nxt = await api_client.post(
            f"/api/v1/staff/counters/{q1_counters[0]['counter_id']}/call-next",
            headers=staff["headers"],
        )
        assert nxt.json()["ticket"]["ticket_id"] == j_cust["ticket_id"]
        target_cid = q1_counters[0]["counter_id"]

    comp = await api_client.post(
        f"/api/v1/staff/counters/{target_cid}/complete", json={}, headers=staff["headers"]
    )
    assert comp.status_code == 200

    # Verify ServiceLog created and EWMA updated, then submit 5-star feedback (+10 pts)
    async with get_pool().connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT actual_wait_mins, actual_service_mins FROM service_logs_and_feedback WHERE ticket_id = %s",
                (j_cust["ticket_id"],),
            )
            log_row = await cur.fetchone()
            assert log_row is not None and log_row["actual_service_mins"] > 0

    fb = await api_client.post(
        "/api/v1/feedback",
        json={"ticket_id": j_cust["ticket_id"], "star_rating": 5, "comment": "Excellent flow"},
        headers=cust["headers"],
    )
    assert fb.status_code == 200
    assert fb.json()["points_awarded"] == 10
    assert 1.0 <= fb.json()["business_reputation_score"] <= 5.0
