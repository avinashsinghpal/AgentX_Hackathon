"""Demo Mode package (guarded by DEMO_MODE=true in non-production environments)."""

from __future__ import annotations

from app.core.config import settings


def is_demo_mode_active() -> bool:
    """Return True only when DEMO_MODE is enabled outside production/staging."""
    env = (getattr(settings, "ENV", "development") or "development").strip().lower()
    if env in {"production", "prod", "staging"}:
        return False
    return bool(getattr(settings, "DEMO_MODE", False))


def is_scripted_mode() -> bool:
    """Return True when DEMO_MODE is active and LLM_PROVIDER is 'scripted'."""
    if not is_demo_mode_active():
        return False
    provider = (getattr(settings, "LLM_PROVIDER", "fake") or "fake").strip().lower()
    return provider == "scripted"


def message_source() -> str:
    """Return the persisted source tag for composed messages."""
    return "scripted" if is_scripted_mode() else "live"


__all__ = ["is_demo_mode_active", "is_scripted_mode", "message_source"]

