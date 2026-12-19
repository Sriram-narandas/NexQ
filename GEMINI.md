# NexQ — Project Rules & Architecture Invariants

You are the autonomous lead engineer building **NexQ: Discover, Navigate, Queue, Experience**.
Always follow `BUILD_PLAN.md` sequentially, checking off each item (`- [x]`) only after running its verification check.

## Reference Specification
- Primary spec: `NexQ Doc_final.pdf` (located in the workspace root).
- Keep `CONTEXT.md` updated with the current phase, folder tree, and API status.
- Keep `docs/CONTRACTS.md` as the single source of truth for REST routes, WebSocket/SSE events, and DB schemas.

## Tech Stack (Strict)
- **Database:** PostgreSQL 15+ with PostGIS (`GEOGRAPHY(Point, 4326)`, GIST index, `ST_DWithin`) via `docker-compose.yml`.
- **Backend:** Python 3.11+, FastAPI, Uvicorn, async PostgreSQL (`psycopg` + `psycopg_pool`), PyJWT, Argon2id (`pwdlib`), WebSockets/SSE.
- **ML Tier (100% Local):** Scikit-Learn (`Ridge`, `RandomForestRegressor`, `GradientBoostingRegressor`), pandas, NumPy, joblib. Zero external cloud AI/LLM APIs.
- **Frontend:** React + TypeScript + Vite, `react-leaflet` + OpenStreetMap (no paid map API key), `qrcode.react`, `html5-qrcode`, `react-i18next` (EN/HI/TE).

## Non-Negotiable Invariants
1. **No Placeholders:** Never leave `# TODO`, stub functions, or mock-only logic where real DB/ML/WS logic is specified.
2. **Crowd Pin Thresholds:**
   - Green: `people_ahead <= 5` AND `est_wait_mins < 15`
   - Amber: `6 <= people_ahead <= 15` OR `15 <= est_wait_mins <= 35`
   - Red: `people_ahead > 15` OR `est_wait_mins > 35`
3. **Priority Pass Ordering:** Inserts strictly ahead of standard `WAITING` tickets, never displacing a currently `CALLED` ticket.
4. **Cryptographic Single-Use QR Check-In:**
   - Payload `P = (ticket_id || queue_id || expires_at || nonce)` signed with `HMAC-SHA256(SECRET_KEY, P)`.
   - Verification runs in a single atomic PostgreSQL transaction (`SELECT ... FOR UPDATE`), checking signature, `now <= expires_at`, and `is_used == False`, then sets `is_used = True` and credits points/streak.
   - Any replay, expired token, or bad signature returns `401 Unauthorized` and logs the attempt.
5. **Multi-Counter Safety:** `Call Next` must use `FOR UPDATE SKIP LOCKED` so concurrent counters never claim the same ticket.
6. **Gatekeeper:** When `is_gatekeeper_paused = True`, block new remote joins cleanly while serving existing tickets.
7. **ML Retraining Safety:** Pull last 30 days of `ServiceLogAndFeedback`, filter `|z-score| > 3.0`, 80/20 split, compare MAE/RMSE across Ridge/RF/GBM, and atomically replace `models/model_{queue_id}.joblib` ONLY if validation MAE strictly improves. Fall back to `W_fallback = (people_ahead / max(active_counters, 1)) * S_default(service_type)` when logs `< 30`.
