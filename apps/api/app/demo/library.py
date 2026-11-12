"""Loader, slot renderer, and validator for SellerResolve scripted response YAML files."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import settings
from app.services.llm.client import sanitize_no_emoji

RESPONSES_DIR = Path(__file__).resolve().parent / "responses"
SUPPORTED_LANGUAGES = ("en", "hi", "hinglish")

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U0001F1E6-\U0001F1FF\U00002600-\U000026FF]",
    flags=re.UNICODE,
)


class _SafeFormatDict(dict[str, Any]):
    """Dictionary for str.format_map that preserves graceful empty strings for unset keys."""

    def __missing__(self, key: str) -> str:
        return ""


def is_demo_mode_active() -> bool:
    """Return True only when DEMO_MODE=True outside production/staging."""
    env = (getattr(settings, "ENV", "development") or "development").strip().lower()
    if env in {"production", "prod", "staging"}:
        return False
    return bool(getattr(settings, "DEMO_MODE", False))


def is_scripted_mode() -> bool:
    """Return True when Demo Mode is active and LLM_PROVIDER is set to 'scripted'."""
    if not is_demo_mode_active():
        return False
    return (getattr(settings, "LLM_PROVIDER", "") or "").strip().lower() == "scripted"


def _load_single_yaml(lang: str) -> dict[str, Any]:
    path = RESPONSES_DIR / f"{lang}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Scripted response file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid YAML root mapping in {path}")
    return raw


@lru_cache(maxsize=1)
def load_response_library() -> dict[str, dict[str, Any]]:
    """Load all language YAML banks once per process."""
    return {lang: _load_single_yaml(lang) for lang in SUPPORTED_LANGUAGES}


def clear_response_library_cache() -> None:
    """Clear cached YAML dictionaries (useful in tests)."""
    load_response_library.cache_clear()


def render_template(template: str, slots: dict[str, Any]) -> str:
    """Safely substitute real DB values into a template and strip any emoji."""
    rendered = str(template).format_map(_SafeFormatDict(slots))
    rendered = re.sub(r"[ \t]{2,}", " ", rendered).strip()
    return sanitize_no_emoji(rendered)


def _normalize_lang(language: str | None) -> str:
    code = (language or "en").strip().lower()
    return code if code in SUPPORTED_LANGUAGES else "en"


def get_scenario_variants(
    scenario_key: str,
    stage: str,
    language: str = "en",
) -> list[str]:
    """Fetch variants for (scenario_key, stage, language) with English fallback."""
    lib = load_response_library()
    lang = _normalize_lang(language)

    for candidate_lang in (lang, "en"):
        scenarios = lib[candidate_lang].get("scenarios") or {}
        block = scenarios.get(scenario_key)
        if isinstance(block, dict):
            variants = block.get(stage)
            if isinstance(variants, list) and variants:
                return [str(v) for v in variants]

    fallback_key = {
        "executed": "generic_executed",
        "needs_approval": "generic_needs_approval",
        "not_eligible": "generic_not_eligible",
    }.get(stage, "generic_not_eligible")

    for candidate_lang in (lang, "en"):
        block = (lib[candidate_lang].get("scenarios") or {}).get(fallback_key) or {}
        variants = block.get(stage)
        if isinstance(variants, list) and variants:
            return [str(v) for v in variants]

    return ["Case {case_ref} for order {order_number} has been updated. {reason_summary}"]


def get_intent_variants(intent: str, language: str = "en") -> list[str]:
    """Fetch intent variants for (intent, language), falling back to unmatched_note."""
    lib = load_response_library()
    lang = _normalize_lang(language)
    key = "unmatched_note" if intent == "unmatched" else intent

    for candidate_lang in (lang, "en"):
        intents = lib[candidate_lang].get("intents") or {}
        variants = intents.get(key)
        if isinstance(variants, list) and variants:
            return [str(v) for v in variants]

    for candidate_lang in (lang, "en"):
        variants = (lib[candidate_lang].get("intents") or {}).get("unmatched_note")
        if isinstance(variants, list) and variants:
            return [str(v) for v in variants]

    return ["Your note on case {case_ref} for order {order_number} has been recorded."]


def get_summary_variants(summary_key: str, language: str = "en") -> list[str]:
    """Fetch seller/system summary variants for (summary_key, language)."""
    lib = load_response_library()
    lang = _normalize_lang(language)

    for candidate_lang in (lang, "en"):
        summaries = lib[candidate_lang].get("summaries") or {}
        variants = summaries.get(summary_key)
        if isinstance(variants, list) and variants:
            return [str(v) for v in variants]

    return ["Case {case_ref} ({order_number}): {reason_summary}"]


def get_notification_template(event_type: str, language: str = "en") -> tuple[str, str]:
    """Fetch notification (title, body) templates for (event_type, language)."""
    lib = load_response_library()
    lang = _normalize_lang(language)

    for candidate_lang in (lang, "en"):
        notifications = lib[candidate_lang].get("notifications") or {}
        item = notifications.get(event_type)
        if isinstance(item, dict) and item.get("title") and item.get("body"):
            return str(item["title"]), str(item["body"])

    return ("Update on {case_ref}", "Case {case_ref} on order {order_number} has a new update.")


def response_library_stats() -> dict[str, Any]:
    """Return exact counts of keys and variants per language across YAML banks."""
    lib = load_response_library()
    per_language: dict[str, dict[str, Any]] = {}
    all_keys: set[str] = set()

    for lang, data in lib.items():
        scenario_entries = 0
        scenario_variants = 0
        for sc_name, stages in (data.get("scenarios") or {}).items():
            for stage_name, variants in (stages or {}).items():
                all_keys.add(f"scenarios.{sc_name}.{stage_name}")
                scenario_entries += 1
                scenario_variants += len(variants or [])

        intent_map = data.get("intents") or {}
        intent_variants = sum(len(v or []) for v in intent_map.values())
        for intent_name in intent_map:
            all_keys.add(f"intents.{intent_name}")

        summary_map = data.get("summaries") or {}
        summary_variants = sum(len(v or []) for v in summary_map.values())
        for summary_name in summary_map:
            all_keys.add(f"summaries.{summary_name}")

        notif_map = data.get("notifications") or {}
        for notif_name in notif_map:
            all_keys.add(f"notifications.{notif_name}")

        unmatched_count = len(intent_map.get("unmatched_note") or [])
        per_language[lang] = {
            "scenario_stage_keys": scenario_entries,
            "scenario_variants": scenario_variants,
            "intent_keys": len(intent_map),
            "intent_variants": intent_variants,
            "unmatched_variants": unmatched_count,
            "summary_keys": len(summary_map),
            "summary_variants": summary_variants,
            "notification_keys": len(notif_map),
            "total_templates": scenario_variants + intent_variants + summary_variants + len(notif_map),
        }

    return {
        "languages": list(SUPPORTED_LANGUAGES),
        "unique_key_count": len(all_keys),
        "per_language": per_language,
    }


def lint_response_library() -> list[str]:
    """Validate structure, variant minimums, and zero-emoji constraint across all YAMLs."""
    errors: list[str] = []
    lib = load_response_library()

    en_scenarios = lib["en"].get("scenarios") or {}
    en_intents = lib["en"].get("intents") or {}
    en_summaries = lib["en"].get("summaries") or {}
    en_notifs = lib["en"].get("notifications") or {}

    for lang, data in lib.items():
        scenarios = data.get("scenarios") or {}
        for sc_key, stages in en_scenarios.items():
            if sc_key not in scenarios:
                errors.append(f"{lang}.yaml missing scenario '{sc_key}'")
                continue
            for stage_key in stages:
                variants = (scenarios[sc_key] or {}).get(stage_key)
                if not isinstance(variants, list) or len(variants) < 2:
                    errors.append(f"{lang}.yaml scenario '{sc_key}.{stage_key}' needs >= 2 variants")
                else:
                    for idx, text in enumerate(variants):
                        if _EMOJI_RE.search(str(text)):
                            errors.append(f"{lang}.yaml emoji found in scenarios.{sc_key}.{stage_key}[{idx}]")

        intents = data.get("intents") or {}
        for intent_key in en_intents:
            variants = intents.get(intent_key)
            min_required = 6 if intent_key == "unmatched_note" else 2
            if not isinstance(variants, list) or len(variants) < min_required:
                errors.append(
                    f"{lang}.yaml intent '{intent_key}' needs >= {min_required} variants"
                )
            else:
                for idx, text in enumerate(variants):
                    if _EMOJI_RE.search(str(text)):
                        errors.append(f"{lang}.yaml emoji found in intents.{intent_key}[{idx}]")

        summaries = data.get("summaries") or {}
        for sum_key in en_summaries:
            variants = summaries.get(sum_key)
            if not isinstance(variants, list) or len(variants) < 2:
                errors.append(f"{lang}.yaml summary '{sum_key}' needs >= 2 variants")
            else:
                for idx, text in enumerate(variants):
                    if _EMOJI_RE.search(str(text)):
                        errors.append(f"{lang}.yaml emoji found in summaries.{sum_key}[{idx}]")

        notifs = data.get("notifications") or {}
        for notif_key in en_notifs:
            entry = notifs.get(notif_key)
            if not isinstance(entry, dict) or not entry.get("title") or not entry.get("body"):
                errors.append(f"{lang}.yaml notification '{notif_key}' missing title/body")
            else:
                if _EMOJI_RE.search(str(entry["title"])) or _EMOJI_RE.search(str(entry["body"])):
                    errors.append(f"{lang}.yaml emoji found in notifications.{notif_key}")

    return errors

