# NexQ Project Context

## Current Phase
- **Active Phase:** Completed (All 6 Phases & Final Review Gate Passed)
- **Verification Summary:**
  - PostgreSQL 18 + PostGIS 3.6 (`imresamu/postgis:18-recent-bookworm`) healthy on port `5433` via `docker-compose.yml`.
  - `scripts/seed.py --reset`: 8 Hyderabad venues across `HOSPITAL`, `BANK`, `RETAIL`, `TECH`, 10 queues, 50 historical logs per queue, valid live tickets & HMAC-SHA256 QR passes.
  - `backend/`: 15/15 `pytest` tests passing (PostGIS discovery, crowd pins, Priority Pass ordering, Gatekeeper pause, appointment locking, 50-way concurrent QR race test, multi-counter `FOR UPDATE SKIP LOCKED`, local Scikit-Learn ML `< 5 ms` inference & no-regression guard, WebSocket streaming).
  - `frontend/`: `npm run build` (`tsc -b && vite build`) cleanly built with zero errors; live Uvicorn + Vite proxy verified end-to-end.

## Folder Structure
```text
NexQ/
├── .env
├── .env.example
├── .gitignore
├── BUILD_PLAN.md
├── CONTEXT.md
├── GEMINI.md
├── README.md
├── docker-compose.yml
├── db/
│   └── schema.sql
├── docs/
│   └── CONTRACTS.md
├── scripts/
│   └── seed.py
├── models/
│   └── .gitkeep
├── backend/
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── errors.py
│   │   ├── security.py
│   │   ├── ml_predictor.py
│   │   └── modules/
│   │       ├── auth/
│   │       ├── discovery/
│   │       ├── queue/
│   │       ├── qr_checkin/
│   │       ├── counter_staff/
│   │       ├── rewards_feedback/
│   │       ├── ml_engine/
│   │       └── notifications/
│   └── tests/
│       ├── conftest.py
│       ├── test_discovery_and_pins.py
│       ├── test_queue_and_appointments.py
│       ├── test_qr_security_and_concurrency.py
│       ├── test_ml_engine.py
│       └── test_websocket.py
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── index.html
    └── src/
        ├── main.tsx
        ├── App.tsx
        ├── index.css
        ├── types.ts
        ├── vite-env.d.ts
        ├── api/client.ts
        ├── hooks/useQueueStream.ts
        ├── utils/audioChime.ts
        ├── i18n/
        │   ├── index.ts
        │   ├── en.json
        │   ├── hi.json
        │   └── te.json
        └── components/
            ├── AuthPanel.tsx
            ├── DiscoverMap.tsx
            ├── LiveTicketPanel.tsx
            ├── RewardsWallet.tsx
            ├── StaffPortal.tsx
            └── OwnerDashboard.tsx
```

## API Status
All `/api/v1/*` REST, WebSocket, and SSE endpoints operational and verified.
