"""Convert the open-source Oxford 5000 JSON dataset into Study Hub's versioned en_oxford_seed.json schema.

Preserves existing curated starter entries (including phrasal_verbs and existing IDs so state.json progress stays intact).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from src.schemas import (
    CEFR_LEVELS,
    VOCAB_SCHEMA_VERSION,
    make_vocab_id,
    normalize_vocab_entry,
    utc_now_iso,
)

BUSINESS_ECON_RE = re.compile(
    r"\b("
    r"business|econom\w*|financ\w*|market\w*|bank\w*|invest\w*|profit\w*|revenue|budget|"
    r"compan\w*|corporat\w*|trade|trading|tax\w*|cost\w*|price\w*|pric\w*|currency|inflation|"
    r"debt|credit|loan|capital|asset\w*|shareholder|stock|supply|demand|employ\w*|salary|wage\w*|"
    r"industr\w*|commerc\w*|manufactur\w*|export\w*|import\w*|retail|wholesale|contract\w*|"
    r"audit|accounting|fiscal|monetary|gdp|tariff|subsid\w*|monopol\w*|enterprise|merger|"
    r"manag\w*|executive|client\w*|consumer\w*|customer\w*|strategy|strategic|broker|dividend"
    r")\b",
    flags=re.IGNORECASE,
)

FORMAL_WRITTEN_RE = re.compile(
    r"\b("
    r"formal|academic|research|theor\w*|hypothes\w*|evidenc\w*|argu\w*|essay|literature|"
    r"analy\w*|criteria|criterion|consequen\w*|subsequent\w*|furthermore|moreover|nevertheless|"
    r"however|therefore|whereas|constitut\w*|legislat\w*|judicial|statut\w*|policy|policies|"
    r"principle\w*|methodolog\w*|framework|phenomen\w*|paradigm|coherent|ambiguous|abstract|"
    r"context\w*|concept\w*|ideolog\w*|institution\w*|govern\w*|diplomat\w*|treaty|protocol|"
    r"demonstrat\w*|indicat\w*|establish\w*|significant\w*|fundamental\w*|substantial\w*|"
    r"comprehensive|inevitabl\w*|predominant\w*|explicit\w*|implicit\w*|interpret\w*"
    r")\b",
    flags=re.IGNORECASE,
)


def classify_group(word: str, definition: str, cefr: str, pos: str) -> str:
    """Assign an Oxford 5000 headword into daily_spoken, formal_written, or business_economics."""
    if "phrasal" in (pos or "").lower():
        return "phrasal_verbs"
    haystack = f"{word} {definition}"
    if BUSINESS_ECON_RE.search(haystack):
        return "business_economics"
    if FORMAL_WRITTEN_RE.search(haystack):
        return "formal_written"
    if cefr == "C1":
        return "formal_written"
    return "daily_spoken"


def build_seed(raw_path: Path, output_path: Path) -> dict[str, Any]:
    """Merge existing curated entries with the full Oxford 5000 dataset."""
    existing_payload = json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else {}
    existing_entries = list(existing_payload.get("entries") or [])

    entries_by_id: dict[str, dict[str, Any]] = {}
    seen_word_pos: set[tuple[str, str]] = set()

    # Keep all existing curated entries first (preserves phrasal_verbs & custom notes)
    for item in existing_entries:
        norm, err = normalize_vocab_entry(item, default_language="en")
        if err or not norm:
            continue
        entries_by_id[norm["id"]] = norm
        seen_word_pos.add((norm["term"].lower(), norm["pos"].lower()))

    raw_data = json.loads(raw_path.read_text(encoding="utf-8"))
    raw_records = list(raw_data.values()) if isinstance(raw_data, dict) else list(raw_data)

    added = 0
    skipped = 0
    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        word = str(rec.get("word") or "").strip()
        definition = str(rec.get("definition") or "").strip()
        cefr = str(rec.get("cefr") or "").strip().upper()
        pos = str(rec.get("type") or "unspecified").strip().lower() or "unspecified"
        if not word or not definition or cefr not in CEFR_LEVELS:
            skipped += 1
            continue

        key = (word.lower(), pos.lower())
        if key in seen_word_pos:
            continue

        example = str(rec.get("example") or "").strip()
        phon_br = str(rec.get("phon_br") or "").strip()
        phon_us = str(rec.get("phon_n_am") or "").strip()
        phon_parts = []
        if phon_br:
            phon_parts.append(f"UK {phon_br}")
        if phon_us and phon_us != phon_br:
            phon_parts.append(f"US {phon_us}")
        notes = " · ".join(phon_parts)

        group = classify_group(word, definition, cefr, pos)
        cid = make_vocab_id("en", word, pos)
        if cid in entries_by_id:
            continue

        norm, err = normalize_vocab_entry(
            {
                "id": cid,
                "term": word,
                "language": "en",
                "level": cefr,
                "group": group,
                "pos": pos,
                "meaning": definition,
                "example": example,
                "notes": notes,
                "source_list": "oxford_5000",
                "tags": [cefr.lower(), group],
            },
            default_language="en",
        )
        if err or not norm:
            skipped += 1
            continue

        entries_by_id[norm["id"]] = norm
        seen_word_pos.add(key)
        added += 1

    level_order = {lvl: idx for idx, lvl in enumerate(CEFR_LEVELS)}
    ordered_entries = sorted(
        entries_by_id.values(),
        key=lambda e: (level_order.get(e["level"], 9), e["term"].lower(), e["pos"].lower()),
    )

    payload = {
        "schema_version": VOCAB_SCHEMA_VERSION,
        "language": "en",
        "source": "Oxford 3000/5000 Core (A1-C1) + Phrasal Verbs",
        "description": (
            "Comprehensive English Oxford 3000/5000 CEFR A1-C1 vocabulary bank grouped into "
            "daily_spoken, formal_written, and business_economics, plus a dedicated phrasal_verbs category."
        ),
        "updated_at": utc_now_iso(),
        "entries": ordered_entries,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    counts: dict[str, int] = {}
    group_counts: dict[str, int] = {}
    for e in ordered_entries:
        counts[e["level"]] = counts.get(e["level"], 0) + 1
        group_counts[e["group"]] = group_counts.get(e["group"], 0) + 1

    return {
        "total": len(ordered_entries),
        "added": added,
        "skipped": skipped,
        "by_level": counts,
        "by_group": group_counts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Study Hub en_oxford_seed.json from raw Oxford 5000 JSON.")
    parser.add_argument("--input", required=True, help="Path to raw oxford_5000.json")
    parser.add_argument("--output", default="data/vocab/en_oxford_seed.json", help="Output seed JSON path")
    args = parser.parse_args()
    summary = build_seed(Path(args.input), Path(args.output))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
