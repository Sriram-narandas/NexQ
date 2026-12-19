# NexQ Autonomous Build Plan

Execute phases strictly in order. Do not start the next phase until the current phase's Review Gate passes. Update checkboxes (`[x]`) in this file as you complete each task.

---

## Phase 1: Infrastructure, Schema, Contracts & Seeding
- [x] Read `NexQ Doc_final.pdf` completely (5-tier architecture, FR-1..FR-13, NFR-1..NFR-5, UML Class Diagram, Section 4.7 algorithms).
- [x] Create root folder structure: `backend/`, `frontend/`, `db/`, `docs/`, `scripts/`, `models/`.
- [x] Create `.env.example`, `.env`, `.gitignore`, `CONTEXT.md`, and `docker-compose.yml` (PostgreSQL 15 + PostGIS).
- [x] Write `db/schema.sql` with all 12 domain entities (`User`, `CustomerProfile`, `Business`, `Queue`, `QueueTicket`, `Counter`, `Staff`, `Appointment`, `QRCheckInPass`, `Rewards`, `PerQueueRegressionModel`, `ServiceLogAndFeedback`), enums, constraints, and PostGIS GIST spatial index.
- [x] Write `docs/CONTRACTS.md` freezing all REST endpoints, WebSocket/SSE events, JWT roles (`CUSTOMER`, `OWNER`, `STAFF`), and error response formats.
- [x] Write `scripts/seed.py` populating venues across `HOSPITAL`, `BANK`, `RETAIL`, `TECH`, queues, counters, staff/owner/customer demo accounts, rewards, and 40+ synthetic historical service logs per queue.
- [x] **Review Gate 1:** Start PostGIS via Docker, apply `db/schema.sql`, run `scripts/seed.py`, and verify a raw `ST_DWithin` query returns nearby venues in `< 50 ms`.

## Phase 2: Core Backend — Auth, Discovery & Virtual Queueing
- [x] Create `backend/requirements.txt`, initialize Python `.venv`, and install all dependencies.
- [x] Build FastAPI app skeleton (`app/main.py`, config, async `psycopg_pool`, standardized error handler, `GET /api/v1/health`).
- [x] Implement `auth` module: register/login, Argon2id hashing, PyJWT token generation, and role guards (`CUSTOMER`, `OWNER`, `STAFF`).
- [x] Implement `discovery` module (`GET /api/v1/discover`): PostGIS `ST_DWithin` radius search, sector filter, live waiting count, active counter count, analytical fallback wait time, and Green/Amber/Red crowd pin status.
- [x] Implement `queue` module: 1-click remote join generating formatted tickets (`NQ-{queue_id}-{seq}`), voluntary leave, advance morning/afternoon appointment booking with capacity locking, and Priority Pass ordering.
- [x] **Review Gate 2:** Verify JWT role enforcement (`401`/`403`), Green/Amber/Red pin classification, and Priority Pass insertion ahead of `WAITING` without displacing `CALLED`.

## Phase 3: Cryptographic QR Check-In, Multi-Counter Staff & Real-Time Streaming
- [x] Implement `qr_checkin` module: `HMAC-SHA256` payload signing on ticket/appointment creation and atomic single-use `POST /api/v1/qr/verify` (`SELECT ... FOR UPDATE`).
- [x] Implement `counter_staff` module: counter status selection (`ACTIVE`/`IDLE`/`CLOSED`), concurrency-safe `Call Next` (`FOR UPDATE SKIP LOCKED`), `Mark Completed` (writes `actual_wait_mins` & `actual_service_mins` to `ServiceLogAndFeedback`), `Decline / No-Show`, and Queue Gatekeeper toggle.
- [x] Implement `notifications` module: WebSocket / SSE hub broadcasting live queue position countdowns, `CALLED` alerts, and `Turn Approaching` alerts (`position_in_line <= 2`).
- [x] Implement `rewards_feedback` module: credit `+10 pts` and increment `on_time_streak` inside atomic check-in transaction, badge milestones, reward redemption, and 5-star post-visit rating (`+10 pts`) that recalculates `Business.reputation_score`.
- [x] **Review Gate 3:** Confirm valid QR returns `200`, immediate replay returns `401`, concurrent `Call Next` assigns distinct tickets, and Gatekeeper pause blocks new joins.

## Phase 4: Local Scikit-Learn ML Wait-Time Engine & Monthly Retraining
- [x] Implement per-queue EWMA tracker (`S_roll = 0.85 * S_roll + 0.15 * S_actual`) updated on every `Mark Completed`.
- [x] Implement 6-feature vector builder `[people_ahead, active_counters, service_type_code, hour_of_day, day_of_week, S_roll]` and in-memory cached `.joblib` inference (`< 5 ms`) with automatic cold-start fallback (`< 30` logs).
- [x] Implement owner-triggered monthly retraining endpoint (`POST /api/v1/owner/queues/{queue_id}/retrain`): 30-day log query, `|z-score| > 3.0` outlier filter, 80/20 split, Ridge/RF/GBM MAE & RMSE comparison, and atomic `.joblib` swap only on strict MAE improvement.
- [x] **Review Gate 4:** Benchmark 100 consecutive predictions (`p99 < 5 ms`), verify cold-start fallback on a new queue, and verify noisy logs that worsen MAE do NOT overwrite the deployed `.joblib` model.

## Phase 5: Frontend — Customer App & Zero-Hardware Business/Staff Portal
- [x] Scaffold `frontend/` with Vite + React + TypeScript and install dependencies (`react-leaflet`, `leaflet`, `qrcode.react`, `html5-qrcode`, `react-i18next`, `i18next`, `lucide-react`).
- [x] Build Auth flow (Customer / Staff / Owner login), API client, and WebSocket hook.
- [x] Build **Customer App**: Leaflet/OSM discovery map with Green/Amber/Red crowd pins & sector filters, 1-click remote join + appointment/Priority Pass modal, live ticket (`NQ-3-104`) with `qrcode.react` pass, Web Audio API chime (`position <= 2` or `CALLED`), 5-star feedback modal, and Rewards/Streaks/Badges wallet.
- [x] Build **Business & Staff Portal**: counter selector, live queue board, `Call Next` / `Mark Completed` / `No-Show`, Queue Gatekeeper toggle, `html5-qrcode` scanner + manual token tester, and Owner dashboard with **Retrain Model** button & MAE/RMSE metrics.
- [x] Add `react-i18next` with full **English (`EN`)**, **Hindi (`HI`)**, and **Telugu (`TE`)** translation files and header switcher that preserves active ticket & WebSocket state.
- [x] **Review Gate 5:** Run `npm run build` with zero TypeScript or bundle errors.

## Phase 6: Automated Test Suite & Documentation
- [x] Write and run `pytest` integration & concurrency suite covering:
  - PostGIS `ST_DWithin` radius accuracy & crowd pin thresholds
  - Priority Pass ordering & Gatekeeper pause rejection
  - Single-use QR valid scan, replay rejection (`401`), and 50 concurrent scan race test (0% double-redemption)
  - Concurrent multi-counter `Call Next` (0% duplicate tickets)
  - ML `< 5 ms` inference, cold-start fallback, and retraining no-regression guard
- [x] Write `README.md` with exact copy-paste startup instructions and seeded demo credentials (Customer, Staff, Owner).
- [x] **Final Review Gate:** All `pytest` tests pass, frontend builds cleanly, and full stack runs end-to-end.
