# NexQ — API, Event & Security Contracts (Single Source of Truth)

All REST endpoints are prefixed with `/api/v1`. All timestamps use ISO-8601 UTC (`TIMESTAMPTZ`).

---

## 1. Authentication, JWT Claims & Roles
- **Password Hashing:** Argon2id (`pwdlib[argon2]`).
- **JWT Signing:** `HS256` via `PyJWT`, signed with `SECRET_KEY`.
- **JWT Claims:**
  ```json
  {
    "sub": "<user_id UUID>",
    "role": "CUSTOMER | OWNER | STAFF",
    "email": "user@example.com",
    "exp": 1760000000
  }
  ```
- **Role Guards (`require_role(...)`):**
  - Missing/invalid/expired bearer token -> `401 Unauthorized`
  - Valid token with insufficient role -> `403 Forbidden`

---

## 2. Standardized Error Envelope
Every non-2xx error response uses the uniform JSON envelope:
```json
{
  "error": {
    "code": "ERROR_CODE_SNAKE_UPPER",
    "message": "Human-readable explanation",
    "details": {}
  }
}
```
Standard error codes:
- `UNAUTHORIZED` (`401`)
- `FORBIDDEN` (`403`)
- `NOT_FOUND` (`404`)
- `VALIDATION_ERROR` (`422`)
- `QUEUE_GATEKEEPER_PAUSED` (`409`)
- `ALREADY_IN_QUEUE` (`409`)
- `SLOT_FULL` (`409`)
- `COUNTER_BUSY` (`409`)
- `NO_WAITING_TICKETS` (`404` or `409`)
- `QR_INVALID_SIGNATURE` (`401`)
- `QR_EXPIRED` (`401`)
- `QR_REPLAY_DETECTED` (`401`)
- `INSUFFICIENT_POINTS` (`409`)
- `DUPLICATE_FEEDBACK` (`409`)
- `INSUFFICIENT_TRAINING_DATA` (`422`)

---

## 3. Non-Negotiable Domain Rules

### 3.1 Crowd Pin Thresholds
Evaluated on `(people_ahead, est_wait_mins)`:
1. **RED:** `people_ahead > 15` OR `est_wait_mins > 35`
2. **AMBER:** `6 <= people_ahead <= 15` OR `15 <= est_wait_mins <= 35`
3. **GREEN:** `people_ahead <= 5` AND `est_wait_mins < 15`

### 3.2 Priority Pass Ordering
- `WAITING` tickets are ordered by `(is_priority_pass DESC, joined_at ASC, seq_number ASC)`.
- Priority Pass inserts strictly ahead of all standard (`is_priority_pass = false`) `WAITING` tickets, and **never** displaces an already `CALLED` ticket (`status = 'CALLED'`).

### 3.3 Ticket ID Formatting
- `NQ-{queue.queue_number}-{seq_number}` (e.g. `NQ-3-104`).

### 3.4 Single-Use Cryptographic QR Check-In
- Canonical payload: `P = "{subject_id}|{queue_id}|{expires_at_ts}|{nonce}"`
  - `subject_id` is `ticket_id` (e.g. `NQ-3-104`) for walk-in virtual queue tickets or `APPT:{appointment_id}` for advance appointments.
- Signature: `sig = HMAC_SHA256(SECRET_KEY, P)` (lowercase hex digest).
- Token string: `NEXQ.{subject_id}.{queue_id}.{expires_at_ts}.{nonce}.{sig}`.
- Verification executes in a single atomic PostgreSQL transaction (`SELECT ... FROM qr_checkin_passes WHERE qr_token = %s FOR UPDATE`):
  1. Verify format and constant-time HMAC signature (`hmac.compare_digest`). Failure -> log `INVALID_SIGNATURE` -> `401`.
  2. Verify `current_epoch <= expires_at_ts` and DB `expires_at >= NOW()`. Failure -> log `EXPIRED` -> `401`.
  3. Verify `is_used == False`. Failure -> log `REPLAY_ATTEMPT` -> `401`.
  4. Update `is_used = True, used_at = NOW()`, confirm arrival (`arrived_verified = True` or `appointment.status = 'CHECKED_IN'`), credit `+10` `loyalty_points`, increment `on_time_streak`, award any earned badges, and commit.

### 3.5 ML Prediction & Retraining
- 6-D Feature Vector: `[people_ahead, active_counters, service_type_code, hour_of_day, day_of_week, rolling_avg_service_mins]`.
- Cold-start fallback (when completed logs `< 30` or no `.joblib` deployed):
  `W_fallback = (people_ahead / max(active_counters, 1)) * S_default(service_type)`
- EWMA update on every `Mark Completed`:
  `S_roll = 0.85 * S_roll + 0.15 * S_actual`
- Monthly Retraining (`POST /api/v1/owner/queues/{queue_id}/retrain`):
  - Queries last 30 days of `service_logs_and_feedback`.
  - Removes outliers where `|z-score| > 3.0` on `actual_wait_mins`.
  - 80/20 train/validation split across `Ridge`, `RandomForestRegressor`, `GradientBoostingRegressor`.
  - Evaluates MAE & RMSE on validation set; picks lowest validation MAE candidate.
  - Atomically replaces `models/model_{queue_id}.joblib` ONLY IF `candidate_val_mae < deployed_val_mae` (or no model exists yet).

---

## 4. REST Endpoints

### Health
- `GET /api/v1/health` -> `{status, db, postgis, ml_models_loaded}`

### Auth
- `POST /api/v1/auth/register` -> `{name, email, phone, password, role?, language?}` -> `{access_token, token_type, user}`
- `POST /api/v1/auth/login` -> `{email, password}` -> `{access_token, token_type, user}`
- `GET /api/v1/auth/me` -> `{user}`
- `PATCH /api/v1/auth/language` -> `{language: "EN"|"HI"|"TE"}` -> `{user}`

### Geospatial Discovery & Dynamic Sectors
- `GET /api/v1/sectors` -> `{count, sectors: [{sector_code, display_name, default_service_mins, is_custom, venue_count}]}`
- `POST /api/v1/sectors` (`OWNER`) -> `{name, default_service_mins}` -> `201 {sector}`
- `GET /api/v1/discover?lat=&lng=&radius_km=15&category=&open_only=false` -> `{center: {lat, lng, radius_km}, count, businesses: [...]}`
- `GET /api/v1/businesses/{business_id}` -> `{business, queues, counters, recent_reviews}`

### Virtual Queue & Appointments
- `POST /api/v1/queues/{queue_id}/join` (`CUSTOMER`) -> `{is_priority_pass?: bool}` -> `201 {ticket, qr_pass}`
- `GET /api/v1/tickets/my` (`CUSTOMER`) -> `{tickets: [...]}`
- `GET /api/v1/tickets/{ticket_id}` (Authenticated) -> `{ticket, qr_pass}`
- `POST /api/v1/tickets/{ticket_id}/leave` (`CUSTOMER`) -> `{ticket}`
- `GET /api/v1/queues/{queue_id}/slots?slot_date=YYYY-MM-DD` -> `{queue_id, slot_date, slots: {MORNING: {...}, AFTERNOON: {...}}}`
- `POST /api/v1/appointments` (`CUSTOMER`) -> `{queue_id, slot_date, slot_period, is_priority_pass?: bool}` -> `201 {appointment, qr_pass}`
- `GET /api/v1/appointments/my` (`CUSTOMER`) -> `{appointments: [...]}`
- `POST /api/v1/appointments/{appointment_id}/cancel` (`CUSTOMER`) -> `{appointment}`

### Cryptographic QR Check-In
- `POST /api/v1/qr/verify` (`STAFF` | `OWNER`) -> `{qr_token}` -> `200 {verified: true, subject_type, ticket_id?, appointment_id?, customer_name, points_awarded, new_loyalty_points, on_time_streak, new_badges}`

### Multi-Counter Staff & Gatekeeper
- `GET /api/v1/staff/workspace` (`STAFF` | `OWNER`) -> `{business, queues, counters, waiting_tickets, called_tickets}`
- `PATCH /api/v1/staff/counters/{counter_id}/status` (`STAFF` | `OWNER`) -> `{status: "ACTIVE"|"IDLE"|"CLOSED"}` -> `{counter}`
- `POST /api/v1/staff/counters/{counter_id}/call-next` (`STAFF` | `OWNER`) -> `{counter, ticket}`
- `POST /api/v1/staff/counters/{counter_id}/complete` (`STAFF` | `OWNER`) -> `{ticket_id?}` -> `{counter, ticket, log_id, rolling_avg_service_mins}`
- `POST /api/v1/staff/counters/{counter_id}/no-show` (`STAFF` | `OWNER`) -> `{ticket_id?}` -> `{counter, ticket}`
- `PATCH /api/v1/staff/queues/{queue_id}/gatekeeper` (`STAFF` | `OWNER`) -> `{is_paused: bool}` -> `{queue}`

### Owner Dashboard, Venue Creation & ML Retraining
- `GET /api/v1/owner/dashboard` (`OWNER`) -> `{businesses, metrics, queues, recent_reviews, qr_rejections}`
- `POST /api/v1/owner/businesses` (`OWNER`) -> `{name, sector_name, address, lat, lng, operating_hours, service_type, default_service_mins, num_counters}` -> `201 {business, queue, sector_code}`
- `POST /api/v1/owner/queues/{queue_id}/retrain` (`OWNER`) -> `{queue_id, deployed, reason, previous_mae, candidate_algorithm, candidate_mae, candidate_rmse, candidates_evaluated, outliers_removed, total_samples, trained_samples, validation_samples, last_trained_date}`

### Rewards & Post-Visit Feedback
- `GET /api/v1/rewards` -> `{rewards, customer_summary?}`
- `POST /api/v1/rewards/{reward_id}/redeem` (`CUSTOMER`) -> `{redemption: {redemption_id, voucher_code, points_spent, reward_name}, remaining_points}`
- `POST /api/v1/feedback` (`CUSTOMER`) -> `{ticket_id, star_rating: 1..5, comment?}` -> `{log_id, star_rating, points_awarded, new_loyalty_points, new_badges, business_reputation_score}`

---

## 5. WebSocket & SSE Real-Time Events
- **WebSocket:** `WS /api/v1/ws/queues/{queue_id}`
- **SSE:** `GET /api/v1/sse/queues/{queue_id}`

Event envelope:
```json
{
  "event": "queue_updated | ticket_called | turn_approaching | ticket_completed | ticket_no_show | gatekeeper_toggled | points_awarded",
  "queue_id": "<UUID>",
  "timestamp": "2026-12-15T10:00:00Z",
  "data": {}
}
```
- `queue_updated`: `{waiting_count, active_counters, is_gatekeeper_paused, est_wait_mins, crowd_pin, tickets: [{ticket_id, customer_id, position_in_line, est_wait_mins, status, is_priority_pass, counter_id}]}`
- `ticket_called`: `{ticket_id, customer_id, counter_id, counter_label}`
- `turn_approaching`: `{ticket_id, customer_id, position_in_line, est_wait_mins}` (fired whenever a `WAITING` ticket moves into `position_in_line <= 2`)
- `ticket_completed`: `{ticket_id, customer_id, business_id, prompt_feedback: true}`
- `ticket_no_show`: `{ticket_id, customer_id}`
- `gatekeeper_toggled`: `{is_gatekeeper_paused}`
- `points_awarded`: `{customer_id, points_awarded, new_loyalty_points, on_time_streak, new_badges}`
