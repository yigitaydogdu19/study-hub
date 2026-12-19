"""Bulk CSV / JSON / line importers and one-click Quizlet TSV exporters."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from typing import Any

from src.schemas import (
    VOCAB_SCHEMA_VERSION,
    normalize_course_card,
    normalize_vocab_entry,
    utc_now_iso,
)

VOCAB_CSV_COLUMNS: tuple[str, ...] = (
    "term",
    "level",
    "group",
    "pos",
    "meaning",
    "meaning_tr",
    "explanation_tr",
    "example",
    "notes",
    "source_list",
    "tags",
)

COURSE_CSV_COLUMNS: tuple[str, ...] = (
    "topic",
    "prompt",
    "answer",
    "explanation",
    "difficulty",
    "tags",
)


@dataclass(frozen=True)
class ParseResult:
    """Validated candidate entries plus non-fatal row parsing warnings."""

    rows: list[dict[str, Any]]
    errors: list[str]


def _clean_tsv_cell(text: str) -> str:
    """Replace tabs and line breaks so Quizlet `term\\tdefinition` stays single-line."""
    return " ".join(str(text or "").replace("\t", " ").splitlines()).strip()


# ------------------------------------------------------------------
# Vocabulary Importers (CSV, JSON, Quick Line)
# ------------------------------------------------------------------


def parse_vocab_csv(
    csv_text: str,
    default_language: str = "en",
    default_level: str = "B1",
    default_group: str = "daily_spoken",
    default_pos: str = "unspecified",
) -> ParseResult:
    """Parse vocabulary entries from CSV text without touching persistent state."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        return ParseResult(rows=[], errors=["CSV input is empty."])

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        return ParseResult(rows=[], errors=["CSV header row is missing."])

    for line_num, raw_row in enumerate(reader, start=2):
        normalized_keys = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else v)
            for k, v in raw_row.items()
        }
        if not any(normalized_keys.values()):
            continue
        normalized_keys.setdefault("language", default_language)
        if not normalized_keys.get("level") and not normalized_keys.get("cefr"):
            normalized_keys["level"] = default_level
        if not normalized_keys.get("group") and not normalized_keys.get("category"):
            normalized_keys["group"] = default_group
        if not normalized_keys.get("pos") and not normalized_keys.get("part_of_speech"):
            normalized_keys["pos"] = default_pos

        entry, err = normalize_vocab_entry(normalized_keys, default_language=default_language)
        if err or not entry:
            errors.append(f"CSV line {line_num}: {err}")
            continue
        rows.append(entry)

    return ParseResult(rows=rows, errors=errors)


def parse_vocab_json(
    json_text: str,
    default_language: str = "en",
) -> ParseResult:
    """Parse vocabulary entries from a JSON array or versioned pack object."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    cleaned = json_text.lstrip("\ufeff").strip()
    if not cleaned:
        return ParseResult(rows=[], errors=["JSON input is empty."])

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        return ParseResult(rows=[], errors=[f"Invalid JSON: {exc.msg} (line {exc.lineno})."])

    if isinstance(payload, dict):
        lang_from_pack = str(payload.get("language") or default_language)
        raw_items = payload.get("entries")
        if not isinstance(raw_items, list):
            return ParseResult(
                rows=[],
                errors=["JSON object must contain an 'entries' array (or supply a top-level JSON array)."],
            )
    elif isinstance(payload, list):
        lang_from_pack = default_language
        raw_items = payload
    else:
        return ParseResult(rows=[], errors=["JSON root must be an array or an object with 'entries'."])

    for idx, item in enumerate(raw_items, start=1):
        entry, err = normalize_vocab_entry(item, default_language=lang_from_pack)
        if err or not entry:
            errors.append(f"JSON item {idx}: {err}")
            continue
        rows.append(entry)

    return ParseResult(rows=rows, errors=errors)


def parse_vocab_lines(
    line_text: str,
    default_language: str = "en",
    default_level: str = "B1",
    default_group: str = "daily_spoken",
    default_pos: str = "unspecified",
) -> ParseResult:
    """Parse quick line-based entries (`term | meaning | example | level | group | pos` or TSV or `term - meaning`)."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []

    for line_num, raw_line in enumerate(line_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "\t" in line:
            parts = [p.strip() for p in line.split("\t")]
        elif "|" in line:
            parts = [p.strip() for p in line.split("|")]
        elif " - " in line:
            parts = [p.strip() for p in line.split(" - ", 1)]
        elif ": " in line:
            parts = [p.strip() for p in line.split(": ", 1)]
        else:
            errors.append(
                f"Line {line_num}: Could not find separator ('|', Tab, ' - ', or ': ') in '{line[:40]}'."
            )
            continue

        if len(parts) < 2 or not parts[0] or not parts[1]:
            errors.append(f"Line {line_num}: Both term and meaning are required.")
            continue

        candidate: dict[str, Any] = {
            "term": parts[0],
            "meaning": parts[1],
            "example": parts[2] if len(parts) > 2 else "",
            "level": parts[3] if len(parts) > 3 and parts[3] else default_level,
            "group": parts[4] if len(parts) > 4 and parts[4] else default_group,
            "pos": parts[5] if len(parts) > 5 and parts[5] else default_pos,
            "notes": parts[6] if len(parts) > 6 else "",
            "language": default_language,
        }
        entry, err = normalize_vocab_entry(candidate, default_language=default_language)
        if err or not entry:
            errors.append(f"Line {line_num}: {err}")
            continue
        rows.append(entry)

    return ParseResult(rows=rows, errors=errors)


def parse_vocab_tsv(
    tsv_text: str,
    default_language: str = "en",
    default_level: str = "B1",
    default_group: str = "daily_spoken",
    default_pos: str = "unspecified",
) -> ParseResult:
    """Parse Quizlet/Anki compatible TSV (with or without header row)."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    cleaned = tsv_text.lstrip("\ufeff").strip()
    if not cleaned:
        return ParseResult(rows=[], errors=["TSV içeriği boş."])

    lines = [ln for ln in cleaned.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return ParseResult(rows=[], errors=["TSV içinde geçerli satır bulunamadı."])

    first_cells = [c.strip().lower() for c in lines[0].split("\t")]
    header_tokens = {"term", "word", "front", "meaning", "definition", "back", "meaning_tr", "level", "pos", "example"}
    has_header = bool(set(first_cells) & header_tokens) and len(lines) >= 2

    if has_header:
        reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter="\t")
        for line_num, raw_row in enumerate(reader, start=2):
            norm_keys = {
                (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else v)
                for k, v in raw_row.items()
            }
            if "front" in norm_keys and "term" not in norm_keys:
                norm_keys["term"] = norm_keys["front"]
            if "back" in norm_keys and "meaning" not in norm_keys:
                norm_keys["meaning"] = norm_keys["back"]
            if not any(norm_keys.values()):
                continue
            norm_keys.setdefault("language", default_language)
            norm_keys.setdefault("level", default_level)
            norm_keys.setdefault("group", default_group)
            norm_keys.setdefault("pos", default_pos)
            entry, err = normalize_vocab_entry(norm_keys, default_language=default_language)
            if err or not entry:
                errors.append(f"TSV satır {line_num}: {err}")
                continue
            rows.append(entry)
        return ParseResult(rows=rows, errors=errors)

    # Headerless Quizlet/Anki format: `term<TAB>definition[<TAB>example]`
    for line_num, raw_line in enumerate(lines, start=1):
        parts = [p.strip() for p in raw_line.split("\t")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            errors.append(f"TSV satır {line_num}: Terim ve anlam sekmeyle (Tab) ayrılmalıdır.")
            continue
        term_val = parts[0]
        def_val = parts[1]
        ex_val = parts[2] if len(parts) > 2 else ""
        tr_val = ""
        en_val = def_val
        if " — " in def_val:
            first_seg, rest = def_val.split(" — ", 1)
            tr_val = first_seg.strip()
            if "Ex:" in rest:
                en_part, ex_part = rest.split("Ex:", 1)
                en_val = en_part.strip(" —")
                if not ex_val:
                    ex_val = ex_part.strip()
            else:
                en_val = rest.strip()
        elif any(ch in def_val for ch in "ğüşıöçĞÜŞİÖÇ"):
            tr_val = def_val

        candidate: dict[str, Any] = {
            "term": term_val,
            "meaning": en_val or tr_val,
            "meaning_tr": tr_val,
            "example": ex_val,
            "level": default_level,
            "group": default_group,
            "pos": default_pos,
            "language": default_language,
        }
        entry, err = normalize_vocab_entry(candidate, default_language=default_language)
        if err or not entry:
            errors.append(f"TSV satır {line_num}: {err}")
            continue
        rows.append(entry)

    return ParseResult(rows=rows, errors=errors)


def parse_deck_upload(
    filename: str,
    raw_text: str,
    default_language: str = "en",
    default_level: str = "B1",
    default_group: str = "daily_spoken",
    default_pos: str = "unspecified",
) -> ParseResult:
    """Auto-route uploaded Quizlet/Anki deck files (.tsv/.csv/.txt) to the right parser."""
    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""
    sample_line = next((ln for ln in (raw_text or "").splitlines() if ln.strip()), "")
    if ext == "tsv" or ("\t" in sample_line and ext != "csv"):
        return parse_vocab_tsv(raw_text, default_language, default_level, default_group, default_pos)
    return parse_vocab_csv(raw_text, default_language, default_level, default_group, default_pos)


# ------------------------------------------------------------------
# Isolated Course Card Importers
# ------------------------------------------------------------------


def parse_course_json(json_text: str, course_slug: str) -> ParseResult:
    """Parse isolated course cards from JSON array or course cards.json payload."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    cleaned = json_text.lstrip("\ufeff").strip()
    if not cleaned:
        return ParseResult(rows=[], errors=["JSON input is empty."])
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        return ParseResult(rows=[], errors=[f"Invalid JSON: {exc.msg} (line {exc.lineno})."])

    raw_items = payload.get("cards") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        return ParseResult(rows=[], errors=["Expected a JSON array or an object with a 'cards' array."])

    for idx, item in enumerate(raw_items, start=1):
        card, err = normalize_course_card(item, course_slug=course_slug)
        if err or not card:
            errors.append(f"Item {idx}: {err}")
            continue
        rows.append(card)
    return ParseResult(rows=rows, errors=errors)


def parse_course_csv(csv_text: str, course_slug: str) -> ParseResult:
    """Parse isolated course cards from CSV."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        return ParseResult(rows=[], errors=["CSV input is empty."])
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        return ParseResult(rows=[], errors=["CSV header row is missing."])
    for line_num, raw_row in enumerate(reader, start=2):
        normalized_keys = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else v)
            for k, v in raw_row.items()
        }
        if not any(normalized_keys.values()):
            continue
        card, err = normalize_course_card(normalized_keys, course_slug=course_slug)
        if err or not card:
            errors.append(f"CSV line {line_num}: {err}")
            continue
        rows.append(card)
    return ParseResult(rows=rows, errors=errors)


# ------------------------------------------------------------------
# Exporters: Quizlet TSV, CSV, Versioned JSON
# ------------------------------------------------------------------


def export_vocab_to_quizlet_tsv(
    entries: list[dict[str, Any]],
    include_example: bool = True,
    include_metadata: bool = False,
) -> str:
    """Export vocabulary entries in Quizlet-compatible `term\\tdefinition` TSV format."""
    lines: list[str] = []
    for entry in entries:
        term = _clean_tsv_cell(entry.get("term", ""))
        if not term:
            continue
        if include_metadata:
            meta_bits = [bit for bit in (entry.get("level"), entry.get("pos")) if bit]
            if meta_bits:
                term = f"{term} ({', '.join(meta_bits)})"

        def_parts = []
        meaning_tr = _clean_tsv_cell(entry.get("meaning_tr", ""))
        meaning_en = _clean_tsv_cell(entry.get("meaning", ""))
        if meaning_tr:
            def_parts.append(meaning_tr)
        if meaning_en:
            def_parts.append(meaning_en)
        example = _clean_tsv_cell(entry.get("example", ""))
        if include_example and example:
            def_parts.append(f"Ex: {example}")
        definition = " — ".join(part for part in def_parts if part)
        lines.append(f"{term}\t{definition}")
    return "\n".join(lines)


def export_course_to_quizlet_tsv(
    cards: list[dict[str, Any]],
    include_explanation: bool = True,
) -> str:
    """Export isolated course cards in Quizlet `term\\tdefinition` TSV format."""
    lines: list[str] = []
    for card in cards:
        prompt = _clean_tsv_cell(card.get("prompt", ""))
        answer = _clean_tsv_cell(card.get("answer", ""))
        if not prompt or not answer:
            continue
        explanation = _clean_tsv_cell(card.get("explanation", ""))
        if include_explanation and explanation:
            answer = f"{answer} — {explanation}"
        lines.append(f"{prompt}\t{answer}")
    return "\n".join(lines)


def entries_to_csv_string(entries: list[dict[str, Any]]) -> str:
    """Serialize normalized vocabulary entries to CSV for staging preview or download."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(VOCAB_CSV_COLUMNS))
    writer.writeheader()
    for entry in entries:
        tags = entry.get("tags") or []
        writer.writerow(
            {
                "term": entry.get("term", ""),
                "level": entry.get("level", ""),
                "group": entry.get("group", ""),
                "pos": entry.get("pos", ""),
                "meaning": entry.get("meaning", ""),
                "meaning_tr": entry.get("meaning_tr", ""),
                "explanation_tr": entry.get("explanation_tr", ""),
                "example": entry.get("example", ""),
                "notes": entry.get("notes", ""),
                "source_list": entry.get("source_list", ""),
                "tags": ";".join(tags) if isinstance(tags, list) else str(tags),
            }
        )
    return buffer.getvalue()


def entries_to_json_string(entries: list[dict[str, Any]], language: str = "en") -> str:
    """Serialize vocabulary entries into a versioned JSON pack string."""
    clean_entries = [
        {k: v for k, v in entry.items() if not k.startswith("_")}
        for entry in entries
    ]
    payload = {
        "schema_version": VOCAB_SCHEMA_VERSION,
        "language": language,
        "source": "Study Hub Export",
        "updated_at": utc_now_iso(),
        "entries": clean_entries,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
