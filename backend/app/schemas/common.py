"""Shared API response schemas."""

from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    sqlite_ok: bool
    embedding_provider: str
    embedding_model: str
    reasoning_provider: str
    classifier_provider: str
