"""Pydantic schemas for virtual queue joining and appointment booking."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class JoinQueueRequest(BaseModel):
    is_priority_pass: bool = False


class BookAppointmentRequest(BaseModel):
    queue_id: UUID
    slot_date: date
    slot_period: Literal["MORNING", "AFTERNOON"]
    is_priority_pass: bool = False
