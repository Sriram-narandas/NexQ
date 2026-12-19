"""Pydantic schemas for QR check-in verification."""

from __future__ import annotations

from pydantic import BaseModel, Field


class QRVerifyRequest(BaseModel):
    qr_token: str = Field(..., min_length=10, max_length=1024)
