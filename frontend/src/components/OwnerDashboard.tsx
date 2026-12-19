import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { BrainCircuit, Building2, PlusCircle, RefreshCw, ShieldAlert, Star, Tags } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { OwnerDashboard as OwnerDashboardData, RetrainResult, SectorInfo } from "../types";

interface OwnerDashboardProps {
  token: string;
}

export function OwnerDashboard({ token }: OwnerDashboardProps) {
  const { t } = useTranslation();
  const [data, setData] = useState<OwnerDashboardData | null>(null);
  const [sectors, setSectors] = useState<SectorInfo[]>([]);
  const [retrainingId, setRetrainingId] = useState<string | null>(null);
  const [lastRetrain, setLastRetrain] = useState<Record<string, RetrainResult>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Dynamic Sector Builder state
  const [newSectorName, setNewSectorName] = useState("");
  const [newSectorMins, setNewSectorMins] = useState(6);
  const [savingSector, setSavingSector] = useState(false);

  // Dynamic Business & Queue Builder state
  const [showAddVenue, setShowAddVenue] = useState(false);
  const [bizName, setBizName] = useState("");
  const [bizSectorChoice, setBizSectorChoice] = useState("HOSPITAL");
  const [bizCustomSector, setBizCustomSector] = useState("");
  const [bizAddress, setBizAddress] = useState("Banjara Hills, Hyderabad");
  const [bizLat, setBizLat] = useState(17.3925);
  const [bizLng, setBizLng] = useState(78.484);
  const [bizHours, setBizHours] = useState("09:00 - 20:00");
  const [bizService, setBizService] = useState("General Walk-In Desk");
  const [bizDefaultMins, setBizDefaultMins] = useState(6);
  const [bizCounters, setBizCounters] = useState(2);
  const [savingBiz, setSavingBiz] = useState(false);

  const loadDashboard = async () => {
    try {
      const [dashRes, secRes] = await Promise.all([
        api.ownerDashboard(token),
        api.getSectors(),
      ]);
      setData(dashRes);
      setSectors(secRes.sectors);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load owner dashboard.");
    }
  };

  useEffect(() => {
    void loadDashboard();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const handleRetrain = async (queueId: string) => {
    setRetrainingId(queueId);
    setError(null);
    try {
      const res = await api.retrainQueueModel(token, queueId);
      setLastRetrain((prev) => ({ ...prev, [queueId]: res }));
      await loadDashboard();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "ML retraining failed.");
    } finally {
      setRetrainingId(null);
    }
  };

  const handleCreateSector = async (e: FormEvent) => {
    e.preventDefault();
    if (!newSectorName.trim()) return;
    setSavingSector(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.createSector(token, {
        name: newSectorName.trim(),
        default_service_mins: newSectorMins,
      });
      setNotice(`Added dynamic sector "${res.sector.display_name}" (${res.sector.sector_code}). It is now available in Discover Map & Venue creation.`);
      setNewSectorName("");
      setBizSectorChoice(res.sector.sector_code);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create sector.");
    } finally {
      setSavingSector(false);
    }
  };

  const handleCreateBusiness = async (e: FormEvent) => {
    e.preventDefault();
    const sectorName =
      bizSectorChoice === "__CUSTOM__" ? bizCustomSector.trim() : bizSectorChoice;
    if (!sectorName) {
      setError("Please specify a sector name.");
      return;
    }
    setSavingBiz(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.createBusiness(token, {
        name: bizName,
        sector_name: sectorName,
        address: bizAddress,
        lat: bizLat,
        lng: bizLng,
        operating_hours: bizHours,
        service_type: bizService,
        default_service_mins: bizDefaultMins,
        num_counters: bizCounters,
      });
      setNotice(
        `Created venue "${res.business.name}" in sector ${res.sector_code} with Queue #${res.queue.queue_number} (${res.queue.service_type}).`
      );
      setBizName("");
      setBizCustomSector("");
      setShowAddVenue(false);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create business.");
    } finally {
      setSavingBiz(false);
    }
  };

  if (!data) return <div className="card">Loading Owner Dashboard...</div>;

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <h3 style={{ margin: 0 }}>{t("owner.title")}</h3>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setShowAddVenue((prev) => !prev)}
        >
          <PlusCircle size={15} /> {showAddVenue ? "Close Venue Builder" : "Add Business / Custom Sector"}
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {notice && (
        <div className="alert alert-success">
          <span>{notice}</span>
          <button type="button" className="btn btn-sm btn-secondary" onClick={() => setNotice(null)}>
            OK
          </button>
        </div>
      )}

      {/* Dynamic Sector & Venue Creator */}
      <div className="grid-2">
        <form onSubmit={handleCreateSector} className="card" style={{ display: "grid", gap: 10 }}>
          <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
            <Tags size={16} color="var(--primary)" /> Add New Sector Dynamically ({sectors.length} active)
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ flex: 2, minWidth: 180 }}
              required
              placeholder="e.g. EV Charging Hub, Blood Bank, Coworking..."
              value={newSectorName}
              onChange={(e) => setNewSectorName(e.target.value)}
            />
            <input
              className="input"
              type="number"
              min={1}
              max={120}
              step="0.5"
              style={{ width: 110 }}
              title="Default service mins"
              value={newSectorMins}
              onChange={(e) => setNewSectorMins(Number(e.target.value))}
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={savingSector}>
              <PlusCircle size={14} /> Add Sector
            </button>
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", maxHeight: 74, overflowY: "auto" }}>
            {sectors.map((s) => (
              <span key={s.sector_code} className={`badge ${s.is_custom ? "badge-purple" : "badge-slate"}`}>
                {s.display_name} ({s.venue_count})
              </span>
            ))}
          </div>
        </form>

        <div className="card" style={{ display: "grid", gap: 8 }}>
          <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
            <Building2 size={16} color="var(--green)" /> Your Managed Venues ({data.businesses.length})
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", maxHeight: 110, overflowY: "auto" }}>
            {data.businesses.map((b) => (
              <div
                key={b.business_id}
                style={{
                  padding: "6px 10px",
                  borderRadius: 10,
                  border: "1px solid var(--border)",
                  background: "var(--surface-alt)",
                  fontSize: 12,
                }}
              >
                <strong>{b.name}</strong>{" "}
                <span className="badge badge-blue" style={{ marginLeft: 4 }}>{b.category}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {showAddVenue && (
        <form onSubmit={handleCreateBusiness} className="card" style={{ display: "grid", gap: 12 }}>
          <h4 style={{ margin: 0 }}>Create New Venue, Queue &amp; Counters</h4>
          <div className="grid-3">
            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Venue Name</label>
              <input
                className="input"
                required
                placeholder="e.g. GreenGrid EV Fast Charge"
                value={bizName}
                onChange={(e) => setBizName(e.target.value)}
              />
            </div>

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Sector</label>
              <select
                className="select"
                value={bizSectorChoice}
                onChange={(e) => setBizSectorChoice(e.target.value)}
              >
                {sectors.map((s) => (
                  <option key={s.sector_code} value={s.sector_code}>
                    {s.display_name} ({s.sector_code})
                  </option>
                ))}
                <option value="__CUSTOM__">+ Create New Custom Sector...</option>
              </select>
            </div>

            {bizSectorChoice === "__CUSTOM__" ? (
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Custom Sector Name</label>
                <input
                  className="input"
                  required
                  placeholder="e.g. EV Charging Hub"
                  value={bizCustomSector}
                  onChange={(e) => setBizCustomSector(e.target.value)}
                />
              </div>
            ) : (
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>Operating Hours</label>
                <input
                  className="input"
                  value={bizHours}
                  onChange={(e) => setBizHours(e.target.value)}
                />
              </div>
            )}

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Address</label>
              <input
                className="input"
                required
                value={bizAddress}
                onChange={(e) => setBizAddress(e.target.value)}
              />
            </div>

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Latitude / Longitude</label>
              <div style={{ display: "flex", gap: 6 }}>
                <input
                  className="input"
                  type="number"
                  step="0.0001"
                  value={bizLat}
                  onChange={(e) => setBizLat(Number(e.target.value))}
                />
                <input
                  className="input"
                  type="number"
                  step="0.0001"
                  value={bizLng}
                  onChange={(e) => setBizLng(Number(e.target.value))}
                />
              </div>
            </div>

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Initial Queue Service</label>
              <input
                className="input"
                required
                value={bizService}
                onChange={(e) => setBizService(e.target.value)}
              />
            </div>

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Default Service Mins</label>
              <input
                className="input"
                type="number"
                min={1}
                max={120}
                step="0.5"
                value={bizDefaultMins}
                onChange={(e) => setBizDefaultMins(Number(e.target.value))}
              />
            </div>

            <div>
              <label style={{ fontSize: 12, fontWeight: 600 }}>Counters (1–10)</label>
              <input
                className="input"
                type="number"
                min={1}
                max={10}
                value={bizCounters}
                onChange={(e) => setBizCounters(Number(e.target.value))}
              />
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowAddVenue(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={savingBiz}>
              Create Venue on Live Map
            </button>
          </div>
        </form>
      )}

      {/* Daily Metrics */}
      <div className="grid-4">
        <div className="card">
          <div className="kpi-label">{t("owner.servedToday")}</div>
          <div className="kpi-value" style={{ color: "var(--green)" }}>{data.metrics.served_today}</div>
        </div>
        <div className="card">
          <div className="kpi-label">{t("owner.noShowsToday")}</div>
          <div className="kpi-value" style={{ color: "var(--red)" }}>{data.metrics.no_shows_today}</div>
        </div>
        <div className="card">
          <div className="kpi-label">{t("owner.activeWaiting")}</div>
          <div className="kpi-value" style={{ color: "var(--primary-dark)" }}>{data.metrics.active_waiting}</div>
        </div>
        <div className="card">
          <div className="kpi-label">{t("owner.avgWait")}</div>
          <div className="kpi-value">{data.metrics.avg_wait_mins}m</div>
        </div>
      </div>

      {/* Per-Queue ML Regression Models */}
      <div style={{ display: "grid", gap: 12 }}>
        {data.queues.map((q) => {
          const rt = lastRetrain[q.queue_id];
          return (
            <div key={q.queue_id} className="card" style={{ display: "grid", gap: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                <div>
                  <div style={{ fontSize: 12, fontWeight: 700, color: "var(--primary)" }}>
                    {q.business_name}
                  </div>
                  <div style={{ fontSize: 17, fontWeight: 700 }}>
                    #{q.queue_number} · {q.service_type}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={retrainingId === q.queue_id}
                  onClick={() => void handleRetrain(q.queue_id)}
                >
                  <RefreshCw size={14} />
                  {retrainingId === q.queue_id ? t("owner.retraining") : t("owner.retrainBtn")}
                </button>
              </div>

              <div className="grid-4">
                <div style={{ padding: 10, borderRadius: 10, background: "var(--surface-alt)" }}>
                  <div className="kpi-label">{t("owner.deployedModel")}</div>
                  <div style={{ fontWeight: 700, fontSize: 14, display: "flex", alignItems: "center", gap: 6, marginTop: 4 }}>
                    <BrainCircuit size={15} color="var(--purple)" />
                    {q.ml_model.algorithm}
                  </div>
                </div>
                <div style={{ padding: 10, borderRadius: 10, background: "var(--surface-alt)" }}>
                  <div className="kpi-label">{t("owner.mae")} / {t("owner.rmse")}</div>
                  <div className="mono" style={{ fontWeight: 700, fontSize: 14, marginTop: 4 }}>
                    {q.ml_model.mae !== null ? `${q.ml_model.mae} / ${q.ml_model.rmse}` : "Untrained"}
                  </div>
                </div>
                <div style={{ padding: 10, borderRadius: 10, background: "var(--surface-alt)" }}>
                  <div className="kpi-label">{t("owner.logs30d")}</div>
                  <div style={{ fontWeight: 700, fontSize: 14, marginTop: 4 }}>
                    {q.logs_last_30_days} logs (S_roll: {q.rolling_avg_service_mins}m)
                  </div>
                </div>
                <div style={{ padding: 10, borderRadius: 10, background: "var(--surface-alt)" }}>
                  <div className="kpi-label">{t("owner.lastTrained")}</div>
                  <div style={{ fontWeight: 700, fontSize: 14, marginTop: 4 }}>
                    {q.ml_model.last_trained_date ?? "Cold Start"}
                  </div>
                </div>
              </div>

              {rt && (
                <div className={`alert ${rt.deployed ? "alert-success" : "alert-warn"}`} style={{ flexDirection: "column", alignItems: "flex-start" }}>
                  <div style={{ fontWeight: 700 }}>{rt.reason}</div>
                  <div style={{ fontSize: 12 }}>
                    Samples: {rt.total_samples} (removed {rt.outliers_removed} outliers |z|&gt;3) ·
                    Split: {rt.trained_samples}/{rt.validation_samples} ·
                    Prev MAE: {rt.previous_mae ?? "N/A"} → Candidate MAE: {rt.candidate_mae} (RMSE {rt.candidate_rmse})
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
                    {rt.candidates_evaluated.map((cand) => (
                      <span key={cand.algorithm} className="badge badge-slate mono">
                        {cand.algorithm}: MAE {cand.mae} / RMSE {cand.rmse}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="grid-2">
        <div className="card">
          <h4 style={{ margin: "0 0 10px 0", display: "flex", alignItems: "center", gap: 6 }}>
            <Star size={16} color="#f59e0b" /> Recent Visitor Feedback
          </h4>
          {data.recent_reviews.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No reviews yet.</div>
          ) : (
            <div style={{ display: "grid", gap: 8 }}>
              {data.recent_reviews.slice(0, 6).map((rv) => (
                <div key={rv.log_id} style={{ padding: 10, borderRadius: 10, background: "var(--surface-alt)", fontSize: 13 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                    <span>{rv.business_name} · {rv.customer_name}</span>
                    <span>{"★".repeat(rv.star_rating)}</span>
                  </div>
                  {rv.comment && <div style={{ color: "var(--text-muted)", marginTop: 3 }}>{rv.comment}</div>}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <h4 style={{ margin: "0 0 10px 0", display: "flex", alignItems: "center", gap: 6 }}>
            <ShieldAlert size={16} color="var(--red)" /> {t("owner.qrAudit")}
          </h4>
          {data.qr_rejections.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No rejected or replay QR scans recorded.</div>
          ) : (
            <div style={{ display: "grid", gap: 8 }}>
              {data.qr_rejections.map((rej) => (
                <div key={rej.audit_id} style={{ padding: 10, borderRadius: 10, background: "var(--red-soft)", fontSize: 12 }}>
                  <div style={{ fontWeight: 700 }}>
                    {rej.outcome} {rej.ticket_id ? `(${rej.ticket_id})` : ""}
                  </div>
                  <div>{rej.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
