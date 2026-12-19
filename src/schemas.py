"""Versioned schemas, constants, and validation helpers for Study Hub."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

VOCAB_SCHEMA_VERSION = 1
STATE_SCHEMA_VERSION = 1
COURSE_SCHEMA_VERSION = 1
LANGUAGES_SCHEMA_VERSION = 1

CEFR_LEVELS: tuple[str, ...] = ("A1", "A2", "B1", "B2", "C1")

VOCAB_GROUPS: tuple[str, ...] = (
    "daily_spoken",
    "formal_written",
    "business_economics",
    "phrasal_verbs",
)

GROUP_LABELS: dict[str, str] = {
    "daily_spoken": "Daily Spoken",
    "formal_written": "Formal Written",
    "business_economics": "Business & Economics",
    "phrasal_verbs": "Phrasal Verbs",
}

COMMON_POS_TAGS: tuple[str, ...] = (
    "noun",
    "verb",
    "adjective",
    "adverb",
    "phrasal verb",
    "preposition",
    "conjunction",
    "idiom",
    "expression",
)

VALID_RATINGS: tuple[str, ...] = ("again", "hard", "good", "easy")
VALID_NAMESPACE_KINDS: tuple[str, ...] = ("vocab", "courses")

DEFAULT_AI_PREFERENCES: dict[str, Any] = {
    "enabled": False,
    "provider": "ollama",
    "ollama_base_url": "http://localhost:11434",
    "ollama_model": "llama3.1:8b",
    "timeout_seconds": 15,
    "gemini_model": "gemini-2.5-flash",
    "openai_base_url": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(text: str) -> str:
    """Create a stable ASCII slug suitable for IDs and filenames."""
    normalized = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    if cleaned:
        return cleaned
    digest = hashlib.sha1(str(text).encode("utf-8")).hexdigest()[:8]
    return f"item-{digest}"


def make_vocab_id(language: str, term: str, pos: str = "") -> str:
    """Build a deterministic card ID for a vocabulary entry."""
    lang_slug = slugify(language or "en")
    term_slug = slugify(term)
    pos_slug = slugify(pos) if pos and pos.strip() else "general"
    return f"{lang_slug}:{term_slug}:{pos_slug}"


def make_course_card_id(course_slug: str, prompt: str) -> str:
    """Build a deterministic card ID for an isolated course card."""
    c_slug = slugify(course_slug)
    digest = hashlib.sha1(prompt.strip().lower().encode("utf-8")).hexdigest()[:10]
    return f"course:{c_slug}:{digest}"


def parse_tags(raw_tags: Any) -> list[str]:
    """Normalize tags from a list or semicolon/comma-separated string."""
    if raw_tags is None:
        return []
    if isinstance(raw_tags, list):
        items = [str(item).strip() for item in raw_tags]
    else:
        text = str(raw_tags).strip()
        if not text:
            return []
        sep = ";" if ";" in text else ","
        items = [part.strip() for part in text.split(sep)]
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item and item.lower() not in seen:
            seen.add(item.lower())
            result.append(item)
    return result


def normalize_vocab_entry(raw: dict[str, Any], default_language: str = "en") -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize a raw vocabulary dict into the versioned entry schema.

    Returns (normalized_entry, error_message). If invalid, normalized_entry is None.
    """
    if not isinstance(raw, dict):
        return None, "Entry must be a JSON object."

    term = str(raw.get("term") or raw.get("word") or "").strip()
    meaning = str(raw.get("meaning") or raw.get("meaning_en") or raw.get("definition") or "").strip()
    meaning_tr = str(raw.get("meaning_tr") or raw.get("turkish") or "").strip()
    explanation_tr = str(raw.get("explanation_tr") or "").strip()
    if not term:
        return None, "Missing required field: 'term'."
    if not meaning and not meaning_tr:
        return None, f"Missing required field 'meaning' for term '{term}'."

    language = slugify(str(raw.get("language") or default_language or "en"))
    pos = str(raw.get("pos") or raw.get("part_of_speech") or "unspecified").strip().lower() or "unspecified"

    raw_level = str(raw.get("level") or raw.get("cefr") or "B1").strip().upper()
    level = raw_level if raw_level in CEFR_LEVELS else "B1"

    raw_group = str(raw.get("group") or raw.get("category") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if not raw_group:
        group = "phrasal_verbs" if "phrasal" in pos else "daily_spoken"
    elif raw_group in VOCAB_GROUPS:
        group = raw_group
    else:
        group = "daily_spoken"

    example = str(raw.get("example") or raw.get("example_sentence") or "").strip()
    notes = str(raw.get("notes") or "").strip()
    default_source = "phrasal_verbs_supplement" if group == "phrasal_verbs" else "oxford_5000"
    source_list = str(raw.get("source_list") or raw.get("source") or default_source).strip() or default_source
    tags = parse_tags(raw.get("tags"))

    explicit_id = str(raw.get("id") or "").strip()
    card_id = explicit_id if explicit_id else make_vocab_id(language, term, pos)

    entry = {
        "id": card_id,
        "term": term,
        "language": language,
        "level": level,
        "group": group,
        "pos": pos,
        "meaning": meaning,
        "meaning_tr": meaning_tr,
        "explanation_tr": explanation_tr,
        "example": example,
        "notes": notes,
        "source_list": source_list,
        "tags": tags,
    }
    return entry, None


def normalize_course_card(raw: dict[str, Any], course_slug: str) -> tuple[dict[str, Any] | None, str | None]:
    """Validate and normalize a course flashcard into the isolated course schema."""
    if not isinstance(raw, dict):
        return None, "Course card must be a JSON object."

    prompt = str(raw.get("prompt") or raw.get("question") or raw.get("term") or "").strip()
    answer = str(raw.get("answer") or raw.get("definition") or raw.get("meaning") or "").strip()
    if not prompt:
        return None, "Missing required field: 'prompt'."
    if not answer:
        return None, f"Missing required field 'answer' for prompt '{prompt[:40]}'."

    explicit_id = str(raw.get("id") or "").strip()
    card_id = explicit_id if explicit_id else make_course_card_id(course_slug, prompt)

    card = {
        "id": card_id,
        "topic": str(raw.get("topic") or "General").strip() or "General",
        "prompt": prompt,
        "answer": answer,
        "explanation": str(raw.get("explanation") or raw.get("notes") or "").strip(),
        "tags": parse_tags(raw.get("tags")),
        "difficulty": str(raw.get("difficulty") or "core").strip().lower() or "core",
    }
    return card, None


def default_namespace_bucket() -> dict[str, Any]:
    """Return an empty namespace progress/deck/review_queue container."""
    return {
        "progress": {},
        "decks": {},
        "review_queue": [],
    }


def default_state(default_language: str = "en") -> dict[str, Any]:
    """Return a clean schema-versioned state object."""
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "updated_at": utc_now_iso(),
        "preferences": {
            "theme": "dark",
            "ui_language": "tr",
            "active_language": default_language,
            "speech_rate": 1.0,
            "study_direction": "en_to_tr",
            "autoplay_audio": False,
            "daily_new_limit": 20,
            "daily_review_limit": 100,
            "enforce_daily_limits": True,
            "ai": dict(DEFAULT_AI_PREFERENCES),
        },
        "study_stats": {
            "daily_goal": 30,
            "daily_log": {},
            "daily_breakdown": {},
        },
        "active_session": {},
        "namespaces": {
            "vocab": {
                default_language: default_namespace_bucket(),
            },
            "courses": {},
        },
    }
