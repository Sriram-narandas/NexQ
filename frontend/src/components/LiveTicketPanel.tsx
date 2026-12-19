import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { QRCodeSVG } from "qrcode.react";
import {
  BellRing,
  CheckCircle2,
  Copy,
  LogOut,
  Star,
  Volume2,
  Zap,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type { AppointmentInfo, TicketInfo } from "../types";
import { playTurnChime } from "../utils/audioChime";

interface LiveTicketPanelProps {
  token: string;
  tickets: TicketInfo[];
  appointments: AppointmentInfo[];
  wsConnected: boolean;
  feedbackTicket: TicketInfo | null;
  onDismissFeedback: () => void;
  onRefresh: () => Promise<void>;
  onOpenFeedback: (ticket: TicketInfo) => void;
}

export function LiveTicketPanel({
  token,
  tickets,
  appointments,
  wsConnected,
  feedbackTicket,
  onDismissFeedback,
  onRefresh,
  onOpenFeedback,
}: LiveTicketPanelProps) {
  const { t } = useTranslation();
  const [copiedToken, setCopiedToken] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [feedbackSuccess, setFeedbackSuccess] = useState<string | null>(null);

  const activeTicket =
    tickets.find((tk) => tk.status === "CALLED" || tk.status === "WAITING") ??
    tickets[0] ??
    null;

  useEffect(() => {
    setRating(5);
    setComment("");
  }, [feedbackTicket?.ticket_id]);

  const handleCopy = async (qrToken: string) => {
    await navigator.clipboard.writeText(qrToken).catch(() => {});
    setCopiedToken(qrToken);
    window.setTimeout(() => setCopiedToken(null), 1800);
  };

  const handleLeave = async (ticketId: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.leaveTicket(token, ticketId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to leave queue.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelAppt = async (apptId: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.cancelAppointment(token, apptId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to cancel appointment.");
    } finally {
      setBusy(false);
    }
  };

  const handleFeedbackSubmit = async () => {
    if (!feedbackTicket) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.submitFeedback(token, {
        ticket_id: feedbackTicket.ticket_id,
        star_rating: rating,
        comment,
      });
      setFeedbackSuccess(
        `+${res.points_awarded} loyalty pts credited! Business rating updated to ★ ${res.business_reputation_score.toFixed(1)}`
      );
      onDismissFeedback();
      await onRefresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Feedback submission failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {error && <div className="alert alert-error">{error}</div>}
      {feedbackSuccess && (
        <div className="alert alert-success">
          <span>{feedbackSuccess}</span>
          <button type="button" className="btn btn-sm btn-secondary" onClick={() => setFeedbackSuccess(null)}>
            OK
          </button>
        </div>
      )}

      {!activeTicket ? (
        <div className="card" style={{ textAlign: "center", padding: 36, color: "var(--text-muted)" }}>
          {t("ticket.noActive")}
        </div>
      ) : (
        <div className="grid-2">
          {/* Active Ticket Live Status Card */}
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <span className="badge badge-blue">
                {wsConnected ? t("nav.liveWs") : t("nav.offlineWs")}
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                {activeTicket.is_priority_pass && (
                  <span className="badge badge-purple">
                    <Zap size={12} /> Priority Pass
                  </span>
                )}
                <span
                  className={`badge ${
                    activeTicket.status === "CALLED"
                      ? "badge-green"
                      : activeTicket.status === "WAITING"
                        ? "badge-amber"
                        : "badge-slate"
                  }`}
                >
                  {activeTicket.status}
                </span>
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, color: "var(--text-muted)", fontWeight: 600 }}>
                {t("ticket.activeTicket")}
              </div>
              <div className="mono" style={{ fontSize: 34, fontWeight: 800, color: "var(--primary-dark)" }}>
                {activeTicket.ticket_id}
              </div>
              <div style={{ fontWeight: 700, fontSize: 16 }}>{activeTicket.business_name}</div>
              <div style={{ fontSize: 13, color: "var(--text-muted)" }}>{activeTicket.service_type}</div>
            </div>

            {activeTicket.status === "WAITING" && activeTicket.position_in_line <= 2 && (
              <div className="alert alert-warn">
                <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <BellRing size={16} /> {t("ticket.turnApproachingBanner")}
                </span>
              </div>
            )}

            {activeTicket.status === "CALLED" && (
              <div className="alert alert-success">
                <span style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700 }}>
                  <BellRing size={16} /> {t("ticket.counterAssigned")}:{" "}
                  {activeTicket.counter_label ?? `Counter #${activeTicket.counter_id ?? 1}`}
                </span>
              </div>
            )}

            <div className="grid-3">
              <div style={{ padding: 12, background: "var(--surface-alt)", borderRadius: 10 }}>
                <div className="kpi-label">{t("ticket.position")}</div>
                <div className="kpi-value">
                  {activeTicket.status === "WAITING" ? `#${activeTicket.position_in_line}` : "—"}
                </div>
              </div>
              <div style={{ padding: 12, background: "var(--surface-alt)", borderRadius: 10 }}>
                <div className="kpi-label">{t("ticket.estWait")}</div>
                <div className="kpi-value">
                  {activeTicket.status === "WAITING" ? `${activeTicket.est_wait_mins}m` : "0m"}
                </div>
              </div>
              <div style={{ padding: 12, background: "var(--surface-alt)", borderRadius: 10 }}>
                <div className="kpi-label">{t("ticket.status")}</div>
                <div style={{ fontWeight: 700, fontSize: 15, marginTop: 6 }}>{activeTicket.status}</div>
              </div>
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => playTurnChime("approaching")}
              >
                <Volume2 size={14} /> {t("ticket.testChime")}
              </button>
              {activeTicket.status === "WAITING" && (
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => void handleLeave(activeTicket.ticket_id)}
                >
                  <LogOut size={14} /> {t("ticket.leaveQueue")}
                </button>
              )}
              {activeTicket.status === "COMPLETED" && !activeTicket.submitted_rating && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onOpenFeedback(activeTicket)}
                >
                  <Star size={14} /> {t("ticket.rateVisit")}
                </button>
              )}
            </div>
          </div>

          {/* Single-Use Cryptographic QR Pass */}
          <div className="card" style={{ display: "flex", flexDirection: "column", alignItems: "center", textAlign: "center", gap: 12 }}>
            <div style={{ fontWeight: 700, fontSize: 15 }}>{t("ticket.qrPassTitle")}</div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{t("ticket.qrPassHint")}</div>

            {activeTicket.qr_pass ? (
              <>
                <div
                  style={{
                    padding: 16,
                    background: "#ffffff",
                    borderRadius: 14,
                    border: "1px solid var(--border)",
                    opacity: activeTicket.qr_pass.is_used ? 0.5 : 1,
                  }}
                >
                  <QRCodeSVG value={activeTicket.qr_pass.qr_token} size={184} level="M" />
                </div>

                <div>
                  {activeTicket.arrived_verified || activeTicket.qr_pass.is_used ? (
                    <span className="badge badge-green">
                      <CheckCircle2 size={13} /> {t("ticket.qrVerified")}
                    </span>
                  ) : (
                    <span className="badge badge-blue">{t("ticket.qrPending")}</span>
                  )}
                </div>

                <div
                  className="mono"
                  style={{
                    fontSize: 11,
                    background: "var(--surface-alt)",
                    padding: "6px 10px",
                    borderRadius: 8,
                    maxWidth: "100%",
                    overflowWrap: "anywhere",
                    border: "1px solid var(--border)",
                  }}
                >
                  {activeTicket.qr_pass.qr_token}
                </div>

                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => void handleCopy(activeTicket.qr_pass!.qr_token)}
                >
                  <Copy size={13} />{" "}
                  {copiedToken === activeTicket.qr_pass.qr_token ? t("ticket.copied") : t("ticket.copyToken")}
                </button>
              </>
            ) : (
              <div style={{ color: "var(--text-muted)", fontSize: 13 }}>No QR pass attached.</div>
            )}
          </div>
        </div>
      )}

      {/* Ticket History */}
      {tickets.length > 1 && (
        <div className="card">
          <h4 style={{ margin: "0 0 10px 0" }}>Recent Tickets</h4>
          <div style={{ display: "grid", gap: 8 }}>
            {tickets.slice(0, 6).map((tk) => (
              <div
                key={tk.ticket_id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "8px 12px",
                  borderRadius: 10,
                  background: "var(--surface-alt)",
                  flexWrap: "wrap",
                  gap: 8,
                }}
              >
                <div>
                  <span className="mono" style={{ fontWeight: 700, marginRight: 8 }}>
                    {tk.ticket_id}
                  </span>
                  <span style={{ fontSize: 13 }}>{tk.business_name} · {tk.service_type}</span>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <span className="badge badge-slate">{tk.status}</span>
                  {tk.status === "COMPLETED" && !tk.submitted_rating && (
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => onOpenFeedback(tk)}>
                      <Star size={12} /> {t("ticket.rateVisit")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Advance Appointments */}
      <div className="card">
        <h4 style={{ margin: "0 0 12px 0" }}>{t("ticket.appointmentsTitle")}</h4>
        {appointments.length === 0 ? (
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No advance appointments booked yet.</div>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            {appointments.map((ap) => (
              <div
                key={ap.appointment_id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: 12,
                  border: "1px solid var(--border)",
                  borderRadius: 12,
                  flexWrap: "wrap",
                  gap: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 700 }}>{ap.business_name}</div>
                  <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
                    {ap.service_type} · {ap.slot_date} ({ap.slot_period})
                    {ap.is_priority_pass && " · Priority Pass"}
                  </div>
                  <span className={`badge ${ap.status === "CHECKED_IN" ? "badge-green" : "badge-blue"}`} style={{ marginTop: 6 }}>
                    {ap.status}
                  </span>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  {ap.qr_pass && ap.status === "BOOKED" && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => void handleCopy(ap.qr_pass!.qr_token)}
                    >
                      <Copy size={12} /> {copiedToken === ap.qr_pass.qr_token ? t("ticket.copied") : t("ticket.copyToken")}
                    </button>
                  )}
                  {ap.status === "BOOKED" && (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={busy}
                      onClick={() => void handleCancelAppt(ap.appointment_id)}
                    >
                      {t("ticket.cancelAppointment")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Post-Visit 5-Star Feedback Modal */}
      {feedbackTicket && (
        <div className="modal-backdrop" onClick={onDismissFeedback}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginTop: 0 }}>{t("ticket.rateVisit")}</h3>
            <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
              {feedbackTicket.business_name} · <span className="mono">{feedbackTicket.ticket_id}</span>
            </p>
            <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
              {[1, 2, 3, 4, 5].map((star) => (
                <button
                  key={star}
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setRating(star)}
                  style={{ padding: "8px 12px" }}
                >
                  <Star
                    size={20}
                    fill={star <= rating ? "#f59e0b" : "none"}
                    color={star <= rating ? "#f59e0b" : "#94a3b8"}
                  />
                </button>
              ))}
            </div>
            <textarea
              className="textarea"
              rows={3}
              placeholder={t("ticket.commentPlaceholder")}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 14 }}>
              <button type="button" className="btn btn-secondary" onClick={onDismissFeedback}>
                Later
              </button>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void handleFeedbackSubmit()}>
                {t("ticket.submitRating")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
