import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Award,
  BarChart3,
  Building2,
  LogIn,
  LogOut,
  MapPin,
  Ticket,
} from "lucide-react";
import { api } from "./api/client";
import { AuthPanel } from "./components/AuthPanel";
import { DiscoverMap } from "./components/DiscoverMap";
import { LiveTicketPanel } from "./components/LiveTicketPanel";
import { OwnerDashboard } from "./components/OwnerDashboard";
import { RewardsWallet } from "./components/RewardsWallet";
import { StaffPortal } from "./components/StaffPortal";
import { useQueueStream } from "./hooks/useQueueStream";
import type {
  AppointmentInfo,
  AuthResponse,
  QueueEventEnvelope,
  TicketInfo,
  UiLanguage,
  UserProfile,
} from "./types";
import { playTurnChime } from "./utils/audioChime";

type ActiveTab = "discover" | "ticket" | "rewards" | "staff" | "owner" | "auth";

export function App() {
  const { t, i18n } = useTranslation();
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("nexq_token"));
  const [user, setUser] = useState<UserProfile | null>(null);
  const [tab, setTab] = useState<ActiveTab>("discover");
  const [tickets, setTickets] = useState<TicketInfo[]>([]);
  const [appointments, setAppointments] = useState<AppointmentInfo[]>([]);
  const [feedbackTicket, setFeedbackTicket] = useState<TicketInfo | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const activeTicket =
    tickets.find((tk) => tk.status === "CALLED" || tk.status === "WAITING") ?? null;

  const refreshCustomerState = useCallback(async (authToken: string, role: string) => {
    if (role !== "CUSTOMER") return;
    const [tkRes, apRes, meRes] = await Promise.all([
      api.myTickets(authToken),
      api.myAppointments(authToken),
      api.me(authToken),
    ]);
    setTickets(tkRes.tickets);
    setAppointments(apRes.appointments);
    setUser(meRes.user);
  }, []);

  useEffect(() => {
    if (!token) {
      setUser(null);
      setTickets([]);
      setAppointments([]);
      return;
    }
    void api
      .me(token)
      .then(async (res) => {
        setUser(res.user);
        void i18n.changeLanguage(res.user.language);
        if (res.user.role === "CUSTOMER") {
          await refreshCustomerState(token, res.user.role);
        } else if (res.user.role === "STAFF") {
          setTab("staff");
        } else if (res.user.role === "OWNER") {
          setTab("owner");
        }
      })
      .catch(() => {
        localStorage.removeItem("nexq_token");
        setToken(null);
        setUser(null);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const handleQueueEvent = useCallback(
    (evt: QueueEventEnvelope) => {
      if (!token || !user) return;
      if (evt.event === "ticket_called" && evt.data.customer_id === user.customer_id) {
        playTurnChime("called");
        setToast(`Ticket ${String(evt.data.ticket_id)} called at ${String(evt.data.counter_label)}!`);
      } else if (
        evt.event === "turn_approaching" &&
        evt.data.customer_id === user.customer_id
      ) {
        playTurnChime("approaching");
        setToast(`Turn approaching: ${String(evt.data.ticket_id)} is #${String(evt.data.position_in_line)} in line!`);
      } else if (
        evt.event === "ticket_completed" &&
        evt.data.customer_id === user.customer_id
      ) {
        void refreshCustomerState(token, user.role).then(() => {
          const completedId = String(evt.data.ticket_id);
          setTickets((prev) => {
            const match = prev.find((p) => p.ticket_id === completedId);
            if (match) setFeedbackTicket(match);
            return prev;
          });
        });
        return;
      } else if (evt.event === "points_awarded" && evt.data.customer_id === user.customer_id) {
        playTurnChime("points");
      }

      if (user.role === "CUSTOMER") {
        void refreshCustomerState(token, user.role);
      }
    },
    [token, user, refreshCustomerState]
  );

  const { connected: wsConnected } = useQueueStream(
    activeTicket?.queue_id ?? null,
    handleQueueEvent
  );

  const handleLanguageSwitch = async (lang: UiLanguage) => {
    await i18n.changeLanguage(lang);
    if (token) {
      void api
        .updateLanguage(token, lang)
        .then((res) => setUser(res.user))
        .catch(() => {});
    }
  };

  const handleAuthSuccess = async (auth: AuthResponse) => {
    localStorage.setItem("nexq_token", auth.access_token);
    setToken(auth.access_token);
    setUser(auth.user);
    void i18n.changeLanguage(auth.user.language);
    if (auth.user.role === "CUSTOMER") {
      await refreshCustomerState(auth.access_token, auth.user.role);
      setTab("discover");
    } else if (auth.user.role === "STAFF") {
      setTab("staff");
    } else {
      setTab("owner");
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("nexq_token");
    setToken(null);
    setUser(null);
    setTickets([]);
    setAppointments([]);
    setTab("discover");
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <div className="brand-badge">NQ</div>
          <div>
            <div className="brand-title">{t("appTitle")}</div>
            <div className="brand-sub">{t("appTagline")}</div>
          </div>
        </div>

        <div className="topbar-controls">
          {activeTicket && (
            <div className="ws-pill">
              <span className={`ws-dot ${wsConnected ? "live" : ""}`} />
              {wsConnected ? t("nav.liveWs") : t("nav.offlineWs")} · {activeTicket.ticket_id}
            </div>
          )}

          {/* Instant Language Switcher preserving active ticket & WS state */}
          <div className="lang-switcher" role="group" aria-label="Language switcher">
            {(["EN", "HI", "TE"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                className={`lang-btn ${i18n.language === lang ? "active" : ""}`}
                onClick={() => void handleLanguageSwitch(lang)}
              >
                {lang}
              </button>
            ))}
          </div>

          {user ? (
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="badge badge-blue">
                {user.name} ({user.role})
                {user.role === "CUSTOMER" && user.loyalty_points !== null && ` · ${user.loyalty_points} pts`}
              </span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={handleLogout}>
                <LogOut size={13} /> {t("nav.signOut")}
              </button>
            </div>
          ) : (
            <button type="button" className="btn btn-primary btn-sm" onClick={() => setTab("auth")}>
              <LogIn size={14} /> {t("nav.signIn")}
            </button>
          )}
        </div>
      </header>

      <nav className="nav-bar">
        <button
          type="button"
          className={`nav-tab ${tab === "discover" ? "active" : ""}`}
          onClick={() => setTab("discover")}
        >
          <MapPin size={16} /> {t("nav.discover")}
        </button>

        {user?.role === "CUSTOMER" && (
          <>
            <button
              type="button"
              className={`nav-tab ${tab === "ticket" ? "active" : ""}`}
              onClick={() => setTab("ticket")}
            >
              <Ticket size={16} /> {t("nav.myTicket")}
              {activeTicket && (
                <span className="badge badge-green mono">{activeTicket.ticket_id}</span>
              )}
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === "rewards" ? "active" : ""}`}
              onClick={() => setTab("rewards")}
            >
              <Award size={16} /> {t("nav.rewards")}
            </button>
          </>
        )}

        {(user?.role === "STAFF" || user?.role === "OWNER") && (
          <button
            type="button"
            className={`nav-tab ${tab === "staff" ? "active" : ""}`}
            onClick={() => setTab("staff")}
          >
            <Building2 size={16} /> {t("nav.staffPortal")}
          </button>
        )}

        {user?.role === "OWNER" && (
          <button
            type="button"
            className={`nav-tab ${tab === "owner" ? "active" : ""}`}
            onClick={() => setTab("owner")}
          >
            <BarChart3 size={16} /> {t("nav.ownerPortal")}
          </button>
        )}
      </nav>

      <main className="main-content">
        {toast && (
          <div className="alert alert-success" style={{ marginBottom: 14 }}>
            <span>{toast}</span>
            <button type="button" className="btn btn-sm btn-secondary" onClick={() => setToast(null)}>
              OK
            </button>
          </div>
        )}

        {tab === "auth" && <AuthPanel onSuccess={(a) => void handleAuthSuccess(a)} />}

        {tab === "discover" && (
          <DiscoverMap
            token={token}
            user={user}
            onRequireAuth={() => setTab("auth")}
            onJoinedQueue={(tk, qr) => {
              setTickets((prev) => [{ ...tk, qr_pass: qr }, ...prev]);
              if (tk.position_in_line <= 2) {
                playTurnChime("approaching");
              }
              setTab("ticket");
              if (token && user) void refreshCustomerState(token, user.role);
            }}
            onBookedAppointment={(ap, qr) => {
              setAppointments((prev) => [{ ...ap, qr_pass: qr }, ...prev]);
              setTab("ticket");
              if (token && user) void refreshCustomerState(token, user.role);
            }}
          />
        )}

        {tab === "ticket" && token && user?.role === "CUSTOMER" && (
          <LiveTicketPanel
            token={token}
            tickets={tickets}
            appointments={appointments}
            wsConnected={wsConnected}
            feedbackTicket={feedbackTicket}
            onDismissFeedback={() => setFeedbackTicket(null)}
            onOpenFeedback={(tk) => setFeedbackTicket(tk)}
            onRefresh={() => refreshCustomerState(token, user.role)}
          />
        )}

        {tab === "rewards" && token && user?.role === "CUSTOMER" && (
          <RewardsWallet
            token={token}
            onPointsChanged={() => refreshCustomerState(token, user.role)}
          />
        )}

        {tab === "staff" && token && (user?.role === "STAFF" || user?.role === "OWNER") && (
          <StaffPortal token={token} />
        )}

        {tab === "owner" && token && user?.role === "OWNER" && (
          <OwnerDashboard token={token} />
        )}
      </main>
    </div>
  );
}

export default App;
