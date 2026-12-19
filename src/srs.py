"""Scientific SM-2 spaced repetition engine, leech detection, analytics, typing diff & quiz builder."""

from __future__ import annotations

import html
import math
import random
import re
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any

_TR_MONTHS_SHORT: tuple[str, ...] = (
    "",
    "Oca",
    "Şub",
    "Mar",
    "Nis",
    "May",
    "Haz",
    "Tem",
    "Ağu",
    "Eyl",
    "Eki",
    "Kas",
    "Ara",
)

DEFAULT_EASE_FACTOR = 2.5
MIN_EASE_FACTOR = 1.3
MAX_EASE_FACTOR = 3.5
LEECH_THRESHOLD = 4
MASTERED_INTERVAL_DAYS = 21
MASTERED_MIN_REPS = 3
VALID_SM2_RATINGS: tuple[str, ...] = ("again", "hard", "good", "easy")

STATUS_LABELS_TR: dict[str, str] = {
    "new": "Yeni",
    "learning": "Öğreniliyor",
    "reviewing": "Tekrar Ediliyor",
    "mastered": "Ustalaşıldı",
}

STATUS_LABELS_EN: dict[str, str] = {
    "new": "New",
    "learning": "Learning",
    "reviewing": "Reviewing",
    "mastered": "Mastered",
}

_TR_WEEKDAYS: tuple[str, ...] = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
_IPA_RE = re.compile(r"(?:UK|US)?\s*/([^/\n]{1,60})/")


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc).replace(microsecond=0)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc, microsecond=0)
    return now.astimezone(timezone.utc).replace(microsecond=0)


def _to_iso(dt: datetime) -> str:
    return _utc_now(dt).isoformat().replace("+00:00", "Z")


def parse_iso_dt(value: Any) -> datetime | None:
    """Safely parse an ISO-8601 timestamp string into a UTC datetime."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def status_label(status: str, ui_lang: str = "tr") -> str:
    """Return localized display label for an SM-2 card status."""
    key = str(status or "new").strip().lower()
    table = STATUS_LABELS_EN if ui_lang == "en" else STATUS_LABELS_TR
    return table.get(key, table["new"])


def normalize_card_progress(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Non-destructively upgrade a legacy progress dict to the full SM-2 schema."""
    if not isinstance(raw, dict) or not raw:
        return {
            "rating": "",
            "ease_factor": DEFAULT_EASE_FACTOR,
            "interval": 0.0,
            "interval_days": 0,
            "repetitions": 0,
            "next_review_date": "",
            "due_at": "",
            "lapses": 0,
            "consecutive_again": 0,
            "is_leech": False,
            "status": "new",
            "again_count": 0,
            "hard_count": 0,
            "good_count": 0,
            "easy_count": 0,
            "streak": 0,
            "last_reviewed_at": "",
            "mnemonic": "",
        }

    raw_rating = str(raw.get("rating") or raw.get("last_rating") or "").strip().lower()
    again_count = max(0, int(raw.get("again_count") or 0))
    hard_count = max(0, int(raw.get("hard_count") or 0))
    good_count = max(0, int(raw.get("good_count") or 0))
    easy_count = max(0, int(raw.get("easy_count") or 0))
    streak = max(0, int(raw.get("streak") or 0))

    raw_ef = raw.get("ease_factor")
    try:
        ef = float(raw_ef) if raw_ef is not None else DEFAULT_EASE_FACTOR
    except (TypeError, ValueError):
        ef = DEFAULT_EASE_FACTOR
    ef = max(MIN_EASE_FACTOR, min(MAX_EASE_FACTOR, round(ef, 2)))

    raw_interval = raw.get("interval") if raw.get("interval") is not None else raw.get("interval_days")
    try:
        interval = float(raw_interval) if raw_interval is not None else 0.0
    except (TypeError, ValueError):
        interval = 0.0
    interval = max(0.0, interval)

    raw_reps = raw.get("repetitions")
    if raw_reps is None:
        reps = streak if streak > 0 else (1 if raw_rating in ("hard", "good", "easy") else 0)
    else:
        try:
            reps = max(0, int(raw_reps))
        except (TypeError, ValueError):
            reps = 0

    raw_lapses = raw.get("lapses")
    try:
        lapses = max(0, int(raw_lapses)) if raw_lapses is not None else again_count
    except (TypeError, ValueError):
        lapses = again_count

    raw_consec = raw.get("consecutive_again")
    if raw_consec is None:
        consec_again = min(again_count, 1) if raw_rating == "again" else 0
    else:
        try:
            consec_again = max(0, int(raw_consec))
        except (TypeError, ValueError):
            consec_again = 0

    is_leech = bool(raw.get("is_leech", False)) or consec_again >= LEECH_THRESHOLD
    next_rev = str(raw.get("next_review_date") or raw.get("due_at") or "").strip()

    raw_status = str(raw.get("status") or "").strip().lower()
    if raw_status in ("new", "learning", "reviewing", "mastered"):
        status = raw_status
    elif not raw_rating and reps == 0 and interval == 0:
        status = "new"
    elif raw_rating == "again" or interval <= 0:
        status = "learning"
    elif interval >= MASTERED_INTERVAL_DAYS and reps >= MASTERED_MIN_REPS:
        status = "mastered"
    else:
        status = "reviewing"

    return {
        "rating": raw_rating,
        "ease_factor": ef,
        "interval": interval,
        "interval_days": int(round(interval)),
        "repetitions": reps,
        "next_review_date": next_rev,
        "due_at": next_rev,
        "lapses": lapses,
        "consecutive_again": consec_again,
        "is_leech": is_leech,
        "status": status,
        "again_count": again_count,
        "hard_count": hard_count,
        "good_count": good_count,
        "easy_count": easy_count,
        "streak": streak,
        "last_reviewed_at": str(raw.get("last_reviewed_at") or "").strip(),
        "mnemonic": str(raw.get("mnemonic") or "").strip(),
    }


def compute_sm2(
    prev_record: dict[str, Any] | None,
    rating: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute the next SM-2 scheduling record for ('again' | 'hard' | 'good' | 'easy')."""
    rating_norm = str(rating or "").strip().lower()
    if rating_norm not in VALID_SM2_RATINGS:
        raise ValueError(f"Invalid rating '{rating}'. Expected one of {VALID_SM2_RATINGS}.")

    ts = _utc_now(now)
    now_iso = _to_iso(ts)
    prev = normalize_card_progress(prev_record)

    ef = float(prev["ease_factor"])
    prev_interval = float(prev["interval"])
    prev_reps = int(prev["repetitions"])
    lapses = int(prev["lapses"])
    consec_again = int(prev["consecutive_again"])
    prev_leech = bool(prev["is_leech"])
    again_count = int(prev["again_count"])
    hard_count = int(prev["hard_count"])
    good_count = int(prev["good_count"])
    easy_count = int(prev["easy_count"])
    streak = int(prev["streak"])

    if rating_norm == "again":
        again_count += 1
        lapses += 1
        consec_again += 1
        reps = 0
        streak = 0
        interval = 0.0
        ef = max(MIN_EASE_FACTOR, round(ef - 0.20, 2))
        next_dt = ts + timedelta(minutes=10)
        is_leech = prev_leech or (consec_again >= LEECH_THRESHOLD)
        status = "learning"
    elif rating_norm == "hard":
        hard_count += 1
        consec_again = 0
        ef = max(MIN_EASE_FACTOR, round(ef - 0.15, 2))
        interval = 1.0 if prev_interval <= 0 else float(max(1, round(prev_interval * 1.2)))
        reps = max(1, prev_reps)
        streak = max(1, streak)
        next_dt = ts + timedelta(days=interval)
        is_leech = prev_leech
        status = "mastered" if (interval >= MASTERED_INTERVAL_DAYS and reps >= MASTERED_MIN_REPS) else "reviewing"
    elif rating_norm == "good":
        good_count += 1
        consec_again = 0
        reps = prev_reps + 1
        streak += 1
        if reps == 1:
            interval = 1.0
        elif reps == 2:
            interval = 6.0
        else:
            interval = float(max(int(round(prev_interval)) + 1, round(prev_interval * ef)))
        next_dt = ts + timedelta(days=interval)
        is_leech = False if reps >= 2 else prev_leech
        status = "mastered" if (interval >= MASTERED_INTERVAL_DAYS and reps >= MASTERED_MIN_REPS) else "reviewing"
    else:  # easy
        easy_count += 1
        consec_again = 0
        reps = prev_reps + 1
        streak += 1
        ef = min(MAX_EASE_FACTOR, round(ef + 0.15, 2))
        if reps == 1:
            interval = 4.0
        elif reps == 2:
            interval = 10.0
        else:
            interval = float(max(int(round(prev_interval)) + 2, round(prev_interval * ef * 1.3)))
        next_dt = ts + timedelta(days=interval)
        is_leech = False
        status = "mastered" if (interval >= MASTERED_INTERVAL_DAYS and reps >= MASTERED_MIN_REPS) else "reviewing"

    next_iso = _to_iso(next_dt)
    return {
        "rating": rating_norm,
        "ease_factor": ef,
        "interval": interval,
        "interval_days": int(round(interval)),
        "repetitions": reps,
        "next_review_date": next_iso,
        "due_at": next_iso,
        "lapses": lapses,
        "consecutive_again": consec_again,
        "is_leech": is_leech,
        "status": status,
        "again_count": again_count,
        "hard_count": hard_count,
        "good_count": good_count,
        "easy_count": easy_count,
        "streak": streak,
        "last_reviewed_at": now_iso,
        "mnemonic": str(prev.get("mnemonic") or "").strip(),
    }


def format_interval_tr(interval_days: float, is_again: bool = False) -> str:
    """Format an SM-2 interval cleanly in Turkish for rating buttons and badges."""
    if is_again or interval_days <= 0:
        return "<10 dk"
    days = int(round(interval_days))
    if days < 1:
        return "<1 gün"
    if days < 30:
        return f"{days} gün"
    if days < 365:
        months = round(days / 30.0, 1)
        if months == int(months):
            return f"{int(months)} ay"
        return f"{months:.1f} ay"
    years = round(days / 365.0, 1)
    if years == int(years):
        return f"{int(years)} yıl"
    return f"{years:.1f} yıl"


def format_interval_short(interval_days: float, is_again: bool = False) -> str:
    """Format an SM-2 interval as a compact badge string."""
    if is_again or interval_days <= 0:
        return "<10D"
    days = int(round(interval_days))
    if days < 30:
        return f"{days}G"
    if days < 365:
        return f"{max(1, round(days / 30))}A"
    return f"{max(1, round(days / 365))}Y"


def preview_sm2_intervals(
    prev_record: dict[str, Any] | None,
    now: datetime | None = None,
) -> dict[str, str]:
    """Return dynamic Turkish interval preview labels for all 4 SM-2 buttons."""
    ts = _utc_now(now)
    out: dict[str, str] = {}
    for rating in VALID_SM2_RATINGS:
        sim = compute_sm2(prev_record, rating, now=ts)
        out[rating] = format_interval_tr(float(sim["interval"]), is_again=(rating == "again"))
    return out


def is_card_due(record: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """Return True if a reviewed card is due for review right now (never counts brand-new cards)."""
    if not isinstance(record, dict) or not record:
        return False
    norm = normalize_card_progress(record)
    if norm["status"] == "new":
        return False
    if norm["status"] == "learning":
        return True
    due_dt = parse_iso_dt(norm["next_review_date"])
    if due_dt is None:
        return True
    return due_dt <= _utc_now(now)


def count_study_buckets(
    entries: list[dict[str, Any]],
    progress_map: dict[str, dict[str, Any]] | None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Aggregate New, Learning, Reviewing, Mastered, Due Today, and Leech counts."""
    pmap = progress_map or {}
    ts = _utc_now(now)
    new_c = 0
    learning_c = 0
    reviewing_c = 0
    mastered_c = 0
    due_c = 0
    leech_c = 0

    for entry in entries:
        cid = entry.get("id")
        raw = pmap.get(cid) if cid else None
        if not raw:
            new_c += 1
            continue
        norm = normalize_card_progress(raw)
        st_name = norm["status"]
        if st_name == "new":
            new_c += 1
        elif st_name == "learning":
            learning_c += 1
        elif st_name == "mastered":
            mastered_c += 1
        else:
            reviewing_c += 1

        if norm["is_leech"]:
            leech_c += 1
        if is_card_due(norm, now=ts):
            due_c += 1

    return {
        "new": new_c,
        "learning": learning_c,
        "reviewing": reviewing_c,
        "mastered": mastered_c,
        "due": due_c,
        "leech": leech_c,
        "total": len(entries),
    }


def compute_study_analytics(
    entries: list[dict[str, Any]],
    progress_map: dict[str, dict[str, Any]] | None,
    study_stats: dict[str, Any] | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute streak, today's target progress, mastery %, and 7-day study intensity."""
    ts = _utc_now(now)
    today = ts.date()
    stats = study_stats if isinstance(study_stats, dict) else {}
    daily_goal = max(5, min(200, int(stats.get("daily_goal") or 30)))
    raw_log = stats.get("daily_log") if isinstance(stats.get("daily_log"), dict) else {}
    daily_log: dict[str, int] = {}
    for k, v in raw_log.items():
        try:
            daily_log[str(k)] = max(0, int(v))
        except (TypeError, ValueError):
            continue

    today_key = today.isoformat()
    today_count = daily_log.get(today_key, 0)

    # Streak: consecutive days ending today (or yesterday if today hasn't started yet)
    streak_days = 0
    cursor = today if today_count > 0 else (today - timedelta(days=1))
    while daily_log.get(cursor.isoformat(), 0) > 0:
        streak_days += 1
        cursor -= timedelta(days=1)

    buckets = count_study_buckets(entries, progress_map, now=ts)
    total = max(1, buckets["total"])
    mastery_pct = round((buckets["mastered"] / total) * 100.0, 1) if buckets["total"] else 0.0

    last_7_days: list[dict[str, Any]] = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        iso = day.isoformat()
        last_7_days.append(
            {
                "iso": iso,
                "label": _TR_WEEKDAYS[day.weekday()],
                "day_num": day.day,
                "count": daily_log.get(iso, 0),
                "is_today": offset == 0,
            }
        )

    return {
        "streak_days": streak_days,
        "today_count": today_count,
        "daily_goal": daily_goal,
        "mastery_pct": mastery_pct,
        "buckets": buckets,
        "last_7_days": last_7_days,
    }


def _split_csv_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    parts = re.split(r"[;,]", str(value))
    return [p.strip() for p in parts if p.strip()]


def extract_card_details(card: dict[str, Any], seed: int | None = None) -> dict[str, Any]:
    """Parse IPA, examples (with optional anti-memorization rotation), synonyms, antonyms, and collocations."""
    raw_notes = str(card.get("notes") or "").strip()
    raw_expl = str(card.get("explanation_tr") or "").strip()
    ipa = str(card.get("ipa") or "").strip()

    remaining_notes = raw_notes
    if not ipa and raw_notes:
        ipa_match = _IPA_RE.search(raw_notes)
        if ipa_match:
            ipa = f"/{ipa_match.group(1).strip()}/"
            remaining_notes = (raw_notes[: ipa_match.start()] + raw_notes[ipa_match.end() :]).strip(" ·|-;")

    synonyms = _split_csv_list(card.get("synonyms"))
    antonyms = _split_csv_list(card.get("antonyms"))
    collocations = _split_csv_list(card.get("collocations"))

    clean_expl = raw_expl
    if clean_expl:
        # Extract embedded Turkish metadata sentences from Oxford seed explanation_tr
        col_m = re.search(r"Sık kullanılan kalıplar:\s*([^\.]+)\.", clean_expl)
        if col_m:
            if not collocations:
                collocations = _split_csv_list(col_m.group(1))
            clean_expl = (clean_expl[: col_m.start()] + clean_expl[col_m.end() :]).strip()

        syn_m = re.search(r"Eş anlamlılar:\s*([^\.]+)\.", clean_expl)
        if syn_m:
            if not synonyms:
                synonyms = _split_csv_list(syn_m.group(1))
            clean_expl = (clean_expl[: syn_m.start()] + clean_expl[syn_m.end() :]).strip()

        ant_m = re.search(r"Zıt anlamlılar:\s*([^\.]+)\.", clean_expl)
        if ant_m:
            if not antonyms:
                antonyms = _split_csv_list(ant_m.group(1))
            clean_expl = (clean_expl[: ant_m.start()] + clean_expl[ant_m.end() :]).strip()

        clean_expl = re.sub(r"\s{2,}", " ", clean_expl).strip()

    all_examples: list[str] = []
    raw_examples = card.get("examples")
    if isinstance(raw_examples, list):
        for s in raw_examples:
            cleaned_s = str(s).strip()
            if cleaned_s and cleaned_s not in all_examples:
                all_examples.append(cleaned_s)
    single_ex = str(card.get("example") or "").strip()
    if single_ex:
        # Split multi-sentence example blobs separated by newline, "|", or " ; "
        # (never split short slash phrases like "a man/horse/unit")
        for part in re.split(r"[\n|]+|\s+;\s+", single_ex):
            cleaned = part.strip()
            if cleaned and cleaned not in all_examples:
                all_examples.append(cleaned)

    rotated_examples = list(all_examples)
    if len(rotated_examples) > 1 and seed is not None:
        rng = random.Random(f"{card.get('id', '')}:{seed}")
        rng.shuffle(rotated_examples)

    return {
        "ipa": ipa,
        "clean_explanation_tr": clean_expl,
        "examples": rotated_examples[:2],
        "all_examples": all_examples,
        "synonyms": synonyms[:6],
        "antonyms": antonyms[:6],
        "collocations": collocations[:6],
        "remaining_notes": remaining_notes,
    }


def highlight_term_html(sentence: str, term: str) -> str:
    """Safely HTML-escape an example sentence and bold-highlight occurrences of `term`."""
    safe_sentence = html.escape(str(sentence or ""))
    clean_term = str(term or "").strip()
    if not clean_term or not safe_sentence:
        return safe_sentence
    escaped_term = re.escape(html.escape(clean_term))
    pattern = re.compile(rf"\b({escaped_term}\w*)\b", flags=re.IGNORECASE)
    return pattern.sub(r'<strong class="sh-hl-term">\1</strong>', safe_sentence)


def diff_typed_answer(typed: str, expected: str) -> dict[str, Any]:
    """Compare a user's typed answer case-insensitively and produce character-level HTML diff."""
    raw_typed = str(typed or "").strip()
    raw_expected = str(expected or "").strip()
    norm_typed = re.sub(r"\s+", " ", raw_typed).lower()
    norm_expected = re.sub(r"\s+", " ", raw_expected).lower()
    is_correct = bool(norm_expected) and norm_typed == norm_expected

    if is_correct:
        diff_html = f'<span class="sh-diff-ok">{html.escape(raw_expected)}</span>'
        expected_html = f'<span class="sh-diff-ok">{html.escape(raw_expected)}</span>'
        return {
            "is_correct": True,
            "similarity": 1.0,
            "typed_html": diff_html,
            "expected_html": expected_html,
            "typed": raw_typed,
            "expected": raw_expected,
        }

    matcher = SequenceMatcher(None, norm_typed, norm_expected)
    typed_parts: list[str] = []
    expected_parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        t_chunk = html.escape(norm_typed[i1:i2])
        e_chunk = html.escape(norm_expected[j1:j2])
        if tag == "equal":
            typed_parts.append(f'<span class="sh-diff-ok">{t_chunk}</span>')
            expected_parts.append(f'<span class="sh-diff-ok">{e_chunk}</span>')
        elif tag == "replace":
            if t_chunk:
                typed_parts.append(f'<span class="sh-diff-bad">{t_chunk}</span>')
            if e_chunk:
                expected_parts.append(f'<span class="sh-diff-miss">{e_chunk}</span>')
        elif tag == "delete":
            if t_chunk:
                typed_parts.append(f'<span class="sh-diff-bad">{t_chunk}</span>')
        elif tag == "insert":
            if e_chunk:
                expected_parts.append(f'<span class="sh-diff-miss">{e_chunk}</span>')

    return {
        "is_correct": False,
        "similarity": round(matcher.ratio(), 2),
        "typed_html": "".join(typed_parts) or '<span class="sh-diff-bad">(boş)</span>',
        "expected_html": "".join(expected_parts),
        "typed": raw_typed,
        "expected": raw_expected,
    }


def _quiz_label(card: dict[str, Any], side: str) -> str:
    if side == "term":
        return str(card.get("term") or "").strip()
    tr_m = str(card.get("meaning_tr") or "").strip()
    en_m = str(card.get("meaning") or "").strip()
    if tr_m:
        # Keep quiz options crisp when Oxford seed packs multiple comma-separated glosses
        short = ", ".join(p.strip() for p in tr_m.split(",")[:2] if p.strip())
        return short or tr_m
    return en_m


def build_quiz_question(
    card: dict[str, Any],
    primary_pool: list[dict[str, Any]],
    fallback_pool: list[dict[str, Any]],
    direction: str = "en_to_tr",
    seed: int = 0,
) -> dict[str, Any]:
    """Build a 4-option MCQ from the same deck/filter, falling back to same CEFR level then all."""
    prompt_side = "term" if direction == "en_to_tr" else "meaning"
    option_side = "meaning" if direction == "en_to_tr" else "term"

    prompt_text = _quiz_label(card, prompt_side)
    correct_text = _quiz_label(card, option_side)
    card_id = card.get("id")
    card_level = str(card.get("level") or "").upper()

    rng = random.Random(f"{card_id}:{direction}:{seed}")
    seen_labels: set[str] = {correct_text.lower()}
    distractors: list[str] = []

    def _draw_from(pool: list[dict[str, Any]]) -> None:
        candidates = [c for c in pool if c.get("id") != card_id]
        rng.shuffle(candidates)
        for cand in candidates:
            if len(distractors) >= 3:
                return
            lbl = _quiz_label(cand, option_side)
            if not lbl or lbl.lower() in seen_labels:
                continue
            seen_labels.add(lbl.lower())
            distractors.append(lbl)

    _draw_from(primary_pool)
    if len(distractors) < 3 and card_level:
        _draw_from([c for c in fallback_pool if str(c.get("level") or "").upper() == card_level])
    if len(distractors) < 3:
        _draw_from(fallback_pool)

    options = [correct_text] + distractors[:3]
    rng.shuffle(options)
    correct_index = options.index(correct_text)

    return {
        "card_id": card_id,
        "direction": direction,
        "prompt": prompt_text,
        "correct_text": correct_text,
        "options": options,
        "correct_index": correct_index,
        "pos": str(card.get("pos") or ""),
        "level": card_level,
    }


def build_cloze_prompt(card: dict[str, Any], seed: int | None = None) -> dict[str, Any]:
    """Build a Cloze (fill-in-the-blank) item hiding the target word with `_____` and inline split parts."""
    raw_term = str(card.get("term") or "").strip()
    meaning_tr = str(card.get("meaning_tr") or "").strip()
    meaning_en = str(card.get("meaning") or "").strip()
    details = extract_card_details(card, seed=seed)

    chosen_sentence = ""
    expected_surface = raw_term
    masked_sentence = ""

    if raw_term:
        pattern = re.compile(rf"\b({re.escape(raw_term)}\w*)\b", flags=re.IGNORECASE)
        for ex in details["all_examples"] if seed is None else (details["examples"] + [x for x in details["all_examples"] if x not in details["examples"]]):
            m = pattern.search(ex)
            if m:
                chosen_sentence = ex
                expected_surface = m.group(1)
                masked_sentence = pattern.sub("_____", ex, count=1)
                break

    if not masked_sentence:
        # Clean contextual fallback when the example sentence doesn't contain the exact word
        if meaning_en:
            chosen_sentence = f"The word '{raw_term}' means: {meaning_en}"
            masked_sentence = f"_____ ({meaning_en})"
        elif meaning_tr:
            chosen_sentence = f"'{raw_term}' kelimesinin anlamı: {meaning_tr}"
            masked_sentence = f"_____ ({meaning_tr})"
        else:
            chosen_sentence = raw_term
            masked_sentence = "_____"
        expected_surface = raw_term

    if "_____" in masked_sentence:
        before_raw, after_raw = masked_sentence.split("_____", 1)
        before_blank = before_raw.strip()
        after_blank = after_raw.strip()
    else:
        before_blank = ""
        after_blank = masked_sentence.strip()

    return {
        "card_id": card.get("id"),
        "masked_sentence": masked_sentence,
        "before_blank": before_blank,
        "after_blank": after_blank,
        "full_sentence": chosen_sentence,
        "expected_base": raw_term,
        "expected_surface": expected_surface,
        "hint_tr": meaning_tr,
        "hint_en": meaning_en,
        "pos": str(card.get("pos") or ""),
        "level": str(card.get("level") or "B1"),
    }


def check_cloze_answer(typed: str, cloze_data: dict[str, Any]) -> dict[str, Any]:
    """Accept either the base lemma or exact inflected surface word; return colored diff."""
    raw_typed = str(typed or "").strip()
    base = str(cloze_data.get("expected_base") or "").strip()
    surface = str(cloze_data.get("expected_surface") or base).strip()

    norm_typed = re.sub(r"\s+", " ", raw_typed).lower()
    if base and norm_typed == re.sub(r"\s+", " ", base).lower():
        res = diff_typed_answer(raw_typed, base)
        res["matched_target"] = base
        return res
    if surface and norm_typed == re.sub(r"\s+", " ", surface).lower():
        res = diff_typed_answer(raw_typed, surface)
        res["matched_target"] = surface
        return res

    # Pick whichever target is closer for the character-level diff
    diff_base = diff_typed_answer(raw_typed, base or surface)
    diff_surf = diff_typed_answer(raw_typed, surface or base)
    chosen = diff_surf if diff_surf["similarity"] > diff_base["similarity"] else diff_base
    chosen["matched_target"] = chosen["expected"]
    return chosen


def apply_daily_limits(
    session_cards: list[dict[str, Any]],
    progress_map: dict[str, dict[str, Any]] | None,
    study_stats: dict[str, Any] | None,
    daily_new_limit: int = 20,
    daily_review_limit: int = 100,
    enforce: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Cap today's new and review cards to prevent backlog overwhelm (prioritizing due/reviews)."""
    ts = _utc_now(now)
    today_key = ts.date().isoformat()
    pmap = progress_map or {}
    stats = study_stats if isinstance(study_stats, dict) else {}
    breakdown = stats.get("daily_breakdown") if isinstance(stats.get("daily_breakdown"), dict) else {}
    today_entry = breakdown.get(today_key) if isinstance(breakdown.get(today_key), dict) else {}

    today_new_done = max(0, int(today_entry.get("new") or 0))
    today_review_done = max(0, int(today_entry.get("review") or 0))
    safe_new_lim = max(0, int(daily_new_limit))
    safe_rev_lim = max(0, int(daily_review_limit))

    new_remaining = max(0, safe_new_lim - today_new_done)
    review_remaining = max(0, safe_rev_lim - today_review_done)

    if not enforce:
        return {
            "cards": list(session_cards),
            "new_remaining": new_remaining,
            "review_remaining": review_remaining,
            "today_new_done": today_new_done,
            "today_review_done": today_review_done,
            "capped_new": 0,
            "capped_review": 0,
            "limit_reached": False,
        }

    review_cards: list[dict[str, Any]] = []
    new_cards: list[dict[str, Any]] = []
    for card in session_cards:
        rec = pmap.get(card.get("id"))
        norm = normalize_card_progress(rec)
        if norm["status"] == "new":
            new_cards.append(card)
        else:
            review_cards.append(card)

    allowed_reviews = review_cards[:review_remaining] if review_remaining > 0 else []
    allowed_new = new_cards[:new_remaining] if new_remaining > 0 else []
    capped_review = max(0, len(review_cards) - len(allowed_reviews))
    capped_new = max(0, len(new_cards) - len(allowed_new))

    # Prioritize reviews/due cards first, then today's new cards
    limited = allowed_reviews + allowed_new
    limit_reached = bool(session_cards) and len(limited) == 0 and (capped_new > 0 or capped_review > 0)

    return {
        "cards": limited,
        "new_remaining": new_remaining,
        "review_remaining": review_remaining,
        "today_new_done": today_new_done,
        "today_review_done": today_review_done,
        "capped_new": capped_new,
        "capped_review": capped_review,
        "limit_reached": limit_reached,
    }


def build_activity_heatmap(
    study_stats: dict[str, Any] | None,
    days: int = 90,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a GitHub-style activity heatmap covering the last `days` (default 90)."""
    ts = _utc_now(now)
    today = ts.date()
    safe_days = max(7, min(365, int(days or 90)))
    stats = study_stats if isinstance(study_stats, dict) else {}
    raw_log = stats.get("daily_log") if isinstance(stats.get("daily_log"), dict) else {}
    daily_log: dict[str, int] = {}
    for k, v in raw_log.items():
        try:
            daily_log[str(k)] = max(0, int(v))
        except (TypeError, ValueError):
            continue

    cells: list[dict[str, Any]] = []
    total_reviews = 0
    active_days = 0
    max_count = 0

    for offset in range(safe_days - 1, -1, -1):
        d = today - timedelta(days=offset)
        iso = d.isoformat()
        cnt = daily_log.get(iso, 0)
        total_reviews += cnt
        if cnt > 0:
            active_days += 1
        if cnt > max_count:
            max_count = cnt

        if cnt == 0:
            level = 0
        elif cnt <= 4:
            level = 1
        elif cnt <= 14:
            level = 2
        elif cnt <= 29:
            level = 3
        else:
            level = 4

        cells.append(
            {
                "iso": iso,
                "date_label": f"{d.day} {_TR_MONTHS_SHORT[d.month]}",
                "count": cnt,
                "level": level,
                "weekday": d.weekday(),
                "is_today": offset == 0,
            }
        )

    return {
        "days": cells,
        "total_reviews": total_reviews,
        "active_days": active_days,
        "max_count": max_count,
    }


def compute_target_date_plan(
    target_date: date,
    target_cards: list[dict[str, Any]],
    progress_map: dict[str, dict[str, Any]] | None,
    today: date | None = None,
) -> dict[str, Any]:
    """Calculate recommended daily new cards needed to finish a target deck by `target_date`."""
    ref_today = today or _utc_now().date()
    days_left = (target_date - ref_today).days
    is_past = days_left <= 0
    eff_days = max(1, days_left)
    pmap = progress_map or {}

    total_cards = len(target_cards)
    unlearned_new = 0
    not_mastered = 0
    for c in target_cards:
        norm = normalize_card_progress(pmap.get(c.get("id")))
        if norm["status"] == "new":
            unlearned_new += 1
        if norm["status"] != "mastered":
            not_mastered += 1

    return {
        "target_date": target_date.isoformat(),
        "days_left": days_left,
        "is_past": is_past,
        "total_cards": total_cards,
        "unlearned_new": unlearned_new,
        "not_mastered": not_mastered,
        "recommended_daily_new": math.ceil(unlearned_new / eff_days) if unlearned_new > 0 else 0,
        "recommended_daily_total": math.ceil(not_mastered / eff_days) if not_mastered > 0 else 0,
    }
