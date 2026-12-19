"""Auth REST endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from psycopg import AsyncConnection

from app.db import get_db
from app.modules.auth import service
from app.modules.auth.schemas import LanguageUpdateRequest, LoginRequest, RegisterRequest
from app.security import get_current_user

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post("/register", status_code=201)
async def register(
    req: RegisterRequest,
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.register_user(conn, req)


@router.post("/login")
async def login(
    req: LoginRequest,
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.login_user(conn, req.email, req.password)


@router.get("/me")
async def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": user}


@router.patch("/language")
async def update_language(
    req: LanguageUpdateRequest,
    user: dict[str, Any] = Depends(get_current_user),
    conn: AsyncConnection = Depends(get_db),
) -> dict[str, Any]:
    return await service.update_user_language(conn, user["user_id"], req.language)
