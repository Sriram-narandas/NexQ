"""WebSocket live queue event streaming integration test."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_websocket_queue_snapshot_and_live_join_broadcast(fresh_seed):
    with TestClient(app) as client:
        discover = client.get("/api/v1/discover").json()
        freshmart = next(b for b in discover["businesses"] if "FreshMart" in b["name"])
        q5_id = freshmart["queues"][0]["queue_id"]

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "customer@nexq.app", "password": "Password123!"},
        ).json()
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        with client.websocket_connect(f"/api/v1/ws/queues/{q5_id}") as ws:
            init_msg = ws.receive_json()
            assert init_msg["event"] == "queue_updated"
            assert init_msg["data"]["waiting_count"] == 0

            # Trigger remote join and confirm live broadcast arrives over WebSocket
            join = client.post(
                f"/api/v1/queues/{q5_id}/join",
                json={"is_priority_pass": False},
                headers=headers,
            )
            assert join.status_code == 201

            update_msg = ws.receive_json()
            assert update_msg["event"] == "queue_updated"
            assert update_msg["data"]["waiting_count"] == 1

            turn_msg = ws.receive_json()
            assert turn_msg["event"] == "turn_approaching"
            assert turn_msg["data"]["position_in_line"] == 1
