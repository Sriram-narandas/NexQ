import { useEffect, useRef, useState } from "react";
import type { QueueEventEnvelope } from "../types";

function buildWsUrl(queueId: string): string {
  const envWs = import.meta.env.VITE_WS_BASE_URL as string | undefined;
  if (envWs) {
    return `${envWs.replace(/\/$/, "")}/api/v1/ws/queues/${queueId}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/api/v1/ws/queues/${queueId}`;
}

export function useQueueStream(
  queueId: string | null | undefined,
  onEvent: (evt: QueueEventEnvelope) => void
): { connected: boolean } {
  const [connected, setConnected] = useState(false);
  const callbackRef = useRef(onEvent);
  callbackRef.current = onEvent;

  useEffect(() => {
    if (!queueId) {
      setConnected(false);
      return;
    }

    let disposed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;

    const connect = () => {
      if (disposed) return;
      socket = new WebSocket(buildWsUrl(queueId));

      socket.onopen = () => {
        if (disposed) return;
        setConnected(true);
        pingTimer = window.setInterval(() => {
          if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send("ping");
          }
        }, 25000);
      };

      socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as QueueEventEnvelope;
          if (parsed.event !== "pong") {
            callbackRef.current(parsed);
          }
        } catch {
          // ignore malformed messages
        }
      };

      socket.onclose = () => {
        setConnected(false);
        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!disposed) {
          reconnectTimer = window.setTimeout(connect, 2000);
        }
      };

      socket.onerror = () => {
        socket?.close();
      };
    };

    connect();

    return () => {
      disposed = true;
      setConnected(false);
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (pingTimer !== null) window.clearInterval(pingTimer);
      socket?.close();
    };
  }, [queueId]);

  return { connected };
}
