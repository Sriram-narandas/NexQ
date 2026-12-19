"""Shared pytest fixtures resetting seeded PostgreSQL + PostGIS state cleanly."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.main import app  # noqa: E402
from app.ml_predictor import model_cache  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


def _clean_models() -> None:
    models_dir = ROOT_DIR / "models"
    for p in models_dir.glob("model_*.joblib"):
        p.unlink(missing_ok=True)
    model_cache.clear()


@pytest.fixture(scope="session", autouse=True)
def clean_initial_and_final_state():
    _clean_models()
    seed_database(reset=True)
    yield
    _clean_models()
    seed_database(reset=True)


@pytest.fixture()
def fresh_seed():
    _clean_models()
    seed_database(reset=True)


@pytest_asyncio.fixture()
async def api_client(fresh_seed):
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


async def login_as(client: httpx.AsyncClient, email: str, password: str = "Password123!") -> dict:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {
        "token": data["access_token"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
        "user": data["user"],
    }
