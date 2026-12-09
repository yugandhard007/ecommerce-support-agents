"""Runtime settings, all read from environment variables so nothing is hard-coded."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _today() -> date:
    # The demo store is frozen in time so return windows are reproducible.
    return date.fromisoformat(os.getenv("STORE_TODAY", "2026-12-01"))


@dataclass(frozen=True)
class Settings:
    region: str = field(default_factory=lambda: os.getenv("AWS_REGION", "us-west-2"))
    # Supervisor needs the stronger model (routing + final answer); specialists do
    # narrow tool calls and can run on a cheaper one. Both are overridable.
    supervisor_model: str = field(
        default_factory=lambda: os.getenv("SUPERVISOR_MODEL_ID", "us.anthropic.claude-sonnet-4-6"))
    specialist_model: str = field(
        default_factory=lambda: os.getenv("SPECIALIST_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0"))
    db_path: Path = field(default_factory=lambda: Path(os.getenv("STORE_DB", ROOT / "data" / "store.db")))
    actions_table: str | None = field(default_factory=lambda: os.getenv("ACTIONS_TABLE"))
    memory_id: str | None = field(default_factory=lambda: os.getenv("MEMORY_ID"))
    today: date = field(default_factory=_today)


def get_settings() -> Settings:
    return Settings()
