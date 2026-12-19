"""Pydantic schemas for authentication and user settings."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=6, max_length=30)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["CUSTOMER", "OWNER", "STAFF"] = "CUSTOMER"
    language: Literal["EN", "HI", "TE"] = "EN"
    business_id: UUID | None = None
    staff_role: Literal["CASHIER", "MANAGER", "SUPPORT"] = "CASHIER"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class LanguageUpdateRequest(BaseModel):
    language: Literal["EN", "HI", "TE"]
