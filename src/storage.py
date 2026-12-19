"""External data loading, schema-versioned state migration, and atomic persistence."""

from __future__ import annotations

import copy
import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from src.schemas import (
    CEFR_LEVELS,
    COURSE_SCHEMA_VERSION,
    DEFAULT_AI_PREFERENCES,
    STATE_SCHEMA_VERSION,
    VALID_NAMESPACE_KINDS,
    VALID_RATINGS,
    VOCAB_GROUPS,
    VOCAB_SCHEMA_VERSION,
    default_namespace_bucket,
    default_state,
    normalize_course_card,
    normalize_vocab_entry,
    slugify,
    utc_now_iso,
)
from src.srs import compute_sm2, is_card_due, normalize_card_progress

GOOD_INTERVAL_SCHEDULE_DAYS: tuple[int, ...] = (1, 3, 7, 14, 30, 60)


@dataclass(frozen=True)
class MergeReport:
    """Summary returned after merging imported or AI-staged cards safely."""

    added: int
    skipped_duplicates: int
    invalid: int
    total_after: int
    added_ids: list[str]
    matched_ids: list[str]
    errors: list[str]


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON atomically using a temporary sibling file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp_path.write_text(serialized, encoding="utf-8")
    os.replace(tmp_path, path)


def _atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    """Safely read a JSON file, returning None if missing or malformed."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


class StudyHubStorage:
    """File-backed storage manager with strict vocab/course namespace separation."""

    def __init__(
        self,
        base_dir: Path | str,
        save_hook: Callable[[dict[str, Any]], None] | None = None,
        persist_local: bool = True,
    ) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.data_dir = self.base_dir / "data"
        self.vocab_dir = self.data_dir / "vocab"
        self.progress_dir = self.data_dir / "progress"
        self.courses_dir = self.data_dir / "courses"
        self.languages_file = self.data_dir / "languages.json"
        self.state_file = self.progress_dir / "state.json"
        self.save_hook = save_hook
        self.persist_local = persist_local

    # ------------------------------------------------------------------
    # Languages Registry & Discovery
    # ------------------------------------------------------------------

    def load_languages(self) -> dict[str, dict[str, Any]]:
        """Load configured languages and auto-discover any vocab packs on disk."""
        registry = _read_json(self.languages_file) or {}
        raw_langs = registry.get("languages", {}) if isinstance(registry.get("languages"), dict) else {}
        languages: dict[str, dict[str, Any]] = {}

        for code, meta in raw_langs.items():
            if not isinstance(meta, dict):
                continue
            lang_code = slugify(code)
            seed_files = list(meta.get("seed_files") or [f"{lang_code}_seed.json"])
            has_data = self._language_has_files(lang_code, seed_files)
            languages[lang_code] = {
                "code": lang_code,
                "name": str(meta.get("name") or lang_code.upper()),
                "native_name": str(meta.get("native_name") or meta.get("name") or lang_code.upper()),
                "speech_locale": str(meta.get("speech_locale") or f"{lang_code}-{lang_code.upper()}"),
                "seed_files": seed_files,
                "levels": list(meta.get("levels") or CEFR_LEVELS),
                "groups": list(meta.get("groups") or VOCAB_GROUPS),
                "status": "active" if has_data else str(meta.get("status") or "reserved"),
                "notes": str(meta.get("notes") or ""),
            }

        # Auto-discover any `<lang>_*.json` files placed directly in data/vocab/
        if self.vocab_dir.exists():
            for file_path in sorted(self.vocab_dir.glob("*.json")):
                stem = file_path.stem
                if "_" not in stem:
                    continue
                lang_code = slugify(stem.split("_", 1)[0])
                if not lang_code:
                    continue
                if lang_code not in languages:
                    languages[lang_code] = {
                        "code": lang_code,
                        "name": lang_code.upper(),
                        "native_name": lang_code.upper(),
                        "speech_locale": f"{lang_code}-{lang_code.upper()}",
                        "seed_files": [file_path.name],
                        "levels": list(CEFR_LEVELS),
                        "groups": list(VOCAB_GROUPS),
                        "status": "active",
                        "notes": "Auto-discovered from data/vocab/.",
                    }
                else:
                    languages[lang_code]["status"] = "active"
                    if file_path.name not in languages[lang_code]["seed_files"] and not file_path.name.endswith("_custom.json"):
                        languages[lang_code]["seed_files"].append(file_path.name)

        if not languages:
            languages["en"] = {
                "code": "en",
                "name": "English",
                "native_name": "English",
                "speech_locale": "en-US",
                "seed_files": ["en_oxford_seed.json"],
                "levels": list(CEFR_LEVELS),
                "groups": list(VOCAB_GROUPS),
                "status": "active",
                "notes": "Default English namespace.",
            }

        return languages

    def _language_has_files(self, lang_code: str, seed_files: list[str]) -> bool:
        if not self.vocab_dir.exists():
            return False
        for fname in seed_files:
            if (self.vocab_dir / fname).exists():
                return True
        return any(self.vocab_dir.glob(f"{lang_code}_*.json"))

    # ------------------------------------------------------------------
    # Vocabulary Loading & Non-Destructive Merge
    # ------------------------------------------------------------------

    def _vocab_files_for_language(self, language: str) -> tuple[list[Path], Path]:
        lang_code = slugify(language)
        custom_path = self.vocab_dir / f"{lang_code}_custom.json"
        seed_paths: list[Path] = []
        if self.vocab_dir.exists():
            for path in sorted(self.vocab_dir.glob(f"{lang_code}_*.json")):
                if path.name == custom_path.name:
                    continue
                seed_paths.append(path)
        return seed_paths, custom_path

    def load_vocab_entries(self, language: str) -> list[dict[str, Any]]:
        """Load all external seed and custom entries for a language without mutating progress."""
        lang_code = slugify(language)
        seed_paths, custom_path = self._vocab_files_for_language(lang_code)
        entries_by_id: dict[str, dict[str, Any]] = {}

        def ingest_file(file_path: Path, origin: str) -> None:
            payload = _read_json(file_path)
            if not payload:
                return
            raw_entries = payload.get("entries", [])
            if not isinstance(raw_entries, list):
                return
            for raw in raw_entries:
                normalized, err = normalize_vocab_entry(raw, default_language=lang_code)
                if err or not normalized:
                    continue
                normalized["_origin"] = origin
                normalized["_source_file"] = file_path.name
                entries_by_id[normalized["id"]] = normalized

        for seed_path in seed_paths:
            ingest_file(seed_path, "seed")
        if custom_path.exists():
            ingest_file(custom_path, "custom")

        return list(entries_by_id.values())

    def merge_vocab_entries(
        self,
        language: str,
        raw_entries: list[dict[str, Any]],
        state: dict[str, Any] | None = None,
        target_deck_id: str | None = None,
    ) -> MergeReport:
        """Merge candidate vocabulary entries into `<lang>_custom.json` without wiping progress.

        - Preserves all existing seed entries and all ratings/decks/review_queue in `state.json`.
        - Skips duplicates (by ID or normalized `(term, pos)`).
        - Optionally appends added/matched card IDs to `target_deck_id` inside `vocab.<language>`.
        """
        lang_code = slugify(language)
        existing = self.load_vocab_entries(lang_code)
        existing_ids: set[str] = {entry["id"] for entry in existing}
        existing_keys: dict[tuple[str, str], str] = {
            (entry["term"].strip().lower(), entry["pos"].strip().lower()): entry["id"]
            for entry in existing
        }

        _, custom_path = self._vocab_files_for_language(lang_code)
        custom_payload = _read_json(custom_path) or {
            "schema_version": VOCAB_SCHEMA_VERSION,
            "language": lang_code,
            "source": "User Imports & Confirmed AI Drafts",
            "description": "Custom vocabulary additions stored separately from seed files.",
            "updated_at": utc_now_iso(),
            "entries": [],
        }
        custom_entries = list(custom_payload.get("entries") or [])

        added_ids: list[str] = []
        matched_ids: list[str] = []
        errors: list[str] = []
        skipped_duplicates = 0
        invalid = 0

        for idx, raw in enumerate(raw_entries, start=1):
            normalized, err = normalize_vocab_entry(raw, default_language=lang_code)
            if err or not normalized:
                invalid += 1
                errors.append(f"Row {idx}: {err}")
                continue

            dedup_key = (normalized["term"].strip().lower(), normalized["pos"].strip().lower())
            if normalized["id"] in existing_ids:
                skipped_duplicates += 1
                matched_ids.append(normalized["id"])
                continue
            if dedup_key in existing_keys:
                skipped_duplicates += 1
                matched_ids.append(existing_keys[dedup_key])
                continue

            custom_entries.append(normalized)
            existing_ids.add(normalized["id"])
            existing_keys[dedup_key] = normalized["id"]
            added_ids.append(normalized["id"])
            matched_ids.append(normalized["id"])

        if added_ids:
            custom_payload["schema_version"] = VOCAB_SCHEMA_VERSION
            custom_payload["language"] = lang_code
            custom_payload["updated_at"] = utc_now_iso()
            custom_payload["entries"] = custom_entries
            _atomic_write_json(custom_path, custom_payload)

        if state is not None and target_deck_id and matched_ids:
            bucket = self.ensure_namespace(state, "vocab", lang_code)
            deck = bucket["decks"].get(target_deck_id)
            if deck is not None:
                existing_deck_ids = list(deck.get("card_ids") or [])
                existing_set = set(existing_deck_ids)
                for cid in matched_ids:
                    if cid not in existing_set:
                        existing_deck_ids.append(cid)
                        existing_set.add(cid)
                deck["card_ids"] = existing_deck_ids
                deck["updated_at"] = utc_now_iso()
                self.save_state(state)

        return MergeReport(
            added=len(added_ids),
            skipped_duplicates=skipped_duplicates,
            invalid=invalid,
            total_after=len(existing_ids),
            added_ids=added_ids,
            matched_ids=matched_ids,
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Versioned Progress State & Safe Migration
    # ------------------------------------------------------------------

    def load_state(self, default_language: str = "en") -> dict[str, Any]:
        """Load, migrate if needed, and validate `data/progress/state.json`."""
        raw = _read_json(self.state_file)
        if raw is None:
            fresh = default_state(default_language=default_language)
            self.save_state(fresh)
            return fresh

        migrated, changed, bumped_version = self.migrate_state(raw, default_language=default_language)
        if bumped_version and self.state_file.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup_path = self.progress_dir / f"state.backup.{stamp}.json"
            shutil.copy2(self.state_file, backup_path)
        if changed or bumped_version:
            self.save_state(migrated)
        return migrated

    def migrate_state(
        self, raw: dict[str, Any], default_language: str = "en"
    ) -> tuple[dict[str, Any], bool, bool]:
        """Non-destructively migrate older or partial state dicts to the current schema."""
        state = copy.deepcopy(raw) if isinstance(raw, dict) else {}
        changed = False
        old_version = int(state.get("schema_version") or 0)
        bumped_version = old_version < STATE_SCHEMA_VERSION

        if old_version != STATE_SCHEMA_VERSION:
            state["schema_version"] = STATE_SCHEMA_VERSION
            changed = True

        # Preferences migration (never store external API keys on disk)
        prefs = state.get("preferences")
        if not isinstance(prefs, dict):
            prefs = {}
            state["preferences"] = prefs
            changed = True

        if prefs.get("theme") not in ("dark", "light"):
            prefs["theme"] = "dark"
            changed = True
        if prefs.get("ui_language") not in ("tr", "en"):
            prefs["ui_language"] = "tr"
            changed = True
        if not isinstance(prefs.get("active_language"), str) or not prefs["active_language"].strip():
            prefs["active_language"] = default_language
            changed = True
        if not isinstance(prefs.get("speech_rate"), (int, float)):
            prefs["speech_rate"] = 1.0
            changed = True
        if prefs.get("study_direction") not in ("en_to_tr", "tr_to_en"):
            prefs["study_direction"] = "en_to_tr"
            changed = True
        if not isinstance(prefs.get("autoplay_audio"), bool):
            prefs["autoplay_audio"] = False
            changed = True
        if not isinstance(prefs.get("daily_new_limit"), (int, float)):
            prefs["daily_new_limit"] = 20
            changed = True
        if not isinstance(prefs.get("daily_review_limit"), (int, float)):
            prefs["daily_review_limit"] = 100
            changed = True
        if not isinstance(prefs.get("enforce_daily_limits"), bool):
            prefs["enforce_daily_limits"] = True
            changed = True

        ai_prefs = prefs.get("ai")
        if not isinstance(ai_prefs, dict):
            ai_prefs = dict(DEFAULT_AI_PREFERENCES)
            prefs["ai"] = ai_prefs
            changed = True
        else:
            if ai_prefs.get("provider") == "external":
                ai_prefs["provider"] = "chatgpt"
                changed = True
            if "external_base_url" in ai_prefs and "openai_base_url" not in ai_prefs:
                ai_prefs["openai_base_url"] = ai_prefs.pop("external_base_url")
                changed = True
            if "external_model" in ai_prefs and "openai_model" not in ai_prefs:
                ai_prefs["openai_model"] = ai_prefs.pop("external_model")
                changed = True
            for key, value in DEFAULT_AI_PREFERENCES.items():
                if key not in ai_prefs:
                    ai_prefs[key] = value
                    changed = True
            # Strip any accidentally saved secret key fields
            for secret_key in ("external_api_key", "gemini_api_key", "openai_api_key"):
                if secret_key in ai_prefs:
                    ai_prefs.pop(secret_key, None)
                    changed = True

        # Namespaces migration (handles legacy flat progress/decks/review_queue without data loss)
        namespaces = state.get("namespaces")
        if not isinstance(namespaces, dict):
            namespaces = {}
            state["namespaces"] = namespaces
            changed = True

        for kind in VALID_NAMESPACE_KINDS:
            if not isinstance(namespaces.get(kind), dict):
                namespaces[kind] = {}
                changed = True

        # Legacy v0 flat structure support -> migrate into vocab.<default_language>
        if any(legacy_key in state for legacy_key in ("progress", "decks", "review_queue")):
            target = namespaces["vocab"].setdefault(default_language, default_namespace_bucket())
            legacy_progress = state.pop("progress", None)
            if isinstance(legacy_progress, dict):
                target.setdefault("progress", {}).update(legacy_progress)
            legacy_decks = state.pop("decks", None)
            if isinstance(legacy_decks, dict):
                target.setdefault("decks", {}).update(legacy_decks)
            legacy_queue = state.pop("review_queue", None)
            if isinstance(legacy_queue, list):
                existing_q = list(target.get("review_queue") or [])
                for cid in legacy_queue:
                    if cid not in existing_q:
                        existing_q.append(cid)
                target["review_queue"] = existing_q
            changed = True

        # Ensure every bucket inside vocab and courses has complete keys
        for kind in VALID_NAMESPACE_KINDS:
            for ns_key, bucket in list(namespaces[kind].items()):
                if not isinstance(bucket, dict):
                    namespaces[kind][ns_key] = default_namespace_bucket()
                    changed = True
                    continue
                if not isinstance(bucket.get("progress"), dict):
                    bucket["progress"] = {}
                    changed = True
                if not isinstance(bucket.get("decks"), dict):
                    bucket["decks"] = {}
                    changed = True
                if not isinstance(bucket.get("review_queue"), list):
                    bucket["review_queue"] = []
                    changed = True

        if default_language not in namespaces["vocab"]:
            namespaces["vocab"][default_language] = default_namespace_bucket()
            changed = True

        if "updated_at" not in state:
            state["updated_at"] = utc_now_iso()
            changed = True

        study_stats = state.get("study_stats")
        if not isinstance(study_stats, dict):
            state["study_stats"] = {"daily_goal": 30, "daily_log": {}, "daily_breakdown": {}}
            changed = True
        else:
            if not isinstance(study_stats.get("daily_goal"), (int, float)):
                study_stats["daily_goal"] = 30
                changed = True
            if not isinstance(study_stats.get("daily_log"), dict):
                study_stats["daily_log"] = {}
                changed = True
            if not isinstance(study_stats.get("daily_breakdown"), dict):
                study_stats["daily_breakdown"] = {}
                changed = True

        if not isinstance(state.get("active_session"), dict):
            state["active_session"] = {}
            changed = True

        return state, changed, bumped_version

    def save_state(self, state: dict[str, Any]) -> None:
        """Atomically persist `state.json` locally and/or sync via cloud hook (never writing secret API keys)."""
        clean = copy.deepcopy(state)
        clean["schema_version"] = STATE_SCHEMA_VERSION
        clean["updated_at"] = utc_now_iso()
        ai_prefs = clean.get("preferences", {}).get("ai")
        if isinstance(ai_prefs, dict):
            for secret_key in ("external_api_key", "gemini_api_key", "openai_api_key"):
                ai_prefs.pop(secret_key, None)
        if self.persist_local:
            _atomic_write_json(self.state_file, clean)
        if callable(self.save_hook):
            self.save_hook(clean)

    def ensure_namespace(self, state: dict[str, Any], namespace_kind: str, namespace_key: str) -> dict[str, Any]:
        """Return (and initialize if missing) a strictly isolated namespace bucket."""
        if namespace_kind not in VALID_NAMESPACE_KINDS:
            raise ValueError(f"Unsupported namespace kind: {namespace_kind}")
        key = slugify(namespace_key)
        namespaces = state.setdefault("namespaces", {"vocab": {}, "courses": {}})
        kind_map = namespaces.setdefault(namespace_kind, {})
        bucket = kind_map.get(key)
        if not isinstance(bucket, dict):
            bucket = default_namespace_bucket()
            kind_map[key] = bucket
        bucket.setdefault("progress", {})
        bucket.setdefault("decks", {})
        bucket.setdefault("review_queue", [])
        return bucket

    # ------------------------------------------------------------------
    # Spaced Review Ratings & Review Queue
    # ------------------------------------------------------------------

    def record_rating(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        card_id: str,
        rating: str,
        increment_daily: bool = True,
    ) -> dict[str, Any]:
        """Record an SM-2 rating ('again' | 'hard' | 'good' | 'easy') and update review queue & daily log."""
        rating_norm = rating.strip().lower()
        if rating_norm not in VALID_RATINGS:
            raise ValueError(f"Invalid rating '{rating}'. Expected one of {VALID_RATINGS}.")

        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        progress_map: dict[str, dict[str, Any]] = bucket["progress"]
        review_queue: list[str] = bucket["review_queue"]

        prev = progress_map.get(card_id)
        was_new = normalize_card_progress(prev)["status"] == "new"
        record = compute_sm2(prev, rating_norm)

        if rating_norm in ("again", "hard"):
            if card_id not in review_queue:
                review_queue.append(card_id)
        else:  # good | easy
            if card_id in review_queue:
                review_queue[:] = [cid for cid in review_queue if cid != card_id]

        progress_map[card_id] = record
        if increment_daily:
            self._bump_daily_log(state, delta=1, kind="new" if was_new else "review")
        self.save_state(state)
        return record

    def _bump_daily_log(
        self,
        state: dict[str, Any],
        delta: int = 1,
        day_iso: str | None = None,
        kind: str = "",
    ) -> int:
        stats = state.setdefault("study_stats", {"daily_goal": 30, "daily_log": {}, "daily_breakdown": {}})
        daily_log = stats.setdefault("daily_log", {})
        key = day_iso or datetime.now(timezone.utc).date().isoformat()
        new_val = max(0, int(daily_log.get(key) or 0) + int(delta))
        daily_log[key] = new_val
        if kind in ("new", "review"):
            breakdown = stats.setdefault("daily_breakdown", {})
            entry = breakdown.setdefault(key, {"new": 0, "review": 0})
            if not isinstance(entry, dict):
                entry = {"new": 0, "review": 0}
                breakdown[key] = entry
            entry[kind] = max(0, int(entry.get(kind) or 0) + int(delta))
        return new_val

    def save_card_mnemonic(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        card_id: str,
        mnemonic: str,
    ) -> dict[str, Any]:
        """Save a user-private personal note/mnemonic without altering SM-2 schedule fields."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        progress_map: dict[str, dict[str, Any]] = bucket["progress"]
        norm = normalize_card_progress(progress_map.get(card_id))
        norm["mnemonic"] = str(mnemonic or "").strip()
        progress_map[card_id] = norm
        self.save_state(state)
        return norm

    def save_active_session(self, state: dict[str, Any], session_payload: dict[str, Any]) -> None:
        """Persist today's active study checkpoint so refreshes/disconnects resume seamlessly."""
        clean = dict(session_payload)
        clean["date"] = str(clean.get("date") or datetime.now(timezone.utc).date().isoformat())
        clean["updated_at"] = utc_now_iso()
        state["active_session"] = clean
        self.save_state(state)

    def increment_daily_study(self, state: dict[str, Any], delta: int = 1) -> int:
        """Increment today's completed study counter and persist state."""
        val = self._bump_daily_log(state, delta=delta)
        self.save_state(state)
        return val

    def restore_card_snapshot(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        snapshot: dict[str, Any],
    ) -> None:
        """Restore a card's prior progress, review queue position, and daily count (Undo)."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        progress_map: dict[str, dict[str, Any]] = bucket["progress"]
        card_id = str(snapshot.get("card_id") or "")
        if not card_id:
            return

        prev_record = snapshot.get("prev_record")
        if prev_record is None:
            progress_map.pop(card_id, None)
        else:
            progress_map[card_id] = copy.deepcopy(prev_record)

        prev_queue = snapshot.get("prev_queue")
        if isinstance(prev_queue, list):
            bucket["review_queue"] = list(prev_queue)

        day_iso = snapshot.get("day_iso")
        if day_iso and "prev_daily_count" in snapshot:
            stats = state.setdefault("study_stats", {"daily_goal": 30, "daily_log": {}, "daily_breakdown": {}})
            daily_log = stats.setdefault("daily_log", {})
            daily_log[str(day_iso)] = max(0, int(snapshot["prev_daily_count"] or 0))
            if "prev_daily_breakdown" in snapshot and isinstance(snapshot["prev_daily_breakdown"], dict):
                breakdown = stats.setdefault("daily_breakdown", {})
                breakdown[str(day_iso)] = copy.deepcopy(snapshot["prev_daily_breakdown"])

        self.save_state(state)

    def get_leech_ids(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        valid_card_ids: set[str] | None = None,
    ) -> list[str]:
        """Return card IDs tagged as Leech (4+ consecutive 'Again' ratings) within the namespace."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        leeches: list[str] = []
        for cid, rec in (bucket.get("progress") or {}).items():
            if valid_card_ids is not None and cid not in valid_card_ids:
                continue
            if not isinstance(rec, dict):
                continue
            if normalize_card_progress(rec)["is_leech"]:
                leeches.append(cid)
        return leeches

    def get_due_card_ids(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        valid_card_ids: set[str] | None = None,
    ) -> list[str]:
        """Return card IDs currently due for SM-2 review within the namespace."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        due_ids: list[str] = []
        for cid, rec in (bucket.get("progress") or {}).items():
            if valid_card_ids is not None and cid not in valid_card_ids:
                continue
            if isinstance(rec, dict) and is_card_due(rec):
                due_ids.append(cid)
        return due_ids

    def get_review_queue_ids(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        valid_card_ids: set[str] | None = None,
    ) -> list[str]:
        """Collect all Again and Hard cards strictly within the given namespace."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        ordered: list[str] = []
        seen: set[str] = set()

        for cid in bucket.get("review_queue") or []:
            if cid not in seen and (valid_card_ids is None or cid in valid_card_ids):
                ordered.append(cid)
                seen.add(cid)

        for cid, rec in (bucket.get("progress") or {}).items():
            if not isinstance(rec, dict):
                continue
            if rec.get("rating") in ("again", "hard") and cid not in seen:
                if valid_card_ids is None or cid in valid_card_ids:
                    ordered.append(cid)
                    seen.add(cid)
        return ordered

    # ------------------------------------------------------------------
    # POS-Independent, Many-to-Many Custom Decks
    # ------------------------------------------------------------------

    def create_deck(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        name: str,
        description: str = "",
        card_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a custom deck inside the specified namespace."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Deck name cannot be empty.")

        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        decks: dict[str, dict[str, Any]] = bucket["decks"]
        base_id = slugify(clean_name)
        deck_id = base_id
        counter = 2
        while deck_id in decks:
            deck_id = f"{base_id}-{counter}"
            counter += 1

        now_iso = utc_now_iso()
        unique_ids = list(dict.fromkeys(card_ids or []))
        deck = {
            "id": deck_id,
            "name": clean_name,
            "description": description.strip(),
            "card_ids": unique_ids,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        decks[deck_id] = deck
        self.save_state(state)
        return deck

    def delete_deck(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        deck_id: str,
    ) -> bool:
        """Delete a custom deck without deleting the underlying cards or progress."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        removed = bucket["decks"].pop(deck_id, None) is not None
        if removed:
            self.save_state(state)
        return removed

    def set_card_decks(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        card_id: str,
        deck_ids: list[str],
    ) -> None:
        """Assign a card to zero, one, or multiple decks simultaneously."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        target_set = set(deck_ids)
        now_iso = utc_now_iso()
        for did, deck in bucket["decks"].items():
            members = list(deck.get("card_ids") or [])
            if did in target_set:
                if card_id not in members:
                    members.append(card_id)
                    deck["card_ids"] = members
                    deck["updated_at"] = now_iso
            else:
                if card_id in members:
                    deck["card_ids"] = [cid for cid in members if cid != card_id]
                    deck["updated_at"] = now_iso
        self.save_state(state)

    def add_cards_to_deck(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        deck_id: str,
        card_ids: list[str],
    ) -> int:
        """Add multiple cards to an existing deck, preserving existing membership."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        deck = bucket["decks"].get(deck_id)
        if not deck:
            return 0
        members = list(deck.get("card_ids") or [])
        member_set = set(members)
        added = 0
        for cid in card_ids:
            if cid not in member_set:
                members.append(cid)
                member_set.add(cid)
                added += 1
        if added:
            deck["card_ids"] = members
            deck["updated_at"] = utc_now_iso()
            self.save_state(state)
        return added

    def get_card_decks(
        self,
        state: dict[str, Any],
        namespace_kind: str,
        namespace_key: str,
        card_id: str,
    ) -> list[dict[str, Any]]:
        """List all decks in the namespace that contain `card_id`."""
        bucket = self.ensure_namespace(state, namespace_kind, namespace_key)
        return [
            deck
            for deck in bucket["decks"].values()
            if card_id in (deck.get("card_ids") or [])
        ]

    # ------------------------------------------------------------------
    # Isolated Course Modules (`data/courses/<slug>/cards.json` & `notes.md`)
    # ------------------------------------------------------------------

    def list_courses(self) -> list[dict[str, Any]]:
        """Discover all isolated course modules under `data/courses/<slug>/`."""
        if not self.courses_dir.exists():
            return []
        courses: list[dict[str, Any]] = []
        for entry in sorted(self.courses_dir.iterdir()):
            if not entry.is_dir():
                continue
            cards_file = entry / "cards.json"
            if not cards_file.exists():
                continue
            payload = _read_json(cards_file) or {}
            cards = payload.get("cards") if isinstance(payload.get("cards"), list) else []
            courses.append(
                {
                    "slug": str(payload.get("course_slug") or entry.name),
                    "title": str(payload.get("title") or entry.name.replace("_", " ").title()),
                    "language": str(payload.get("language") or "tr"),
                    "term": str(payload.get("term") or ""),
                    "description": str(payload.get("description") or ""),
                    "card_count": len(cards),
                    "has_notes": (entry / "notes.md").exists(),
                    "dir": entry,
                }
            )
        return courses

    def load_course(self, course_slug: str) -> dict[str, Any] | None:
        """Load an isolated course module's metadata, cards, and markdown notes."""
        slug = slugify(course_slug).replace("-", "_")
        # Support either exact folder name or normalized slug
        course_dir = self.courses_dir / course_slug
        if not course_dir.exists():
            course_dir = self.courses_dir / slug
        cards_file = course_dir / "cards.json"
        payload = _read_json(cards_file)
        if not payload:
            return None

        normalized_cards: list[dict[str, Any]] = []
        for raw in payload.get("cards") or []:
            card, err = normalize_course_card(raw, course_slug=course_dir.name)
            if not err and card:
                normalized_cards.append(card)

        notes_file = course_dir / "notes.md"
        notes_text = notes_file.read_text(encoding="utf-8") if notes_file.exists() else ""

        return {
            "schema_version": int(payload.get("schema_version") or COURSE_SCHEMA_VERSION),
            "course_slug": str(payload.get("course_slug") or course_dir.name),
            "title": str(payload.get("title") or course_dir.name),
            "language": str(payload.get("language") or "tr"),
            "term": str(payload.get("term") or ""),
            "description": str(payload.get("description") or ""),
            "cards": normalized_cards,
            "notes": notes_text,
            "cards_file": cards_file,
            "notes_file": notes_file,
        }

    def merge_course_cards(self, course_slug: str, raw_cards: list[dict[str, Any]]) -> MergeReport:
        """Safely append new course cards into `data/courses/<slug>/cards.json`."""
        course = self.load_course(course_slug)
        if not course:
            return MergeReport(
                added=0,
                skipped_duplicates=0,
                invalid=len(raw_cards),
                total_after=0,
                added_ids=[],
                matched_ids=[],
                errors=[f"Course module '{course_slug}' does not exist."],
            )

        existing_cards = list(course["cards"])
        existing_ids = {c["id"] for c in existing_cards}
        existing_prompts = {c["prompt"].strip().lower(): c["id"] for c in existing_cards}

        added_ids: list[str] = []
        matched_ids: list[str] = []
        errors: list[str] = []
        skipped_duplicates = 0
        invalid = 0

        for idx, raw in enumerate(raw_cards, start=1):
            card, err = normalize_course_card(raw, course_slug=course["course_slug"])
            if err or not card:
                invalid += 1
                errors.append(f"Row {idx}: {err}")
                continue

            prompt_key = card["prompt"].strip().lower()
            if card["id"] in existing_ids:
                skipped_duplicates += 1
                matched_ids.append(card["id"])
                continue
            if prompt_key in existing_prompts:
                skipped_duplicates += 1
                matched_ids.append(existing_prompts[prompt_key])
                continue

            existing_cards.append(card)
            existing_ids.add(card["id"])
            existing_prompts[prompt_key] = card["id"]
            added_ids.append(card["id"])
            matched_ids.append(card["id"])

        if added_ids:
            payload = {
                "schema_version": COURSE_SCHEMA_VERSION,
                "course_slug": course["course_slug"],
                "title": course["title"],
                "language": course["language"],
                "term": course["term"],
                "description": course["description"],
                "updated_at": utc_now_iso(),
                "cards": existing_cards,
            }
            _atomic_write_json(course["cards_file"], payload)

        return MergeReport(
            added=len(added_ids),
            skipped_duplicates=skipped_duplicates,
            invalid=invalid,
            total_after=len(existing_cards),
            added_ids=added_ids,
            matched_ids=matched_ids,
            errors=errors,
        )

    def save_course_notes(self, course_slug: str, markdown_text: str) -> bool:
        """Atomically save a course module's `notes.md`."""
        course = self.load_course(course_slug)
        if not course:
            return False
        _atomic_write_text(course["notes_file"], markdown_text)
        return True
