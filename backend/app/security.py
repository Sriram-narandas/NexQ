"""Security helpers: Argon2id hashing, PyJWT tokens, RBAC guards, and HMAC-SHA256 QR signing."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import AsyncConnection
from pwdlib import PasswordHash

from app.config import get_settings
from app.db import get_db
from app.errors import AppError

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return password_hasher.verify(plain_password, password_hash)


def create_access_token(user_id: UUID | str, role: str, email: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AppError("UNAUTHORIZED", "Authentication token has expired.", 401) from exc
    except jwt.PyJWTError as exc:
        raise AppError("UNAUTHORIZED", "Invalid authentication token.", 401) from exc


async def _load_user_context(conn: AsyncConnection, user_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT u.user_id, u.name, u.phone, u.email, u.role::text AS role,
                   u.language::text AS language, u.created_at,
                   cp.customer_id, cp.on_time_streak, cp.loyalty_points, cp.badges,
                   s.staff_id, s.business_id AS staff_business_id, s.role::text AS staff_role
            FROM users u
            LEFT JOIN customer_profiles cp ON cp.user_id = u.user_id
            LEFT JOIN staff s ON s.user_id = u.user_id
            WHERE u.user_id = %s;
            """,
            (user_id,),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError("UNAUTHORIZED", "Missing or malformed Authorization bearer token.", 401)
    claims = decode_access_token(credentials.credentials)
    user_id = claims.get("sub")
    if not user_id:
        raise AppError("UNAUTHORIZED", "Token missing subject claim.", 401)
    user = await _load_user_context(conn, user_id)
    if user is None:
        raise AppError("UNAUTHORIZED", "Authenticated user record not found.", 401)
    return user


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any] | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    claims = decode_access_token(credentials.credentials)
    user_id = claims.get("sub")
    if not user_id:
        return None
    return await _load_user_context(conn, user_id)


def require_role(*allowed_roles: str):
    async def _guard(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise AppError(
                "FORBIDDEN",
                f"Access requires role in {list(allowed_roles)}, got {user['role']}.",
                403,
            )
        return user

    return _guard


def sign_qr_token(
    subject_id: str,
    queue_id: UUID | str,
    expires_at: datetime,
    secret_key: str | None = None,
) -> tuple[str, str]:
    """Generate canonical payload P = (subject_id || queue_id || expires_at || nonce) + HMAC-SHA256."""
    key = secret_key or get_settings().SECRET_KEY
    nonce = secrets.token_hex(8)
    expires_ts = int(expires_at.timestamp())
    payload = f"{subject_id}|{queue_id}|{expires_ts}|{nonce}"
    sig = hmac.new(
        key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"NEXQ.{subject_id}.{queue_id}.{expires_ts}.{nonce}.{sig}", nonce


def parse_and_verify_qr_token(
    qr_token: str,
    secret_key: str | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    """
    Parse and verify HMAC-SHA256 signature + expiration timestamp.
    Returns (is_valid_sig_and_unexpired, parsed_fields_or_None, failure_code).
    """
    key = secret_key or get_settings().SECRET_KEY
    parts = qr_token.strip().split(".")
    if len(parts) != 6 or parts[0] != "NEXQ":
        return False, None, "QR_INVALID_SIGNATURE"

    _, subject_id, queue_id, expires_str, nonce, provided_sig = parts
    try:
        expires_ts = int(expires_str)
    except ValueError:
        return False, None, "QR_INVALID_SIGNATURE"

    payload = f"{subject_id}|{queue_id}|{expires_ts}|{nonce}"
    expected_sig = hmac.new(
        key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_sig, provided_sig):
        return False, None, "QR_INVALID_SIGNATURE"

    now_ts = int(datetime.now(timezone.utc).timestamp())
    if now_ts > expires_ts:
        return False, {
            "subject_id": subject_id,
            "queue_id": queue_id,
            "expires_ts": expires_ts,
            "nonce": nonce,
        }, "QR_EXPIRED"

    return True, {
        "subject_id": subject_id,
        "queue_id": queue_id,
        "expires_ts": expires_ts,
        "nonce": nonce,
    }, "OK"
