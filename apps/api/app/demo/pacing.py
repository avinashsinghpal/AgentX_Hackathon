"""Configurable demo pacing helpers and friendly Investigation step labels."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from app.core.config import settings
from app.demo.library import is_scripted_mode


def pacing_scale() -> float:
    """Return effective pacing multiplier (0.0 disables all artificial delays)."""
    if not is_scripted_mode():
        return 0.0
    try:
        scale = float(getattr(settings, "DEMO_PACING_SCALE", 1.0))
    except (TypeError, ValueError):
        return 1.0
    if scale <= 0:
        return 0.0
    return min(scale, 5.0)


def _seeded_unit(seed: str) -> float:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big")
    return val / float(0xFFFFFFFF)


def typing_pause_seconds(seed: str) -> float:
    """Return seeded typing-indicator pause in [0.60, 1.20] seconds * DEMO_PACING_SCALE."""
    scale = pacing_scale()
    if scale <= 0:
        return 0.0
    ms = 600.0 + _seeded_unit(f"typing:{seed}") * 600.0
    return (ms / 1000.0) * scale


def step_pause_seconds(step_index: int, seed: str) -> float:
    """Return seeded Investigation step visibility pause in [0.70, 1.60] seconds * scale."""
    scale = pacing_scale()
    if scale <= 0:
        return 0.0
    ms = 700.0 + _seeded_unit(f"step:{seed}:{step_index}") * 900.0
    return (ms / 1000.0) * scale


def token_pause_seconds(token: str, seed: str, index: int) -> float:
    """Compute word streaming delay targeting 35-60 chars/sec with punctuation micro-pauses."""
    scale = pacing_scale()
    if scale <= 0:
        return 0.0
    chars_per_sec = 35.0 + _seeded_unit(f"cps:{seed}:{index}") * 25.0
    base = max(len(token), 1) / chars_per_sec
    stripped = token.rstrip()
    if stripped.endswith((".", "!", "?", "\u0964")):
        base += 0.09
    elif stripped.endswith((",", ";", ":")):
        base += 0.04
    return base * scale


async def sleep_if_paced(seconds: float) -> None:
    if seconds > 0:
        await asyncio.sleep(seconds)


def friendly_step_label(tool_name: str, outcome: str = "") -> str:
    """Map internal backend tool names to buyer-facing Investigation step labels."""
    name = (tool_name or "").strip().lower()
    mapping = {
        "lookup_order": "Checking your order",
        "verify_order_record": "Checking your order",
        "lookup_shipment": "Reading shipment history",
        "proactive_delay_monitor": "Reading shipment history",
        "check_delivery_coverage": "Checking delivery coverage",
        "evaluate_policy_rules": "Reviewing the seller's policy",
        "evaluate_policy": "Reviewing the seller's policy",
        "triage_complaint": "Reviewing complaint details",
        "create_approval_request": "Applying the decision",
        "record_policy_ineligible": "Applying the decision",
        "execute_action": "Applying the decision",
        "verify_action": "Verifying the outcome",
    }
    if name in mapping:
        return mapping[name]
    if "verify" in name:
        return "Verifying the outcome"
    if "policy" in name:
        return "Reviewing the seller's policy"
    if "shipment" in name or "courier" in name:
        return "Reading shipment history"
    if "coverage" in name or "pincode" in outcome.lower():
        return "Checking delivery coverage"
    return "Applying the decision"


def enrich_step_payload(step: dict[str, Any], duration_ms: int | None = None) -> dict[str, Any]:
    """Return a copy of an investigation step annotated with a human label and duration_ms."""
    enriched = dict(step)
    enriched.setdefault(
        "label",
        friendly_step_label(str(step.get("tool_name", "")), str(step.get("outcome", ""))),
    )
    if duration_ms is not None and "duration_ms" not in enriched:
        enriched["duration_ms"] = max(1, int(duration_ms))
    else:
        enriched.setdefault("duration_ms", 12)
    return enriched

