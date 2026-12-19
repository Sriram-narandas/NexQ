"""Pydantic schemas for counter status, call next, completion, no-show, and gatekeeper."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class CounterStatusRequest(BaseModel):
    status: Literal["ACTIVE", "IDLE", "CLOSED"]


class TicketActionRequest(BaseModel):
    ticket_id: str | None = None


class GatekeeperToggleRequest(BaseModel):
    is_paused: bool
