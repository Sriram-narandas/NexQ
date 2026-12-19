"""Pydantic schemas for rewards redemption and post-visit feedback."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SubmitFeedbackRequest(BaseModel):
    ticket_id: str = Field(..., min_length=3, max_length=64)
    star_rating: int = Field(..., ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
