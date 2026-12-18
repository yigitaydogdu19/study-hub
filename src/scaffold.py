"""CLI & programmatic scaffolder for adding language packs and isolated course modules."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.schemas import (
    CEFR_LEVELS,
    COURSE_SCHEMA_VERSION,
    LANGUAGES_SCHEMA_VERSION,
    VOCAB_GROUPS,
    VOCAB_SCHEMA_VERSION,
    slugify,
    utc_now_iso,
)
from src.storage import _atomic_write_json, _atomic_write_text, _read_json


def scaffold_language(
    base_dir: Path | str,
    code: str,
    name: str,
    native_name: str = "",
    speech_locale: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """Create `data/vocab/<lang>_seed.json` and register it in `data/languages.json` safely."""
    root = Path(base_dir).resolve()
    lang_code = slugify(code)
    seed_filename = f"{lang_code}_seed.json"
    seed_path = root / "data" / "vocab" / seed_filename
    languages_path = root / "data" / "languages.json"

    created_seed = False
    if force or not seed_path.exists():
        seed_payload = {
            "schema_version": VOCAB_SCHEMA_VERSION,
            "language": lang_code,
            "source": f"{name} Seed Pack",
            "description": f"Starter vocabulary bank for {name} ({lang_code}). Populate entries via CSV/JSON import or direct edit.",
            "updated_at": utc_now_iso(),
            "entries": [],
        }
        _atomic_write_json(seed_path, seed_payload)
        created_seed = True

    registry = _read_json(languages_path) or {
        "schema_version": LANGUAGES_SCHEMA_VERSION,
        "default_language": "en",
        "languages": {},
    }
    languages = registry.setdefault("languages", {})
    existing_meta = languages.get(lang_code, {})
    seed_files = list(existing_meta.get("seed_files") or [])
    if seed_filename not in seed_files:
        seed_files.append(seed_filename)

    languages[lang_code] = {
        "code": lang_code,
        "name": name.strip() or lang_code.upper(),
        "native_name": (native_name or name).strip() or lang_code.upper(),
        "speech_locale": speech_locale.strip() or existing_meta.get("speech_locale") or f"{lang_code}-{lang_code.upper()}",
        "seed_files": seed_files,
        "levels": list(existing_meta.get("levels") or CEFR_LEVELS),
        "groups": list(existing_meta.get("groups") or VOCAB_GROUPS),
        "status": "active",
        "notes": existing_meta.get("notes") or f"{name} vocabulary namespace.",
    }
    _atomic_write_json(languages_path, registry)
    return {"language": lang_code, "seed_path": str(seed_path), "created_seed": created_seed}


def scaffold_course(
    base_dir: Path | str,
    slug: str,
    title: str,
    language: str = "tr",
    term: str = "",
    description: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """Create an isolated `data/courses/<slug>/cards.json` and `notes.md` module."""
    root = Path(base_dir).resolve()
    course_slug = slugify(slug).replace("-", "_")
    course_dir = root / "data" / "courses" / course_slug
    cards_path = course_dir / "cards.json"
    notes_path = course_dir / "notes.md"

    created_cards = False
    if force or not cards_path.exists():
        cards_payload = {
            "schema_version": COURSE_SCHEMA_VERSION,
            "course_slug": course_slug,
            "title": title.strip() or course_slug.replace("_", " ").title(),
            "language": slugify(language or "tr"),
            "term": term.strip(),
            "description": description.strip() or f"Isolated flashcard namespace for {title or course_slug}.",
            "updated_at": utc_now_iso(),
            "cards": [],
        }
        _atomic_write_json(cards_path, cards_payload)
        created_cards = True

    created_notes = False
    if force or not notes_path.exists():
        notes_content = (
            f"# {title.strip() or course_slug}\n\n"
            f"- **Namespace:** `courses.{course_slug}` (isolated from vocabulary pools)\n"
            f"- **Term:** {term.strip() or 'TBD'}\n\n"
            "## Key Notes & Summaries\n\n"
            "Add lecture summaries, definitions, and exam cues here.\n"
        )
        _atomic_write_text(notes_path, notes_content)
        created_notes = True

    return {
        "course_slug": course_slug,
        "cards_path": str(cards_path),
        "notes_path": str(notes_path),
        "created_cards": created_cards,
        "created_notes": created_notes,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.scaffold",
        description="Scaffold new language packs or isolated university course modules without touching progress state.",
    )
    parser.add_argument("--base-dir", default=".", help="Project root directory (defaults to current working directory).")
    sub = parser.add_subparsers(dest="command", required=True)

    lang_cmd = sub.add_parser("language", help="Create data/vocab/<lang>_seed.json and register language.")
    lang_cmd.add_argument("code", help="ISO language code, e.g. 'de', 'fr', 'es'.")
    lang_cmd.add_argument("--name", required=True, help="Display name, e.g. 'German'.")
    lang_cmd.add_argument("--native-name", default="", help="Native display name, e.g. 'Deutsch'.")
    lang_cmd.add_argument("--locale", default="", help="Browser speech locale, e.g. 'de-DE'.")
    lang_cmd.add_argument("--force", action="store_true", help="Overwrite existing seed file if present.")

    course_cmd = sub.add_parser("course", help="Create isolated data/courses/<slug>/cards.json and notes.md.")
    course_cmd.add_argument("slug", help="Course slug, e.g. 'genel_isletme', 'hukuka_giris', 'iktisada_giris'.")
    course_cmd.add_argument("--title", required=True, help="Human-readable course title.")
    course_cmd.add_argument("--language", default="tr", help="Course language code (default: tr).")
    course_cmd.add_argument("--term", default="", help="Academic term label, e.g. '2026-Fall'.")
    course_cmd.add_argument("--description", default="", help="Optional module description.")
    course_cmd.add_argument("--force", action="store_true", help="Overwrite existing files if present.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "language":
        result = scaffold_language(
            base_dir=args.base_dir,
            code=args.code,
            name=args.name,
            native_name=args.native_name,
            speech_locale=args.locale,
            force=args.force,
        )
    else:
        result = scaffold_course(
            base_dir=args.base_dir,
            slug=args.slug,
            title=args.title,
            language=args.language,
            term=args.term,
            description=args.description,
            force=args.force,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
