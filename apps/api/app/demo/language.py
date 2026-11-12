"""Lightweight deterministic language detector for English, Hindi, and Hinglish."""

from __future__ import annotations

import re

SUPPORTED_LANGUAGES = frozenset({"en", "hi", "hinglish"})

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD_RE = re.compile(r"[a-z]+")

# Multi-word phrases checked before single-token count
_HINGLISH_PHRASES = (
    "order nahi aaya",
    "paisa wapas",
    "paise wapas",
    "refund kab",
    "kab aayega",
    "kab milega",
    "kya hua",
    "batao na",
    "plz help",
    "kar do",
    "kardo",
    "ho gaya",
    "nahi mila",
    "nahin mila",
    "toot gaya",
    "toota hua",
)

# Distinctive Romanized-Hindi tokens (chosen to avoid collisions with English)
_HINGLISH_WORDS = frozenset(
    {
        "abhi",
        "aaya",
        "aayi",
        "aayega",
        "aayegi",
        "bataiye",
        "batao",
        "bhai",
        "bhej",
        "bhejo",
        "chahiye",
        "chaahiye",
        "dekho",
        "dhanyawad",
        "galat",
        "gaya",
        "gayi",
        "haan",
        "hai",
        "hain",
        "hoga",
        "hogi",
        "hua",
        "hui",
        "jaldi",
        "kab",
        "kaise",
        "kardo",
        "karna",
        "karo",
        "kharaab",
        "kharab",
        "kijiye",
        "kitna",
        "kitne",
        "kripya",
        "kuch",
        "kya",
        "kyon",
        "kyu",
        "kyunki",
        "lekin",
        "lena",
        "mera",
        "mere",
        "meri",
        "mila",
        "milega",
        "mili",
        "mujhe",
        "nahi",
        "nahin",
        "nuksan",
        "paisa",
        "paise",
        "par",
        "pasand",
        "phata",
        "ruk",
        "ruka",
        "sahi",
        "sakta",
        "sakti",
        "saman",
        "samaana",
        "shukriya",
        "thik",
        "theek",
        "toota",
        "tooti",
        "turant",
        "waapsi",
        "wapas",
        "wapis",
        "yaar",
    }
)


def normalize_language(lang: str | None) -> str:
    candidate = (lang or "en").strip().lower()
    return candidate if candidate in SUPPORTED_LANGUAGES else "en"


def detect_message_language(text: str | None) -> str | None:
    """Detect language from a single message, or None if indeterminate/too neutral."""
    raw = (text or "").strip()
    if not raw:
        return None

    if _DEVANAGARI_RE.search(raw):
        return "hi"

    lowered = raw.lower()
    for phrase in _HINGLISH_PHRASES:
        if phrase in lowered:
            return "hinglish"

    tokens = _LATIN_WORD_RE.findall(lowered)
    if not tokens:
        return None

    hits = sum(1 for tok in tokens if tok in _HINGLISH_WORDS)
    if hits >= 2:
        return "hinglish"
    if hits == 1:
        # Unambiguous single-word markers indicate Hinglish even in a short sentence
        strong_hits = [
            tok
            for tok in tokens
            if tok
            in {
                "bhai",
                "kab",
                "kya",
                "mera",
                "meri",
                "mere",
                "mujhe",
                "nahi",
                "nahin",
                "paisa",
                "paise",
                "wapas",
                "wapis",
                "hai",
                "hain",
                "shukriya",
                "dhanyawad",
                "kardo",
                "karo",
                "kijiye",
                "toota",
                "kharaab",
                "kharab",
                "galat",
                "theek",
                "jaldi",
            }
        ]
        if strong_hits:
            return "hinglish"

    if len(tokens) >= 4:
        return "en"
    # Very short neutral Latin replies ("ok", "done", "photo uploaded", "yes")
    if len(tokens) >= 2 and any(
        w in tokens
        for w in ("please", "refund", "order", "return", "where", "when", "why", "damaged", "photo", "uploaded")
    ):
        return "en"
    return None


def detect_case_language(
    current_text: str | None,
    *,
    preferred_language: str | None = "en",
    prior_buyer_messages: list[str] | None = None,
) -> str:
    """Detect buyer language while keeping case language stable unless buyer clearly switches."""
    preferred = normalize_language(preferred_language)
    detected_current = detect_message_language(current_text)

    prior_detected: str | None = None
    for msg in reversed(prior_buyer_messages or []):
        d = detect_message_language(msg)
        if d is not None:
            prior_detected = d
            break

    case_baseline = prior_detected or preferred

    if detected_current is None:
        return case_baseline

    # Devanagari or explicit Hinglish always takes immediate effect
    if detected_current in {"hi", "hinglish"}:
        return detected_current

    # Switching from hi/hinglish to English requires clear multi-word English text
    tokens = _LATIN_WORD_RE.findall((current_text or "").lower())
    if case_baseline in {"hi", "hinglish"} and len(tokens) < 4:
        return case_baseline

    return detected_current

