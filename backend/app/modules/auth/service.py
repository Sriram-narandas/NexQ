"""Authentication service logic using Argon2id and PyJWT."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from app.errors import AppError
from app.modules.auth.schemas import RegisterRequest
from app.security import (
    _load_user_context,
    create_access_token,
    hash_password,
    verify_password,
)


async def register_user(conn: AsyncConnection, req: RegisterRequest) -> dict[str, Any]:
    if req.role == "STAFF" and req.business_id is None:
        raise AppError(
            "VALIDATION_ERROR",
            "business_id is required when registering a STAFF user.",
            422,
        )

    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT user_id FROM users WHERE LOWER(email) = LOWER(%s) OR phone = %s;",
            (req.email, req.phone),
        )
        if await cur.fetchone() is not None:
            raise AppError(
                "EMAIL_OR_PHONE_EXISTS",
                "An account with that email or phone number already exists.",
                409,
            )

        pw_hash = hash_password(req.password)
        await cur.execute(
            """
            INSERT INTO users (name, phone, email, password_hash, role, language)
            VALUES (%s, %s, LOWER(%s), %s, %s::user_role, %s::ui_language)
            RETURNING user_id, role::text AS role, email;
            """,
            (req.name, req.phone, req.email, pw_hash, req.role, req.language),
        )
        user_row = await cur.fetchone()
        user_id = user_row["user_id"]

        if req.role == "CUSTOMER":
            await cur.execute(
                """
                INSERT INTO customer_profiles (user_id, on_time_streak, loyalty_points, badges, preferences)
                VALUES (%s, 0, 0, '[]'::jsonb, '{"audio_chime": true}'::jsonb);
                """,
                (user_id,),
            )
        elif req.role == "STAFF":
            await cur.execute(
                "SELECT business_id FROM businesses WHERE business_id = %s;",
                (req.business_id,),
            )
            if await cur.fetchone() is None:
                raise AppError("NOT_FOUND", "Target business_id not found.", 404)
            await cur.execute(
                """
                INSERT INTO staff (user_id, business_id, name, role, phone)
                VALUES (%s, %s, %s, %s::staff_role, %s);
                """,
                (user_id, req.business_id, req.name, req.staff_role, req.phone),
            )

    await conn.commit()
    user_ctx = await _load_user_context(conn, str(user_id))
    token = create_access_token(user_id, user_row["role"], user_row["email"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_ctx,
    }


async def login_user(conn: AsyncConnection, email: str, password: str) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT user_id, email, password_hash, role::text AS role
            FROM users
            WHERE LOWER(email) = LOWER(%s);
            """,
            (email,),
        )
        row = await cur.fetchone()

    if row is None or not verify_password(password, row["password_hash"]):
        raise AppError("INVALID_CREDENTIALS", "Invalid email or password.", 401)

    user_ctx = await _load_user_context(conn, str(row["user_id"]))
    token = create_access_token(row["user_id"], row["role"], row["email"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_ctx,
    }


async def update_user_language(
    conn: AsyncConnection,
    user_id: UUID | str,
    language: str,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE users
            SET language = %s::ui_language
            WHERE user_id = %s
            RETURNING user_id;
            """,
            (language, user_id),
        )
        if await cur.fetchone() is None:
            raise AppError("NOT_FOUND", "User not found.", 404)
    await conn.commit()
    user_ctx = await _load_user_context(conn, str(user_id))
    return {"user": user_ctx}
