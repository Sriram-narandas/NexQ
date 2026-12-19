import type {
  AppointmentInfo,
  AuthResponse,
  BusinessCategory,
  BusinessReview,
  BusinessSummary,
  CounterStatus,
  OwnerDashboard,
  QRPass,
  QueueInfo,
  RedemptionItem,
  RetrainResult,
  RewardItem,
  SectorInfo,
  SlotAvailability,
  StaffWorkspace,
  TicketInfo,
  UiLanguage,
  UserProfile,
  UserRole,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body?.error;
    throw new ApiError(
      err?.code ?? "HTTP_ERROR",
      err?.message ?? `Request failed (${res.status})`,
      res.status
    );
  }
  return body as T;
}

export const api = {
  health: () =>
    request<{ status: string; db: string; postgis: string; ml_models_loaded: number }>(
      "/api/v1/health"
    ),

  login: (email: string, password: string) =>
    request<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  register: (payload: {
    name: string;
    email: string;
    phone: string;
    password: string;
    role?: UserRole;
    language?: UiLanguage;
  }) =>
    request<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: (token: string) => request<{ user: UserProfile }>("/api/v1/auth/me", {}, token),

  updateLanguage: (token: string, language: UiLanguage) =>
    request<{ user: UserProfile }>(
      "/api/v1/auth/language",
      {
        method: "PATCH",
        body: JSON.stringify({ language }),
      },
      token
    ),

  getSectors: () =>
    request<{ count: number; sectors: SectorInfo[] }>("/api/v1/sectors"),

  createSector: (token: string, payload: { name: string; default_service_mins: number }) =>
    request<{ sector: SectorInfo }>(
      "/api/v1/sectors",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  discover: (params: {
    lat: number;
    lng: number;
    radius_km: number;
    category?: BusinessCategory | "";
    open_only?: boolean;
  }) => {
    const qs = new URLSearchParams({
      lat: String(params.lat),
      lng: String(params.lng),
      radius_km: String(params.radius_km),
    });
    if (params.category) qs.set("category", params.category);
    if (params.open_only) qs.set("open_only", "true");
    return request<{ count: number; businesses: BusinessSummary[] }>(
      `/api/v1/discover?${qs.toString()}`
    );
  },

  getBusinessDetail: (businessId: string) =>
    request<{
      business: BusinessSummary;
      queues: QueueInfo[];
      recent_reviews: BusinessReview[];
    }>(`/api/v1/businesses/${businessId}`),

  joinQueue: (token: string, queueId: string, isPriorityPass: boolean) =>
    request<{ ticket: TicketInfo; qr_pass: QRPass }>(
      `/api/v1/queues/${queueId}/join`,
      {
        method: "POST",
        body: JSON.stringify({ is_priority_pass: isPriorityPass }),
      },
      token
    ),

  myTickets: (token: string) =>
    request<{ tickets: TicketInfo[] }>("/api/v1/tickets/my", {}, token),

  leaveTicket: (token: string, ticketId: string) =>
    request<{ ticket: TicketInfo }>(
      `/api/v1/tickets/${ticketId}/leave`,
      { method: "POST" },
      token
    ),

  getQueueSlots: (queueId: string, slotDate: string) =>
    request<SlotAvailability>(`/api/v1/queues/${queueId}/slots?slot_date=${slotDate}`),

  bookAppointment: (
    token: string,
    payload: {
      queue_id: string;
      slot_date: string;
      slot_period: "MORNING" | "AFTERNOON";
      is_priority_pass: boolean;
    }
  ) =>
    request<{ appointment: AppointmentInfo; qr_pass: QRPass }>(
      "/api/v1/appointments",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  myAppointments: (token: string) =>
    request<{ appointments: AppointmentInfo[] }>("/api/v1/appointments/my", {}, token),

  cancelAppointment: (token: string, appointmentId: string) =>
    request<{ appointment: { appointment_id: string; status: string } }>(
      `/api/v1/appointments/${appointmentId}/cancel`,
      { method: "POST" },
      token
    ),

  getRewards: (token?: string | null) =>
    request<{
      rewards: RewardItem[];
      customer_summary: {
        loyalty_points: number;
        on_time_streak: number;
        badges: string[];
        redemptions: RedemptionItem[];
      } | null;
    }>("/api/v1/rewards", {}, token),

  redeemReward: (token: string, rewardId: string) =>
    request<{ redemption: RedemptionItem; remaining_points: number }>(
      `/api/v1/rewards/${rewardId}/redeem`,
      { method: "POST" },
      token
    ),

  submitFeedback: (
    token: string,
    payload: { ticket_id: string; star_rating: number; comment: string }
  ) =>
    request<{
      log_id: string;
      points_awarded: number;
      new_loyalty_points: number;
      new_badges: string[];
      business_reputation_score: number;
    }>(
      "/api/v1/feedback",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  staffWorkspace: (token: string, businessId?: string) => {
    const qs = businessId ? `?business_id=${businessId}` : "";
    return request<StaffWorkspace>(`/api/v1/staff/workspace${qs}`, {}, token);
  },

  updateCounterStatus: (token: string, counterId: number, status: CounterStatus) =>
    request<{ counter: unknown }>(
      `/api/v1/staff/counters/${counterId}/status`,
      {
        method: "PATCH",
        body: JSON.stringify({ status }),
      },
      token
    ),

  callNext: (token: string, counterId: number) =>
    request<{ counter: unknown; ticket: { ticket_id: string; customer_id: string } }>(
      `/api/v1/staff/counters/${counterId}/call-next`,
      { method: "POST" },
      token
    ),

  completeTicket: (token: string, counterId: number, ticketId?: string) =>
    request<{ ticket: { ticket_id: string }; rolling_avg_service_mins: number }>(
      `/api/v1/staff/counters/${counterId}/complete`,
      {
        method: "POST",
        body: JSON.stringify(ticketId ? { ticket_id: ticketId } : {}),
      },
      token
    ),

  markNoShow: (token: string, counterId: number, ticketId?: string) =>
    request<{ ticket: { ticket_id: string } }>(
      `/api/v1/staff/counters/${counterId}/no-show`,
      {
        method: "POST",
        body: JSON.stringify(ticketId ? { ticket_id: ticketId } : {}),
      },
      token
    ),

  toggleGatekeeper: (token: string, queueId: string, isPaused: boolean) =>
    request<{ queue: { queue_id: string; is_gatekeeper_paused: boolean } }>(
      `/api/v1/staff/queues/${queueId}/gatekeeper`,
      {
        method: "PATCH",
        body: JSON.stringify({ is_paused: isPaused }),
      },
      token
    ),

  verifyQR: (token: string, qrToken: string) =>
    request<{
      verified: boolean;
      subject_type: string;
      ticket_id: string | null;
      appointment_id: string | null;
      customer_name: string;
      points_awarded: number;
      new_loyalty_points: number;
      on_time_streak: number;
      new_badges: string[];
    }>(
      "/api/v1/qr/verify",
      {
        method: "POST",
        body: JSON.stringify({ qr_token: qrToken }),
      },
      token
    ),

  ownerDashboard: (token: string) =>
    request<OwnerDashboard>("/api/v1/owner/dashboard", {}, token),

  createBusiness: (
    token: string,
    payload: {
      name: string;
      sector_name: string;
      address: string;
      lat: number;
      lng: number;
      operating_hours: string;
      service_type: string;
      default_service_mins: number;
      num_counters: number;
    }
  ) =>
    request<{
      business: { business_id: string; name: string; category: string };
      queue: { queue_id: string; queue_number: number; service_type: string };
      sector_code: string;
    }>(
      "/api/v1/owner/businesses",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  retrainQueueModel: (token: string, queueId: string) =>
    request<RetrainResult>(
      `/api/v1/owner/queues/${queueId}/retrain`,
      { method: "POST" },
      token
    ),
};
