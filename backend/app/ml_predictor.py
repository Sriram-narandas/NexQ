"""Wait-time estimation: cached per-queue Scikit-Learn inference (< 5 ms), cold-start fallback, and crowd pins."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import joblib
import numpy as np

from app.config import get_settings

FEATURE_NAMES = [
    "people_ahead",
    "active_counters",
    "service_type_code",
    "hour_of_day",
    "day_of_week",
    "rolling_avg_service_mins",
]


class ModelCache:
    """Thread-safe in-memory cache for per-queue serialized Scikit-Learn artifacts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def model_file_path(self, queue_id: UUID | str) -> Path:
        return get_settings().models_path / f"model_{queue_id}.joblib"

    def preload_all(self) -> int:
        models_dir = get_settings().models_path
        count = 0
        for path in models_dir.glob("model_*.joblib"):
            qid = path.stem.removeprefix("model_")
            if self.get_artifact(qid) is not None:
                count += 1
        return count

    def get_artifact(self, queue_id: UUID | str) -> dict[str, Any] | None:
        key = str(queue_id)
        path = self.model_file_path(key)
        if not path.exists():
            with self._lock:
                self._cache.pop(key, None)
            return None

        mtime = path.stat().st_mtime
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and cached[0] == mtime:
                return cached[1]

        artifact = joblib.load(path)
        with self._lock:
            self._cache[key] = (mtime, artifact)
        return artifact

    def put_artifact(self, queue_id: UUID | str, mtime: float, artifact: dict[str, Any]) -> None:
        with self._lock:
            self._cache[str(queue_id)] = (mtime, artifact)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


model_cache = ModelCache()


def classify_crowd_pin(people_ahead: int, est_wait_mins: float) -> str:
    """
    Crowd pin thresholds (GEMINI.md & Section 4.7 Table 4.1):
      - RED:   people_ahead > 15 OR est_wait_mins > 35
      - AMBER: 6 <= people_ahead <= 15 OR 15 <= est_wait_mins <= 35
      - GREEN: people_ahead <= 5 AND est_wait_mins < 15
    """
    if people_ahead > 15 or est_wait_mins > 35.0:
        return "RED"
    if people_ahead >= 6 or est_wait_mins >= 15.0:
        return "AMBER"
    return "GREEN"


def compute_fallback_wait(
    people_ahead: int,
    active_counters: int,
    default_service_mins: float,
) -> float:
    """Cold-start analytical formula: W_fallback = (people_ahead / max(active_counters, 1)) * S_default."""
    return round((max(people_ahead, 0) / max(active_counters, 1)) * float(default_service_mins), 2)


def build_feature_vector(
    people_ahead: int,
    active_counters: int,
    service_type_code: int,
    rolling_avg_service_mins: float,
    at_time: datetime | None = None,
) -> np.ndarray:
    """Construct the 6-D vector [people_ahead, active_counters, service_type_code, hour_of_day, day_of_week, S_roll]."""
    ts = at_time or datetime.now(timezone.utc)
    return np.array(
        [
            [
                float(max(people_ahead, 0)),
                float(max(active_counters, 1)),
                float(service_type_code),
                float(ts.hour),
                float(ts.weekday()),
                float(rolling_avg_service_mins),
            ]
        ],
        dtype=np.float64,
    )


def predict_wait_mins(
    queue_id: UUID | str,
    people_ahead: int,
    active_counters: int,
    service_type_code: int,
    default_service_mins: float,
    rolling_avg_service_mins: float,
    completed_logs_count: int = 0,
    at_time: datetime | None = None,
) -> tuple[float, str]:
    """
    Execute < 5 ms local Scikit-Learn prediction if >= 30 logs and deployed .joblib exists;
    otherwise fall back automatically to analytical baseline W_fallback.
    """
    if people_ahead <= 0:
        return 0.0, "COLD_START" if completed_logs_count < 30 else "MODEL"

    if completed_logs_count >= 30:
        artifact = model_cache.get_artifact(queue_id)
        if artifact is not None and "estimator" in artifact:
            x_vec = build_feature_vector(
                people_ahead=people_ahead,
                active_counters=active_counters,
                service_type_code=service_type_code,
                rolling_avg_service_mins=rolling_avg_service_mins,
                at_time=at_time,
            )
            pred = float(artifact["estimator"].predict(x_vec)[0])
            return round(max(0.5, pred), 2), "MODEL"

    return compute_fallback_wait(people_ahead, active_counters, default_service_mins), "COLD_START"
