# NexQ — AI-Powered Smart Business Experience Platform

> **Discover · Navigate · Queue · Experience**

NexQ eliminates blind walk-in waiting by uniting **PostgreSQL + PostGIS** geospatial crowd discovery, **1-click remote virtual queueing** (`NQ-{queue}-{seq}`), **cryptographically signed single-use QR check-ins** (`HMAC-SHA256`), **zero-hardware multi-counter staff operations** (`FOR UPDATE SKIP LOCKED`), **WebSocket/SSE live position updates**, **gamified rewards & 5-star reviews**, **EN/HI/TE localization**, and **100% local Scikit-Learn wait-time regression** with monthly owner retraining.

---

## Architecture Overview

- **Tier 1 (Client & Frontend):** React 19 + TypeScript + Vite, `react-leaflet` + OpenStreetMap, `qrcode.react`, `html5-qrcode`, Web Audio API chimes, `react-i18next` (`EN`, `HI`, `TE`).
- **Tier 2 & 3 (API Gateway & Modular Backend):** Python FastAPI + Uvicorn, async `psycopg` v3 + `psycopg_pool`, PyJWT RBAC (`CUSTOMER`, `OWNER`, `STAFF`), Argon2id (`pwdlib`), WebSockets & SSE.
- **Tier 4 (Local ML Engine — Zero Cloud AI APIs):** Per-queue `models/model_{queue_id}.joblib` (`Ridge`, `RandomForestRegressor`, `GradientBoostingRegressor`), `< 5 ms` cached inference, EWMA rolling service speed, cold-start fallback, and monthly owner retraining (`|z| > 3.0` outlier filtering, 80/20 split, strict MAE no-regression guard).
- **Tier 5 (Data Persistence):** PostgreSQL 18 + PostGIS 3.6 (`GEOGRAPHY(Point, 4326)` + GIST index + `ST_DWithin`).

---

## Quick Start (Copy-Paste)

### 1. Prerequisites
- Docker Desktop (running)
- Python 3.11+ (verified on Python 3.14 ARM64)
- Node.js 20+ & npm

### 2. Environment & PostGIS Database
```bash
cp .env.example .env
docker compose up -d
```
Wait ~5 seconds for PostgreSQL + PostGIS to report `healthy` (runs on host port `5433`, configured in `.env` and `docker-compose.yml`).

### 3. Python Virtual Environment, Dependencies & Seed Data
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python scripts/seed.py --reset
```

### 4. Start the Backend Server (FastAPI + Uvicorn)
```bash
cd backend
../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Health check: `http://localhost:8000/api/v1/health`

### 5. Start the Frontend App (React + Vite)
Open a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open **`http://localhost:5173`** in your browser.

---

## Seeded Demo Credentials

All seeded demo accounts use password: **`Password123!`**

| Role | Email | Notes |
| --- | --- | --- |
| **Customer (EN)** | `customer@nexq.app` | 120 loyalty pts, 4-visit streak, unlocked badges |
| **Customer (TE)** | `priya@nexq.app` | Telugu UI default, active ticket in Apollo OPD |
| **Customer (HI)** | `rahul@nexq.app` | Hindi UI default, active ticket in iFix Tech Care |
| **Staff (Hospital)** | `staff@nexq.app` | Apollo Care Clinic & Diagnostics counter portal |
| **Staff (Bank)** | `staff.bank@nexq.app` | State Metro Bank — Jubilee Branch |
| **Staff (Retail)** | `staff.retail@nexq.app` | FreshMart Express Superstore |
| **Staff (Tech)** | `staff.tech@nexq.app` | iFix Authorized Tech Care |
| **Business Owner** | `owner@nexq.app` | Owns Apollo Care, State Metro Bank, FreshMart, iFix Tech (full ML Retrain access) |

---

## Verification & Automated Tests

### Run Full Backend Integration & Concurrency Test Suite
```bash
cd backend
../.venv/bin/pytest -v
```

### Build Frontend Production Bundle
```bash
cd frontend
npm run build
```
