import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import L from "leaflet";
import { Circle, MapContainer, Marker, Popup, TileLayer } from "react-leaflet";
import {
  CalendarClock,
  Clock,
  MapPin,
  PauseCircle,
  Sparkles,
  Star,
  Users,
  Zap,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type {
  AppointmentInfo,
  BusinessCategory,
  BusinessReview,
  BusinessSummary,
  CrowdPin,
  QRPass,
  QueueInfo,
  SectorInfo,
  SlotAvailability,
  TicketInfo,
  UserProfile,
} from "../types";

interface DiscoverMapProps {
  token: string | null;
  user: UserProfile | null;
  onJoinedQueue: (ticket: TicketInfo, qrPass: QRPass) => void;
  onBookedAppointment: (appt: AppointmentInfo, qrPass: QRPass) => void;
  onRequireAuth: () => void;
}

const DEFAULT_CENTER = { lat: 17.385, lng: 78.4867 };

const PIN_COLOR: Record<CrowdPin, string> = {
  GREEN: "#16a34a",
  AMBER: "#d97706",
  RED: "#dc2626",
};

function createCrowdIcon(pin: CrowdPin, waiting: number) {
  return L.divIcon({
    className: "crowd-pin-marker",
    html: `<div class="crowd-pin-bubble" style="background:${PIN_COLOR[pin]}"><span>${waiting}</span></div>`,
    iconSize: [34, 34],
    iconAnchor: [17, 34],
    popupAnchor: [0, -30],
  });
}

export function DiscoverMap({
  token,
  user,
  onJoinedQueue,
  onBookedAppointment,
  onRequireAuth,
}: DiscoverMapProps) {
  const { t } = useTranslation();
  const [center] = useState(DEFAULT_CENTER);
  const [radiusKm, setRadiusKm] = useState(15);
  const [category, setCategory] = useState<BusinessCategory | "">("");
  const [sectors, setSectors] = useState<SectorInfo[]>([]);
  const [openOnly, setOpenOnly] = useState(false);
  const [businesses, setBusinesses] = useState<BusinessSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reviews, setReviews] = useState<BusinessReview[]>([]);
  const [priorityPass, setPriorityPass] = useState(false);
  const [loading, setLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Appointment booking modal state
  const [slotQueue, setSlotQueue] = useState<QueueInfo | null>(null);
  const [slotDate, setSlotDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
  });
  const [slotPeriod, setSlotPeriod] = useState<"MORNING" | "AFTERNOON">("MORNING");
  const [slotPriority, setSlotPriority] = useState(false);
  const [slotsData, setSlotsData] = useState<SlotAvailability | null>(null);

  const loadDiscover = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.discover({
        lat: center.lat,
        lng: center.lng,
        radius_km: radiusKm,
        category,
        open_only: openOnly,
      });
      setBusinesses(data.businesses);
      if (data.businesses.length > 0 && !selectedId) {
        setSelectedId(data.businesses[0].business_id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load venues.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void api
      .getSectors()
      .then((res) => setSectors(res.sectors))
      .catch(() => {});
  }, []);

  useEffect(() => {
    void loadDiscover();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [radiusKm, category, openOnly]);

  const selectedBiz = useMemo(
    () => businesses.find((b) => b.business_id === selectedId) ?? businesses[0] ?? null,
    [businesses, selectedId]
  );

  useEffect(() => {
    if (!selectedBiz) {
      setReviews([]);
      return;
    }
    void api
      .getBusinessDetail(selectedBiz.business_id)
      .then((res) => setReviews(res.recent_reviews))
      .catch(() => setReviews([]));
  }, [selectedBiz?.business_id]);

  useEffect(() => {
    if (!slotQueue) return;
    void api
      .getQueueSlots(slotQueue.queue_id, slotDate)
      .then(setSlotsData)
      .catch(() => setSlotsData(null));
  }, [slotQueue, slotDate]);

  const handleJoin = async (queue: QueueInfo) => {
    if (!token || !user) {
      onRequireAuth();
      return;
    }
    if (user.role !== "CUSTOMER") {
      setError("Sign in as a Customer account to join virtual queues.");
      return;
    }
    setActionBusy(true);
    setError(null);
    try {
      const res = await api.joinQueue(token, queue.queue_id, priorityPass);
      onJoinedQueue(res.ticket, res.qr_pass);
      void loadDiscover();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to join queue.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleBookSlot = async () => {
    if (!slotQueue) return;
    if (!token || !user) {
      onRequireAuth();
      return;
    }
    if (user.role !== "CUSTOMER") {
      setError("Sign in as a Customer account to book appointments.");
      return;
    }
    setActionBusy(true);
    setError(null);
    try {
      const res = await api.bookAppointment(token, {
        queue_id: slotQueue.queue_id,
        slot_date: slotDate,
        slot_period: slotPeriod,
        is_priority_pass: slotPriority,
      });
      setSlotQueue(null);
      onBookedAppointment(res.appointment, res.qr_pass);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to book slot.");
    } finally {
      setActionBusy(false);
    }
  };

  const pinBadge = (pin: CrowdPin) => {
    if (pin === "GREEN") return <span className="badge badge-green">{t("discover.crowdGreen")}</span>;
    if (pin === "AMBER") return <span className="badge badge-amber">{t("discover.crowdAmber")}</span>;
    return <span className="badge badge-red">{t("discover.crowdRed")}</span>;
  };

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {/* Filter Bar */}
      <div className="card" style={{ display: "grid", gap: 10 }}>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              className={`btn btn-sm ${category === "" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setCategory("")}
            >
              {t("discover.allSectors")} ({sectors.reduce((acc, s) => acc + s.venue_count, 0) || businesses.length})
            </button>

            <select
              aria-label="Select business sector"
              className="select"
              style={{ width: 250, padding: "6px 10px", fontWeight: 600 }}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">All Sectors ({sectors.length})</option>
              {sectors.map((s) => (
                <option key={s.sector_code} value={s.sector_code}>
                  {s.display_name} ({s.venue_count}){s.is_custom ? " ★ Custom" : ""}
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600 }}>
              {t("discover.radius")}:
              <select
                className="select"
                style={{ width: 96, padding: "5px 8px" }}
                value={radiusKm}
                onChange={(e) => setRadiusKm(Number(e.target.value))}
              >
                <option value={5}>5 km</option>
                <option value={15}>15 km</option>
                <option value={30}>30 km</option>
              </select>
            </label>

            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, fontWeight: 600, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={openOnly}
                onChange={(e) => setOpenOnly(e.target.checked)}
              />
              {t("discover.openOnly")}
            </label>
          </div>
        </div>

        {/* Scrollable Quick Sector Pills */}
        {sectors.length > 0 && (
          <div style={{ display: "flex", gap: 6, overflowX: "auto", paddingBottom: 4 }}>
            {sectors.map((s) => (
              <button
                key={s.sector_code}
                type="button"
                className={`btn btn-sm ${category === s.sector_code ? "btn-primary" : "btn-secondary"}`}
                style={{ whiteSpace: "nowrap", flexShrink: 0 }}
                onClick={() => setCategory(category === s.sector_code ? "" : s.sector_code)}
              >
                {s.display_name} ({s.venue_count})
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="alert alert-error">
          <span>{error}</span>
          <button type="button" className="btn btn-sm btn-secondary" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      )}

      <div className="grid-2">
        {/* Left: Interactive OpenStreetMap */}
        <div className="card" style={{ padding: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
              <MapPin size={16} color="var(--primary)" /> {t("discover.searchHeading")} ({businesses.length})
            </div>
            <div style={{ display: "flex", gap: 6, fontSize: 11 }}>
              <span className="badge badge-green">● ≤5 &lt;15m</span>
              <span className="badge badge-amber">● 6-15 / 15-35m</span>
              <span className="badge badge-red">● &gt;15 / &gt;35m</span>
            </div>
          </div>

          <MapContainer center={[center.lat, center.lng]} zoom={12} scrollWheelZoom>
            <TileLayer
              attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
            <Circle
              center={[center.lat, center.lng]}
              radius={radiusKm * 1000}
              pathOptions={{ color: "#2563eb", fillColor: "#3b82f6", fillOpacity: 0.05, weight: 1.5 }}
            />
            {businesses.map((b) => (
              <Marker
                key={b.business_id}
                position={[b.lat, b.lng]}
                icon={createCrowdIcon(b.crowd_pin, b.waiting_count)}
                eventHandlers={{
                  click: () => setSelectedId(b.business_id),
                }}
              >
                <Popup>
                  <div style={{ minWidth: 180 }}>
                    <strong>{b.name}</strong>
                    <div style={{ fontSize: 12, color: "#475569", margin: "4px 0" }}>
                      {b.category} · {b.distance_km} km · ★ {b.reputation_score.toFixed(1)}
                    </div>
                    <div style={{ fontSize: 12, fontWeight: 600 }}>
                      {b.waiting_count} {t("discover.waiting")} · ~{b.est_wait_mins} {t("discover.mins")}
                    </div>
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>

          {/* Compact Venue Selector List */}
          <div style={{ marginTop: 12, display: "grid", gap: 8, maxHeight: 280, overflowY: "auto" }}>
            {loading && <div style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading PostGIS venues...</div>}
            {businesses.map((b) => (
              <button
                key={b.business_id}
                type="button"
                onClick={() => setSelectedId(b.business_id)}
                style={{
                  textAlign: "left",
                  padding: "10px 12px",
                  borderRadius: 10,
                  border:
                    selectedBiz?.business_id === b.business_id
                      ? "2px solid var(--primary)"
                      : "1px solid var(--border)",
                  background:
                    selectedBiz?.business_id === b.business_id ? "var(--primary-soft)" : "var(--surface)",
                  cursor: "pointer",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: "var(--text)" }}>{b.name}</div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {b.category} · {b.distance_km} km · {b.operating_hours} · ★ {b.reputation_score.toFixed(1)}
                  </div>
                </div>
                <div style={{ textAlign: "right" }}>
                  {pinBadge(b.crowd_pin)}
                  <div style={{ fontSize: 12, fontWeight: 600, marginTop: 4, color: "var(--text)" }}>
                    {b.waiting_count} {t("discover.waiting")} · {b.est_wait_mins}m
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Right: Selected Venue Queues & Actions */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {!selectedBiz ? (
            <div style={{ color: "var(--text-muted)", fontSize: 14 }}>{t("discover.selectVenuePrompt")}</div>
          ) : (
            <>
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                  <div>
                    <span className="badge badge-blue" style={{ marginBottom: 6 }}>
                      {selectedBiz.category}
                    </span>
                    <h3 style={{ margin: 0, fontSize: 19 }}>{selectedBiz.name}</h3>
                    <div style={{ fontSize: 13, color: "var(--text-muted)", marginTop: 2 }}>
                      {selectedBiz.address}
                    </div>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div style={{ display: "inline-flex", alignItems: "center", gap: 4, fontWeight: 700 }}>
                      <Star size={15} fill="#f59e0b" color="#f59e0b" />
                      {selectedBiz.reputation_score.toFixed(1)}
                      <span style={{ fontSize: 12, color: "var(--text-muted)", fontWeight: 500 }}>
                        ({selectedBiz.total_ratings})
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: selectedBiz.is_open ? "var(--green)" : "var(--red)", fontWeight: 700 }}>
                      {selectedBiz.is_open ? "OPEN" : "CLOSED"} · {selectedBiz.distance_km} km
                    </div>
                  </div>
                </div>
              </div>

              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "9px 12px",
                  borderRadius: 10,
                  background: priorityPass ? "var(--purple-soft)" : "var(--surface-alt)",
                  border: priorityPass ? "1px solid #d8b4fe" : "1px solid var(--border)",
                  fontSize: 13,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                <input
                  type="checkbox"
                  checked={priorityPass}
                  onChange={(e) => setPriorityPass(e.target.checked)}
                />
                <Zap size={15} color="#7c3aed" />
                {t("discover.priorityPass")}
              </label>

              <div style={{ display: "grid", gap: 12 }}>
                {selectedBiz.queues.map((q) => (
                  <div
                    key={q.queue_id}
                    style={{
                      border: "1px solid var(--border)",
                      borderRadius: 12,
                      padding: 14,
                      background: "var(--surface-alt)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 15 }}>
                          #{q.queue_number} · {q.service_type}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--text-muted)", display: "flex", gap: 10, marginTop: 4, flexWrap: "wrap" }}>
                          <span><Users size={12} /> {q.waiting_count} {t("discover.waiting")}</span>
                          <span><Clock size={12} /> {q.est_wait_mins} {t("discover.mins")}</span>
                          <span>{q.active_counters} {t("discover.counters")}</span>
                        </div>
                      </div>
                      {pinBadge(q.crowd_pin)}
                    </div>

                    <div style={{ marginTop: 8, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <span className="badge badge-slate">
                        <Sparkles size={11} />
                        {q.ml_mode === "MODEL"
                          ? `${t("discover.mlModel")}: ${q.ml_algorithm}`
                          : t("discover.coldStart")}
                      </span>
                      {q.is_gatekeeper_paused && (
                        <span className="badge badge-red">
                          <PauseCircle size={11} /> {t("discover.gatekeeperPaused")}
                        </span>
                      )}
                    </div>

                    <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={actionBusy || q.is_gatekeeper_paused}
                        onClick={() => void handleJoin(q)}
                      >
                        {t("discover.joinQueue")}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={actionBusy}
                        onClick={() => setSlotQueue(q)}
                      >
                        <CalendarClock size={14} /> {t("discover.bookSlot")}
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              {reviews.length > 0 && (
                <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
                  <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 8 }}>
                    {t("discover.recentReviews")}
                  </div>
                  <div style={{ display: "grid", gap: 8, maxHeight: 160, overflowY: "auto" }}>
                    {reviews.slice(0, 4).map((rv) => (
                      <div key={rv.log_id} style={{ fontSize: 12, padding: 8, background: "var(--surface-alt)", borderRadius: 8 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 600 }}>
                          <span>{rv.customer_name}</span>
                          <span>{"★".repeat(rv.star_rating)}</span>
                        </div>
                        {rv.comment && <div style={{ color: "var(--text-muted)", marginTop: 2 }}>{rv.comment}</div>}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {/* Advance Slot Booking Modal */}
      {slotQueue && (
        <div className="modal-backdrop" onClick={() => setSlotQueue(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginTop: 0 }}>{t("discover.bookSlot")}</h3>
            <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
              {selectedBiz?.name} — <strong>{slotQueue.service_type}</strong>
            </p>

            <div style={{ display: "grid", gap: 12 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Date</label>
                <input
                  type="date"
                  className="input"
                  value={slotDate}
                  min={new Date().toISOString().slice(0, 10)}
                  onChange={(e) => setSlotDate(e.target.value)}
                />
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                {(["MORNING", "AFTERNOON"] as const).map((period) => {
                  const info = slotsData?.slots[period];
                  return (
                    <button
                      key={period}
                      type="button"
                      className={`btn ${slotPeriod === period ? "btn-primary" : "btn-secondary"}`}
                      style={{ flexDirection: "column", padding: 12 }}
                      onClick={() => setSlotPeriod(period)}
                    >
                      <span>{period === "MORNING" ? "Morning (09:30)" : "Afternoon (14:30)"}</span>
                      <span style={{ fontSize: 11, opacity: 0.9 }}>
                        {info ? `${info.remaining}/${info.capacity} open` : "Checking..."}
                      </span>
                    </button>
                  );
                })}
              </div>

              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 600 }}>
                <input
                  type="checkbox"
                  checked={slotPriority}
                  onChange={(e) => setSlotPriority(e.target.checked)}
                />
                <Zap size={14} color="#7c3aed" /> {t("discover.priorityPass")}
              </label>

              <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", marginTop: 8 }}>
                <button type="button" className="btn btn-secondary" onClick={() => setSlotQueue(null)}>
                  Cancel
                </button>
                <button type="button" className="btn btn-primary" disabled={actionBusy} onClick={() => void handleBookSlot()}>
                  Confirm Slot &amp; QR Pass
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
