"""In-process WebSocket & SSE real-time queue broadcast hub."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import WebSocket


class NotificationHub:
    """Manages WebSocket connections and SSE subscriber queues per queue_id."""

    def __init__(self) -> None:
        self._ws_clients: dict[str, set[WebSocket]] = defaultdict(set)
        self._sse_clients: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)

    async def connect_ws(self, queue_id: UUID | str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._ws_clients[str(queue_id)].add(websocket)

    def disconnect_ws(self, queue_id: UUID | str, websocket: WebSocket) -> None:
        key = str(queue_id)
        self._ws_clients[key].discard(websocket)
        if not self._ws_clients[key]:
            self._ws_clients.pop(key, None)

    def subscribe_sse(self, queue_id: UUID | str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._sse_clients[str(queue_id)].add(q)
        return q

    def unsubscribe_sse(self, queue_id: UUID | str, q: asyncio.Queue[str]) -> None:
        key = str(queue_id)
        self._sse_clients[key].discard(q)
        if not self._sse_clients[key]:
            self._sse_clients.pop(key, None)

    async def publish(
        self,
        queue_id: UUID | str,
        event_type: str,
        data: dict[str, Any],
    ) -> None:
        key = str(queue_id)
        envelope = {
            "event": event_type,
            "queue_id": key,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        payload_text = json.dumps(envelope)

        dead_ws: list[WebSocket] = []
        for ws in list(self._ws_clients.get(key, ())):
            try:
                await ws.send_text(payload_text)
            except Exception:
                dead_ws.append(ws)
        for ws in dead_ws:
            self.disconnect_ws(key, ws)

        sse_frame = f"event: {event_type}\ndata: {payload_text}\n\n"
        for sub_q in list(self._sse_clients.get(key, ())):
            if sub_q.full():
                try:
                    sub_q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                sub_q.put_nowait(sse_frame)
            except asyncio.QueueFull:
                pass

    async def publish_queue_snapshot(
        self,
        queue_id: UUID | str,
        snapshot: dict[str, Any],
    ) -> None:
        await self.publish(queue_id, "queue_updated", snapshot)
        for ticket in snapshot.get("tickets", []):
            if ticket.get("status") == "WAITING" and int(ticket.get("position_in_line", 99)) <= 2:
                await self.publish(
                    queue_id,
                    "turn_approaching",
                    {
                        "ticket_id": ticket["ticket_id"],
                        "customer_id": ticket["customer_id"],
                        "position_in_line": ticket["position_in_line"],
                        "est_wait_mins": ticket["est_wait_mins"],
                    },
                )


notification_hub = NotificationHub()
