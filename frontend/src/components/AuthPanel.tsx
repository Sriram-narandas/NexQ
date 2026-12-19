import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { LogIn, ShieldCheck, UserPlus, Users } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { AuthResponse, UiLanguage } from "../types";

interface AuthPanelProps {
  onSuccess: (auth: AuthResponse) => void;
}

export function AuthPanel({ onSuccess }: AuthPanelProps) {
  const { t, i18n } = useTranslation();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        const res = await api.login(email, password);
        onSuccess(res);
      } else {
        const lang = (i18n.language as UiLanguage) || "EN";
        const res = await api.register({
          name,
          email,
          phone,
          password,
          role: "CUSTOMER",
          language: lang,
        });
        onSuccess(res);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const quickLogin = async (demoEmail: string) => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(demoEmail, "Password123!");
      onSuccess(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Demo login failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ maxWidth: 520, margin: "24px auto" }}>
      <div className="card" style={{ padding: 26 }}>
        <div style={{ marginBottom: 18 }}>
          <h2 style={{ margin: "0 0 6px 0", fontSize: 22 }}>{t("auth.welcome")}</h2>
          <p style={{ margin: 0, color: "var(--text-muted)", fontSize: 14 }}>
            {t("auth.subtitle")}
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
          <button
            type="button"
            className={`btn btn-sm ${mode === "login" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setMode("login")}
          >
            <LogIn size={14} /> {t("auth.loginTab")}
          </button>
          <button
            type="button"
            className={`btn btn-sm ${mode === "register" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setMode("register")}
          >
            <UserPlus size={14} /> {t("auth.registerTab")}
          </button>
        </div>

        {error && (
          <div className="alert alert-error" style={{ marginBottom: 14 }}>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: "grid", gap: 12 }}>
          {mode === "register" && (
            <>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t("auth.name")}</label>
                <input
                  className="input"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Aarav Sharma"
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 600 }}>{t("auth.phone")}</label>
                <input
                  className="input"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+919800001122"
                />
              </div>
            </>
          )}

          <div>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t("auth.email")}</label>
            <input
              className="input"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="customer@nexq.app"
            />
          </div>

          <div>
            <label style={{ fontSize: 12, fontWeight: 600 }}>{t("auth.password")}</label>
            <input
              className="input"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password123!"
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {mode === "login" ? t("auth.submitLogin") : t("auth.submitRegister")}
          </button>
        </form>

        <div
          style={{
            marginTop: 20,
            paddingTop: 16,
            borderTop: "1px solid var(--border)",
          }}
        >
          <div
            style={{
              fontSize: 12,
              fontWeight: 700,
              color: "var(--text-muted)",
              marginBottom: 8,
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            <ShieldCheck size={14} /> {t("auth.demoAccounts")} (Password123!)
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={loading}
              onClick={() => void quickLogin("customer@nexq.app")}
            >
              <Users size={13} /> {t("auth.demoCustomer")}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={loading}
              onClick={() => void quickLogin("staff@nexq.app")}
            >
              {t("auth.demoStaff")}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={loading}
              onClick={() => void quickLogin("owner@nexq.app")}
            >
              {t("auth.demoOwner")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
