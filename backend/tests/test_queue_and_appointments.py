"""Integration tests for RBAC guards, Priority Pass ordering, Gatekeeper pause, and Appointments."""

from __future__ import annotations

import datetime

import pytest

from tests.conftest import login_as


@pytest.mark.asyncio
async def test_jwt_role_guards(api_client):
    discover = (await api_client.get("/api/v1/discover")).json()
    q_id = discover["businesses"][0]["queues"][0]["queue_id"]

    # Unauthenticated -> 401
    r_unauth = await api_client.post(f"/api/v1/queues/{q_id}/join", json={"is_priority_pass": False})
    assert r_unauth.status_code == 401
    assert r_unauth.json()["error"]["code"] == "UNAUTHORIZED"

    # Staff trying customer join -> 403
    staff = await login_as(api_client, "staff@nexq.app")
    r_staff = await api_client.post(
        f"/api/v1/queues/{q_id}/join",
        json={"is_priority_pass": False},
        headers=staff["headers"],
    )
    assert r_staff.status_code == 403
    assert r_staff.json()["error"]["code"] == "FORBIDDEN"

    # Customer trying owner retrain -> 403
    cust = await login_as(api_client, "customer@nexq.app")
    r_cust = await api_client.post(f"/api/v1/owner/queues/{q_id}/retrain", headers=cust["headers"])
    assert r_cust.status_code == 403


@pytest.mark.asyncio
async def test_priority_pass_ordering_and_called_preservation(api_client):
    discover = (await api_client.get("/api/v1/discover")).json()
    freshmart = next(b for b in discover["businesses"] if "FreshMart" in b["name"])
    q5_id = freshmart["queues"][0]["queue_id"]

    c1 = await login_as(api_client, "customer@nexq.app")
    c2 = await login_as(api_client, "priya@nexq.app")
    c3 = await login_as(api_client, "rahul@nexq.app")
    c4 = await login_as(api_client, "cust12@nexq.app")
    staff = await login_as(api_client, "staff.retail@nexq.app")

    # Join standard c1, standard c2
    t1 = (
        await api_client.post(
            f"/api/v1/queues/{q5_id}/join", json={"is_priority_pass": False}, headers=c1["headers"]
        )
    ).json()["ticket"]
    t2 = (
        await api_client.post(
            f"/api/v1/queues/{q5_id}/join", json={"is_priority_pass": False}, headers=c2["headers"]
        )
    ).json()["ticket"]
    assert t1["ticket_id"].startswith("NQ-5-")
    assert t1["position_in_line"] == 1
    assert t2["position_in_line"] == 2

    # Call Next on FreshMart Counter 1 -> t1 becomes CALLED
    ws = (await api_client.get("/api/v1/staff/workspace", headers=staff["headers"])).json()
    counter1_id = ws["counters"][0]["counter_id"]
    called = await api_client.post(
        f"/api/v1/staff/counters/{counter1_id}/call-next", headers=staff["headers"]
    )
    assert called.status_code == 200
    assert called.json()["ticket"]["ticket_id"] == t1["ticket_id"]

    # Join c3 with Priority Pass -> jumps ahead of WAITING t2, does NOT displace CALLED t1
    t3 = (
        await api_client.post(
            f"/api/v1/queues/{q5_id}/join", json={"is_priority_pass": True}, headers=c3["headers"]
        )
    ).json()["ticket"]
    assert t3["position_in_line"] == 1

    t1_check = (await api_client.get(f"/api/v1/tickets/{t1['ticket_id']}", headers=c1["headers"])).json()["ticket"]
    t2_check = (await api_client.get(f"/api/v1/tickets/{t2['ticket_id']}", headers=c2["headers"])).json()["ticket"]
    assert t1_check["status"] == "CALLED" and t1_check["position_in_line"] == 0
    assert t2_check["position_in_line"] == 2

    # Gatekeeper pause blocks new joins cleanly while existing ticket can still be served
    gk = await api_client.patch(
        f"/api/v1/staff/queues/{q5_id}/gatekeeper",
        json={"is_paused": True},
        headers=staff["headers"],
    )
    assert gk.status_code == 200 and gk.json()["queue"]["is_gatekeeper_paused"] is True

    blocked = await api_client.post(
        f"/api/v1/queues/{q5_id}/join", json={"is_priority_pass": False}, headers=c4["headers"]
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "QUEUE_GATEKEEPER_PAUSED"

    # Existing CALLED ticket t1 can still be completed while Gatekeeper is paused
    comp = await api_client.post(
        f"/api/v1/staff/counters/{counter1_id}/complete", json={}, headers=staff["headers"]
    )
    assert comp.status_code == 200


@pytest.mark.asyncio
async def test_appointment_capacity_locking(api_client):
    discover = (await api_client.get("/api/v1/discover")).json()
    q_id = discover["businesses"][0]["queues"][0]["queue_id"]
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()

    c1 = await login_as(api_client, "customer@nexq.app")
    before = (await api_client.get(f"/api/v1/queues/{q_id}/slots?slot_date={tomorrow}")).json()
    rem_before = before["slots"]["MORNING"]["remaining"]

    appt = await api_client.post(
        "/api/v1/appointments",
        json={"queue_id": q_id, "slot_date": tomorrow, "slot_period": "MORNING", "is_priority_pass": True},
        headers=c1["headers"],
    )
    assert appt.status_code == 201
    assert appt.json()["qr_pass"]["qr_token"].startswith("NEXQ.APPT-")

    after = (await api_client.get(f"/api/v1/queues/{q_id}/slots?slot_date={tomorrow}")).json()
    assert after["slots"]["MORNING"]["remaining"] == rem_before - 1
