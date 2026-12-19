import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Award, Flame, Gift, Ticket } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { RedemptionItem, RewardItem } from "../types";

interface RewardsWalletProps {
  token: string;
  onPointsChanged: () => Promise<void>;
}

const ALL_BADGES = [
  { name: "First Check-In", rule: "10+ pts" },
  { name: "Streak Starter", rule: "3+ streak" },
  { name: "Punctuality Pro", rule: "5+ streak" },
  { name: "Queue Champion", rule: "100+ pts" },
  { name: "VIP Regular", rule: "200+ pts" },
];

export function RewardsWallet({ token, onPointsChanged }: RewardsWalletProps) {
  const { t } = useTranslation();
  const [rewards, setRewards] = useState<RewardItem[]>([]);
  const [points, setPoints] = useState(0);
  const [streak, setStreak] = useState(0);
  const [badges, setBadges] = useState<string[]>([]);
  const [redemptions, setRedemptions] = useState<RedemptionItem[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadRewards = async () => {
    try {
      const res = await api.getRewards(token);
      setRewards(res.rewards);
      if (res.customer_summary) {
        setPoints(res.customer_summary.loyalty_points);
        setStreak(res.customer_summary.on_time_streak);
        setBadges(res.customer_summary.badges);
        setRedemptions(res.customer_summary.redemptions);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load rewards.");
    }
  };

  useEffect(() => {
    void loadRewards();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const handleRedeem = async (reward: RewardItem) => {
    setBusyId(reward.reward_id);
    setError(null);
    setMessage(null);
    try {
      const res = await api.redeemReward(token, reward.reward_id);
      setMessage(
        `Redeemed ${reward.name}! Voucher code: ${res.redemption.voucher_code} (Remaining: ${res.remaining_points} pts)`
      );
      await loadRewards();
      await onPointsChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Redemption failed.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {error && <div className="alert alert-error">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      <div className="grid-3">
        <div className="card">
          <div className="kpi-label">{t("rewards.pointsBalance")}</div>
          <div className="kpi-value" style={{ color: "var(--primary-dark)" }}>
            {points} <span style={{ fontSize: 15, fontWeight: 600 }}>{t("rewards.pts")}</span>
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">{t("rewards.streak")}</div>
          <div className="kpi-value" style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--amber)" }}>
            <Flame size={26} /> {streak}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">{t("rewards.badges")}</div>
          <div className="kpi-value">{badges.length} / {ALL_BADGES.length}</div>
        </div>
      </div>

      {/* Badges */}
      <div className="card">
        <h4 style={{ margin: "0 0 12px 0", display: "flex", alignItems: "center", gap: 6 }}>
          <Award size={18} color="var(--purple)" /> {t("rewards.badges")}
        </h4>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {ALL_BADGES.map((b) => {
            const unlocked = badges.includes(b.name);
            return (
              <div
                key={b.name}
                style={{
                  padding: "10px 14px",
                  borderRadius: 12,
                  border: unlocked ? "1px solid #c084fc" : "1px dashed var(--border)",
                  background: unlocked ? "var(--purple-soft)" : "var(--surface-alt)",
                  opacity: unlocked ? 1 : 0.65,
                }}
              >
                <div style={{ fontWeight: 700, fontSize: 13 }}>{b.name}</div>
                <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  {unlocked ? "Unlocked" : `Goal: ${b.rule}`}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Rewards Catalog */}
      <div className="card">
        <h4 style={{ margin: "0 0 12px 0", display: "flex", alignItems: "center", gap: 6 }}>
          <Gift size={18} color="var(--primary)" /> {t("rewards.catalog")}
        </h4>
        <div className="grid-3">
          {rewards.map((rw) => (
            <div
              key={rw.reward_id}
              style={{
                border: "1px solid var(--border)",
                borderRadius: 12,
                padding: 14,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                gap: 10,
              }}
            >
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span className="badge badge-blue">{rw.type}</span>
                  <span className="mono" style={{ fontWeight: 700, fontSize: 13 }}>
                    {rw.points_required} {t("rewards.pts")}
                  </span>
                </div>
                <div style={{ fontWeight: 700, marginTop: 8 }}>{rw.name}</div>
                {rw.business_name && (
                  <div style={{ fontSize: 11, color: "var(--primary)", fontWeight: 600 }}>
                    {rw.business_name}
                  </div>
                )}
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                  {rw.description}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busyId === rw.reward_id || points < rw.points_required}
                onClick={() => void handleRedeem(rw)}
              >
                {t("rewards.redeem")}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Redemption History */}
      {redemptions.length > 0 && (
        <div className="card">
          <h4 style={{ margin: "0 0 12px 0", display: "flex", alignItems: "center", gap: 6 }}>
            <Ticket size={18} color="var(--green)" /> {t("rewards.redeemedHistory")}
          </h4>
          <div style={{ display: "grid", gap: 8 }}>
            {redemptions.map((rd) => (
              <div
                key={rd.redemption_id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "10px 12px",
                  background: "var(--surface-alt)",
                  borderRadius: 10,
                  flexWrap: "wrap",
                  gap: 8,
                }}
              >
                <div>
                  <strong>{rd.reward_name}</strong>
                  <span style={{ fontSize: 12, color: "var(--text-muted)", marginLeft: 8 }}>
                    -{rd.points_spent} {t("rewards.pts")}
                  </span>
                </div>
                <span className="badge badge-green mono">{rd.voucher_code}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
