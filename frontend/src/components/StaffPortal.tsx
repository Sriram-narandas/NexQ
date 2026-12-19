import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Html5Qrcode } from "html5-qrcode";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  PauseCircle,
  PlayCircle,
  QrCode,
  UserCheck,
  UserX,
  Zap,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type { CounterStatus, StaffWorkspace } from "../types";

interface StaffPortalProps {
  token: string;
  businessId?: string;
}

export function StaffPortal({ token, businessId }: StaffPortalProps) {
  const { t } = useTranslation();
  const [workspace, setWorkspace] = useState<StaffWorkspace | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [manualToken, setManualToken] = useState("");
  const [qrResult, setQrResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [cameraActive, setCameraActive] = useState(false);
  const scannerRef = useRef<Html5Qrcode | null>(null);

  const loadWorkspace = async () => {
    try {
      const ws = await api.staffWorkspace(token, businessId);
      setWorkspace(ws);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load staff workspace.");
    }
  };

  useEffect(() => {
    void loadWorkspace();
    const timer = window.setInterval(() => void loadWorkspace(), 5000);
    return () => {
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, businessId]);

  useEffect(() => {
    return () => {
      if (scannerRef.current?.isScanning) {
        void scannerRef.current.stop().catch(() => {});
      }
    };
  }, []);

  const verifyQrString = async (qrToken: string) => {
    if (!qrToken.trim()) return;
    setBusy(true);
    setQrResult(null);
    try {
      const res = await api.verifyQR(token, qrToken.trim());
      setQrResult({
        ok: true,
        text: `VERIFIED: ${res.customer_name} (${res.ticket_id ?? res.appointment_id}) · +${res.points_awarded} pts · Streak: ${res.on_time_streak}`,
      });
      setManualToken("");
      await loadWorkspace();
    } catch (err) {
      setQrResult({
        ok: false,
        text:
          err instanceof ApiError
            ? `REJECTED (${err.code}): ${err.message}`
            : "QR verification failed.",
      });
    } finally {
      setBusy(false);
    }
  };

  const toggleCameraScanner = async () => {
    if (cameraActive) {
      if (scannerRef.current?.isScanning) {
        await scannerRef.current.stop().catch(() => {});
      }
      setCameraActive(false);
      return;
    }

    setError(null);
    try {
      const html5Qr = new Html5Qrcode("nexq-qr-reader");
      scannerRef.current = html5Qr;
      await html5Qr.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (decodedText) => {
          void verifyQrString(decodedText);
          void html5Qr.stop().catch(() => {});
          setCameraActive(false);
        },
        () => {
          // ignore per-frame scan miss
        }
      );
      setCameraActive(true);
    } catch {
      setError("Webcam access unavailable or permission denied. Use the manual QR token verifier below.");
      setCameraActive(false);
    }
  };

  const handleCounterStatus = async (counterId: number, status: CounterStatus) => {
    setBusy(true);
    setError(null);
    try {
      await api.updateCounterStatus(token, counterId, status);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update counter status.");
    } finally {
      setBusy(false);
    }
  };

  const handleCounterAction = async (
    counterId: number,
    action: "call-next" | "complete" | "no-show"
  ) => {
    setBusy(true);
    setError(null);
    try {
      if (action === "call-next") await api.callNext(token, counterId);
      else if (action === "complete") await api.completeTicket(token, counterId);
      else await api.markNoShow(token, counterId);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Counter operation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleGatekeeper = async (queueId: string, isPaused: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await api.toggleGatekeeper(token, queueId, isPaused);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gatekeeper update failed.");
    } finally {
      setBusy(false);
    }
  };

  if (!workspace) {
    return <div className="card">Loading Staff Counter Portal...</div>;
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <span className="badge badge-blue">{workspace.business.category}</span>
          <h3 style={{ margin: "6px 0 0 0" }}>{workspace.business.name} — {t("staff.title")}</h3>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {workspace.queues.map((q) => (
            <button
              key={q.queue_id}
              type="button"
              disabled={busy}
              className={`btn btn-sm ${q.is_gatekeeper_paused ? "btn-success" : "btn-amber"}`}
              onClick={() => void handleGatekeeper(q.queue_id, !q.is_gatekeeper_paused)}
            >
              {q.is_gatekeeper_paused ? <PlayCircle size={14} /> : <PauseCircle size={14} />}
              #{q.queue_number} {q.service_type}:{" "}
              {q.is_gatekeeper_paused ? t("staff.resumeLine") : t("staff.pauseLine")}
            </button>
          ))}
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {/* Counters Grid */}
      <div className="grid-3">
        {workspace.counters.map((c) => (
          <div key={c.counter_id} className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>{c.label}</strong>
              <span
                className={`badge ${
                  c.status === "ACTIVE"
                    ? "badge-green"
                    : c.status === "IDLE"
                      ? "badge-amber"
                      : "badge-red"
                }`}
              >
                {c.status}
              </span>
            </div>

            <div style={{ display: "flex", gap: 6 }}>
              {(["ACTIVE", "IDLE", "CLOSED"] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  disabled={busy || c.status === st}
                  className={`btn btn-sm ${c.status === st ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => void handleCounterStatus(c.counter_id, st)}
                >
                  {st}
                </button>
              ))}
            </div>

            <div style={{ padding: 12, borderRadius: 10, background: "var(--surface-alt)", minHeight: 74 }}>
              {c.current_ticket_id ? (
                <>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span className="mono" style={{ fontSize: 20, fontWeight: 800, color: "var(--primary-dark)" }}>
                      {c.current_ticket_id}
                    </span>
                    {c.current_arrived_verified ? (
                      <span className="badge badge-green">QR Verified</span>
                    ) : (
                      <span className="badge badge-amber">Awaiting QR</span>
                    )}
                  </div>
                  <div style={{ fontSize: 13, fontWeight: 600, marginTop: 4 }}>
                    {c.current_customer_name}
                    {c.current_is_priority_pass && " · Priority"}
                  </div>
                </>
              ) : (
                <div style={{ fontSize: 13, color: "var(--text-muted)" }}>Counter idle — ready for Call Next.</div>
              )}
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy || c.status === "CLOSED" || Boolean(c.current_ticket_id)}
                onClick={() => void handleCounterAction(c.counter_id, "call-next")}
              >
                {t("staff.callNext")}
              </button>
              <button
                type="button"
                className="btn btn-success btn-sm"
                disabled={busy || !c.current_ticket_id}
                onClick={() => void handleCounterAction(c.counter_id, "complete")}
              >
                <UserCheck size={14} /> {t("staff.markCompleted")}
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={busy || !c.current_ticket_id}
                onClick={() => void handleCounterAction(c.counter_id, "no-show")}
              >
                <UserX size={14} /> {t("staff.noShow")}
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="grid-2">
        {/* Live Waiting Line */}
        <div className="card">
          <h4 style={{ margin: "0 0 12px 0" }}>
            {t("staff.waitingBoard")} ({workspace.waiting_tickets.length})
          </h4>
          {workspace.waiting_tickets.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No waiting customers.</div>
          ) : (
            <div style={{ display: "grid", gap: 8, maxHeight: 320, overflowY: "auto" }}>
              {workspace.waiting_tickets.map((tk) => (
                <div
                  key={tk.ticket_id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    padding: "9px 12px",
                    borderRadius: 10,
                    background: "var(--surface-alt)",
                    border: "1px solid var(--border)",
                  }}
                >
                  <div>
                    <span className="mono" style={{ fontWeight: 700, marginRight: 8 }}>
                      #{tk.position_in_line} {tk.ticket_id}
                    </span>
                    <span style={{ fontSize: 13, fontWeight: 600 }}>{tk.customer_name}</span>
                    <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{tk.service_type}</div>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    {tk.is_priority_pass && (
                      <span className="badge badge-purple"><Zap size={11} /> Priority</span>
                    )}
                    {tk.arrived_verified && <span className="badge badge-green">QR OK</span>}
                    <span className="badge badge-slate">~{tk.est_wait_mins}m</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Cryptographic QR Scanner */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h4 style={{ margin: 0, display: "flex", alignItems: "center", gap: 6 }}>
              <QrCode size={18} color="var(--primary)" /> {t("staff.qrScannerTitle")}
            </h4>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void toggleCameraScanner()}>
              <Camera size={14} /> {cameraActive ? t("staff.stopCamera") : t("staff.startCamera")}
            </button>
          </div>

          <div
            id="nexq-qr-reader"
            style={{
              width: "100%",
              minHeight: cameraActive ? 240 : 0,
              borderRadius: 10,
              overflow: "hidden",
            }}
          />

          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="input mono"
              style={{ fontSize: 12 }}
              placeholder={t("staff.manualTokenPlaceholder")}
              value={manualToken}
              onChange={(e) => setManualToken(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || !manualToken.trim()}
              onClick={() => void verifyQrString(manualToken)}
            >
              {t("staff.verifyToken")}
            </button>
          </div>

          {qrResult && (
            <div className={`alert ${qrResult.ok ? "alert-success" : "alert-error"}`}>
              <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                {qrResult.ok ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
                {qrResult.text}
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
