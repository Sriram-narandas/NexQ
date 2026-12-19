"""WebSocket and Server-Sent Events (SSE) endpoints for live queue updates."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from psycopg import AsyncConnection

from app.db import get_db, get_pool
from app.modules.notifications.hub import notification_hub
from app.modules.queue.service import recalculate_queue_positions

router = APIRouter(prefix="/api/v1", tags=["Real-Time Notifications"])


@router.websocket("/ws/queues/{queue_id}")
async def queue_websocket(websocket: WebSocket, queue_id: UUID) -> None:
    await notification_hub.connect_ws(queue_id, websocket)
    try:
        async with get_pool().connection() as conn:
            async with conn.cursor() as cur:
                snapshot = await recalculate_queue_positions(cur, queue_id)
            await conn.commit()
        initial_msg = {
            "event": "queue_updated",
            "queue_id": str(queue_id),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": snapshot,
        }
        await websocket.send_text(json.dumps(initial_msg))

        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text(
                    json.dumps(
                        {
                            "event": "pong",
                            "queue_id": str(queue_id),
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "data": {},
                        }
                    )
                )
    except WebSocketDisconnect:
        notification_hub.disconnect_ws(queue_id, websocket)
    except Exception:
        notification_hub.disconnect_ws(queue_id, websocket)


@router.get("/sse/queues/{queue_id}")
async def queue_sse(
    queue_id: UUID,
    conn: AsyncConnection = Depends(get_db),
) -> StreamingResponse:
    async with conn.cursor() as cur:
        snapshot = await recalculate_queue_positions(cur, queue_id)
    await conn.commit()

    sub_q = notification_hub.subscribe_sse(queue_id)

    async def event_stream() -> AsyncIterator[str]:
        try:
            init_envelope = {
                "event": "queue_updated",
                "queue_id": str(queue_id),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": snapshot,
            }
            yield f"event: queue_updated\ndata: {json.dumps(init_envelope)}\n\n"
            while True:
                try:
                    frame = await asyncio.wait_for(sub_q.get(), timeout=20.0)
                    yield frame
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            notification_hub.unsubscribe_sse(queue_id, sub_q)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
