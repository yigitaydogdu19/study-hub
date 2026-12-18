"""Enrich data/vocab/en_oxford_seed.json with Turkish translations (meaning_tr) and Turkish explanations (explanation_tr).

Combines:
1. Open-source Oxford 3000 Turkish CSV (primary Turkish translation, synonyms, antonyms, collocations)
2. Open-source EN-TR dictionary JSON (500k+ categorized POS-tagged Turkish translations)
"""

from __future__ import annotations

import argparse
import csv
import json
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from src.schemas import utc_now_iso

POS_TO_DICT_TYPES: dict[str, set[str]] = {
    "noun": {"n.", "n"},
    "verb": {"v.", "v", "vt.", "vi."},
    "phrasal verb": {"v.", "v", "phr.", "expr."},
    "adjective": {"adj.", "adj"},
    "adverb": {"adv.", "adv"},
    "preposition": {"prep.", "prep"},
    "conjunction": {"conj.", "conj"},
    "pronoun": {"pron.", "pron"},
    "exclamation": {"interj.", "excl."},
    "determiner": {"det.", "adj.", "pron."},
    "modal verb": {"v.", "aux."},
    "auxiliary verb": {"v.", "aux."},
}

CATEGORY_PRIORITY: dict[str, int] = {
    "Common Usage": 0,
    "General": 1,
    "Speaking": 2,
    "Colloquial": 3,
    "Trade/Economic": 4,
    "Economy": 4,
    "Business": 4,
    "Finance": 5,
    "Law": 5,
    "Education": 5,
}

POS_TR_LABELS: dict[str, str] = {
    "noun": "isim",
    "verb": "fiil",
    "phrasal verb": "öbek fiil (phrasal verb)",
    "adjective": "sıfat",
    "adverb": "zarf",
    "preposition": "edat",
    "conjunction": "bağlaç",
    "pronoun": "zamir",
    "determiner": "belirteç",
    "exclamation": "ünlem",
    "modal verb": "yardımcı fiil (modal)",
    "auxiliary verb": "yardımcı fiil",
    "number": "sayı",
    "ordinal number": "sıra sayısı",
    "indefinite article": "belirsiz tanımlık",
    "definite article": "belirli tanımlık",
}


def _clean_field(val: str | None) -> str:
    txt = str(val or "").strip()
    return "" if txt.lower() in ("none", "n/a", "null", "-") else txt


def _load_ox3000_csv(csv_path: Path) -> tuple[dict[tuple[str, str], dict[str, str]], dict[str, dict[str, str]]]:
    by_word_pos: dict[tuple[str, str], dict[str, str]] = {}
    by_word: dict[str, dict[str, str]] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            word = _clean_field(row.get("Word")).lower()
            pos = _clean_field(row.get("Part of Speech")).lower()
            tr_val = _clean_field(row.get("Turkish Translation"))
            if not word or not tr_val:
                continue
            record = {
                "tr": tr_val,
                "synonyms": _clean_field(row.get("Synonyms")),
                "antonyms": _clean_field(row.get("Antonyms")),
                "collocations": _clean_field(row.get("Collocations")),
                "related": _clean_field(row.get("Related Forms")),
            }
            if pos:
                by_word_pos.setdefault((word, pos), record)
            by_word.setdefault(word, record)
    return by_word_pos, by_word


def _load_dictionary_zip(zip_path: Path, target_words: set[str]) -> dict[str, list[tuple[int, str, str, str]]]:
    """Load only entries matching our target Oxford 5000 words for speed and low memory."""
    index: dict[str, list[tuple[int, str, str, str]]] = defaultdict(list)
    with zipfile.ZipFile(zip_path, "r") as zf:
        raw = json.loads(zf.read("dictionary.json").decode("utf-8"))
    for item in raw:
        word = str(item.get("word") or "").strip().lower()
        if word not in target_words:
            continue
        tr_text = str(item.get("tr") or "").strip()
        if not tr_text:
            continue
        cat = str(item.get("category") or "General").strip()
        typ = str(item.get("type") or "").strip().lower()
        prio = CATEGORY_PRIORITY.get(cat, 8)
        index[word].append((prio, typ, cat, tr_text))

    for word in index:
        index[word].sort(key=lambda t: t[0])
    return index


def _dedupe_preserve(items: list[str], limit: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in items:
        clean = x.strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            out.append(clean)
            if len(out) >= limit:
                break
    return out


def enrich_seed(seed_path: Path, ox3000_csv: Path, dict_zip: Path) -> dict[str, Any]:
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = list(payload.get("entries") or [])

    target_words = {str(e.get("term") or "").strip().lower() for e in entries}
    ox_by_wp, ox_by_w = _load_ox3000_csv(ox3000_csv)
    dict_idx = _load_dictionary_zip(dict_zip, target_words)

    enriched_tr = 0
    enriched_expl = 0
    missing_words: list[str] = []

    for entry in entries:
        word = str(entry.get("term") or "").strip().lower()
        pos = str(entry.get("pos") or "").strip().lower()
        level = str(entry.get("level") or "B1").upper()

        ox = ox_by_wp.get((word, pos)) or ox_by_w.get(word)
        dict_hits = dict_idx.get(word, [])
        wanted_types = POS_TO_DICT_TYPES.get(pos, set())

        # Prefer POS-matched dictionary entries first, then general entries
        pos_matched = [h[3] for h in dict_hits if wanted_types and h[1] in wanted_types]
        all_tr = [h[3] for h in dict_hits]
        candidate_trs = pos_matched + [t for t in all_tr if t not in pos_matched]

        primary_candidates: list[str] = []
        if ox and ox.get("tr"):
            for part in ox["tr"].split(","):
                primary_candidates.append(part.strip())
        primary_candidates.extend(candidate_trs)

        short_trs = _dedupe_preserve(primary_candidates, limit=3)
        extra_trs = _dedupe_preserve(
            [t for t in primary_candidates if t.lower() not in {s.lower() for s in short_trs}],
            limit=5,
        )

        meaning_tr = ", ".join(short_trs)

        expl_parts: list[str] = []
        pos_tr = POS_TR_LABELS.get(pos, pos or "kelime")
        if meaning_tr:
            if extra_trs:
                expl_parts.append(
                    f"({level} · {pos_tr}) Diğer Türkçe karşılıkları: {', '.join(extra_trs)}."
                )
            else:
                expl_parts.append(f"({level} · {pos_tr}) Temel Türkçe karşılığı: {meaning_tr}.")

        if ox:
            if ox.get("collocations"):
                expl_parts.append(f"Sık kullanılan kalıplar: {ox['collocations']}.")
            if ox.get("synonyms"):
                expl_parts.append(f"Eş anlamlılar: {ox['synonyms']}.")
            if ox.get("antonyms"):
                expl_parts.append(f"Zıt anlamlılar: {ox['antonyms']}.")

        explanation_tr = " ".join(expl_parts).strip()

        if meaning_tr:
            entry["meaning_tr"] = meaning_tr
            enriched_tr += 1
        else:
            entry.setdefault("meaning_tr", "")
            missing_words.append(entry["term"])

        if explanation_tr:
            entry["explanation_tr"] = explanation_tr
            enriched_expl += 1
        else:
            entry.setdefault("explanation_tr", "")

    payload["updated_at"] = utc_now_iso()
    payload["entries"] = entries
    seed_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "total": len(entries),
        "with_meaning_tr": enriched_tr,
        "with_explanation_tr": enriched_expl,
        "missing_count": len(missing_words),
        "sample_missing": missing_words[:15],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Enrich en_oxford_seed.json with Turkish translations.")
    parser.add_argument("--seed", default="data/vocab/en_oxford_seed.json")
    parser.add_argument("--ox3000-csv", required=True)
    parser.add_argument("--dict-zip", required=True)
    args = parser.parse_args()
    summary = enrich_seed(Path(args.seed), Path(args.ox3000_csv), Path(args.dict_zip))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
