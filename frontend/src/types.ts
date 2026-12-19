export type UserRole = "CUSTOMER" | "OWNER" | "STAFF";
export type UiLanguage = "EN" | "HI" | "TE";
export type BusinessCategory = string;
export type CrowdPin = "GREEN" | "AMBER" | "RED";

export interface SectorInfo {
  sector_code: string;
  display_name: string;
  default_service_mins: number;
  is_custom: boolean;
  venue_count: number;
}
export type CounterStatus = "ACTIVE" | "IDLE" | "CLOSED";
export type TicketStatus = "WAITING" | "CALLED" | "COMPLETED" | "NO_SHOW" | "CANCELLED";

export interface UserProfile {
  user_id: string;
  name: string;
  phone: string;
  email: string;
  role: UserRole;
  language: UiLanguage;
  customer_id?: string | null;
  on_time_streak?: number | null;
  loyalty_points?: number | null;
  badges?: string[] | null;
  staff_id?: string | null;
  staff_business_id?: string | null;
  staff_role?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface QueueInfo {
  queue_id: string;
  queue_number: number;
  service_type: string;
  service_type_code: number;
  is_gatekeeper_paused: boolean;
  waiting_count: number;
  active_counters: number;
  default_service_mins: number;
  rolling_avg_service_mins: number;
  est_wait_mins: number;
  crowd_pin: CrowdPin;
  ml_mode: "MODEL" | "COLD_START";
  ml_algorithm: string;
  ml_mae: number | null;
  ml_rmse: number | null;
  morning_slot_capacity: number;
  afternoon_slot_capacity: number;
}

export interface BusinessSummary {
  business_id: string;
  name: string;
  category: BusinessCategory;
  address: string;
  lat: number;
  lng: number;
  distance_meters: number;
  distance_km: number;
  is_open: boolean;
  operating_hours: string;
  reputation_score: number;
  total_ratings: number;
  waiting_count: number;
  est_wait_mins: number;
  crowd_pin: CrowdPin;
  queues: QueueInfo[];
}

export interface BusinessReview {
  log_id: string;
  star_rating: number;
  comment: string | null;
  customer_name: string;
  created_at: string;
}

export interface QRPass {
  pass_id: string;
  qr_token: string;
  expires_at: string;
  is_used: boolean;
}

export interface TicketInfo {
  ticket_id: string;
  queue_id: string;
  queue_number: number;
  business_id: string;
  business_name: string;
  service_type: string;
  category?: BusinessCategory;
  customer_id: string;
  counter_id: number | null;
  counter_label?: string | null;
  seq_number: number;
  is_priority_pass: boolean;
  position_in_line: number;
  est_wait_mins: number;
  status: TicketStatus;
  arrived_verified: boolean;
  is_gatekeeper_paused?: boolean;
  submitted_rating?: number | null;
  joined_at: string;
  called_at: string | null;
  completed_at: string | null;
  qr_pass?: QRPass | null;
}

export interface AppointmentInfo {
  appointment_id: string;
  business_id: string;
  business_name: string;
  queue_id: string;
  service_type: string;
  slot_date: string;
  slot_period: "MORNING" | "AFTERNOON";
  slot_time: string;
  is_priority_pass: boolean;
  status: "BOOKED" | "CHECKED_IN" | "CANCELLED";
  qr_pass?: QRPass | null;
}

export interface SlotAvailability {
  queue_id: string;
  slot_date: string;
  slots: {
    MORNING: { capacity: number; booked: number; remaining: number };
    AFTERNOON: { capacity: number; booked: number; remaining: number };
  };
}

export interface RewardItem {
  reward_id: string;
  business_id: string | null;
  business_name: string | null;
  name: string;
  points_required: number;
  type: "DISCOUNT" | "VOUCHER" | "PERK";
  description: string;
}

export interface RedemptionItem {
  redemption_id: string;
  voucher_code: string;
  points_spent: number;
  reward_name: string;
  reward_type: string;
  redeemed_at: string;
}

export interface StaffWorkspace {
  business: {
    business_id: string;
    name: string;
    category: BusinessCategory;
    reputation_score: number;
    total_ratings: number;
  };
  queues: Array<{
    queue_id: string;
    queue_number: number;
    service_type: string;
    is_gatekeeper_paused: boolean;
    waiting_count: number;
    rolling_avg_service_mins: number;
  }>;
  counters: Array<{
    counter_id: number;
    queue_id: string;
    counter_number: number;
    label: string;
    status: CounterStatus;
    current_ticket_id: string | null;
    current_customer_name: string | null;
    current_arrived_verified: boolean;
    current_is_priority_pass: boolean;
  }>;
  waiting_tickets: Array<{
    ticket_id: string;
    queue_id: string;
    service_type: string;
    customer_id: string;
    customer_name: string;
    is_priority_pass: boolean;
    position_in_line: number;
    est_wait_mins: number;
    arrived_verified: boolean;
    joined_at: string;
  }>;
  called_tickets: Array<{
    ticket_id: string;
    queue_id: string;
    service_type: string;
    counter_id: number;
    customer_id: string;
    customer_name: string;
    is_priority_pass: boolean;
    arrived_verified: boolean;
    called_at: string | null;
  }>;
}

export interface OwnerDashboard {
  businesses: Array<{
    business_id: string;
    name: string;
    category: BusinessCategory;
    address: string;
    is_open: boolean;
    operating_hours: string;
    reputation_score: number;
    total_ratings: number;
  }>;
  metrics: {
    served_today: number;
    no_shows_today: number;
    active_waiting: number;
    active_counters: number;
    avg_wait_mins: number;
    avg_service_mins: number;
  };
  queues: Array<{
    queue_id: string;
    queue_number: number;
    business_id: string;
    business_name: string;
    service_type: string;
    waiting_count: number;
    active_counters: number;
    rolling_avg_service_mins: number;
    is_gatekeeper_paused: boolean;
    total_logs: number;
    logs_last_30_days: number;
    ml_model: {
      algorithm: string;
      mae: number | null;
      rmse: number | null;
      sample_count: number;
      last_trained_date: string | null;
      model_deployed: boolean;
    };
  }>;
  recent_reviews: Array<{
    log_id: string;
    business_name: string;
    customer_name: string;
    star_rating: number;
    comment: string | null;
    created_at: string;
  }>;
  qr_rejections: Array<{
    audit_id: string;
    ticket_id: string | null;
    outcome: string;
    reason: string;
    created_at: string;
  }>;
}

export interface RetrainResult {
  queue_id: string;
  deployed: boolean;
  reason: string;
  previous_algorithm: string | null;
  previous_mae: number | null;
  previous_rmse: number | null;
  candidate_algorithm: string;
  candidate_mae: number;
  candidate_rmse: number;
  candidates_evaluated: Array<{ algorithm: string; mae: number; rmse: number }>;
  outliers_removed: number;
  total_samples: number;
  trained_samples: number;
  validation_samples: number;
  last_trained_date: string | null;
}

export interface QueueEventEnvelope {
  event:
    | "queue_updated"
    | "ticket_called"
    | "turn_approaching"
    | "ticket_completed"
    | "ticket_no_show"
    | "gatekeeper_toggled"
    | "points_awarded"
    | "pong";
  queue_id: string;
  timestamp: string;
  data: Record<string, unknown>;
}
