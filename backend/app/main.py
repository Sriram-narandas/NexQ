"""NexQ FastAPI Application Entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from psycopg import AsyncConnection

from app.config import get_settings
from app.db import close_pool, get_db, init_pool
from app.errors import register_exception_handlers
from app.ml_predictor import model_cache
from app.modules.auth.router import router as auth_router
from app.modules.counter_staff.router import router as staff_router
from app.modules.discovery.router import router as discovery_router
from app.modules.ml_engine.router import router as ml_router
from app.modules.notifications.router import router as notifications_router
from app.modules.qr_checkin.router import router as qr_router
from app.modules.queue.router import router as queue_router
from app.modules.rewards_feedback.router import router as rewards_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_pool()
    model_cache.preload_all()
    yield
    await close_pool()


settings = get_settings()
app = FastAPI(
    title="NexQ — AI-Powered Smart Business Experience Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(auth_router)
app.include_router(discovery_router)
app.include_router(queue_router)
app.include_router(qr_router)
app.include_router(staff_router)
app.include_router(rewards_router)
app.include_router(ml_router)
app.include_router(notifications_router)


@app.get("/api/v1/health", tags=["Health"])
async def health_check(conn: AsyncConnection = Depends(get_db)) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute("SELECT PostGIS_Version() AS postgis_version;")
        pg_row = await cur.fetchone()
    models_dir = settings.models_path
    loaded_models = len(list(models_dir.glob("model_*.joblib")))
    return {
        "status": "ok",
        "db": "connected",
        "postgis": pg_row["postgis_version"] if pg_row else "unknown",
        "ml_models_loaded": loaded_models,
    }
