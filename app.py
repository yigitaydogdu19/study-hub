"""Study Hub — Offline-first, babader-inspired Streamlit study application.

Core features:
- External, schema-versioned data/code separation (Oxford 3000/5000 + phrasal_verbs, persistent progress, isolated courses)
- Bilingual Turkish / English UI (switchable from top of sidebar)
- Multi-language vocabulary readiness (English active; German reserved)
- POS-independent custom decks across mixed levels, groups, and POS tags
- Click/Space flip flashcards, 1/2/3 keyboard ratings, SpeechSynthesis audio, one-click Review Queue & Quizlet TSV export
- Opt-in AI Assistant & AI Chat (Gemini + ChatGPT + Local Ollama) with silent offline fallback
"""

from __future__ import annotations

import copy
import html
import importlib
import random
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

try:
    import extra_streamlit_components as stx
except ImportError:
    stx = None

SESSION_DURATION_SECONDS = 30 * 60  # 30 dakika
_COOKIE_UID = "sh_user_id"
_COOKIE_EMAIL = "sh_email"
_COOKIE_EXP = "sh_expires_at"
_COOKIE_TOK = "sh_token"
_COOKIE_RTOK = "sh_refresh_token"

_WATCHED_MODULES: tuple[str, ...] = (
    "src.schemas",
    "src.i18n",
    "src.srs",
    "src.storage",
    "src.supabase_sync",
    "src.ai_assistant",
    "src.ui.theme",
    "src.ui.components",
)
def _reload_stale_submodules() -> None:
    """Prevent stale `src.*` module caches when Streamlit Cloud hot-reloads only app.py."""
    mtimes: dict[str, float] = getattr(sys, "_study_hub_mod_mtimes", {})
    setattr(sys, "_study_hub_mod_mtimes", mtimes)
    for mod_name in _WATCHED_MODULES:
        mod = sys.modules.get(mod_name)
        mod_file = getattr(mod, "__file__", None) if mod is not None else None
        if not mod_file:
            continue
        try:
            mtime = Path(mod_file).stat().st_mtime
        except OSError:
            continue
        if mtimes.get(mod_name) != mtime:
            importlib.reload(mod)
            mtimes[mod_name] = mtime


def _record_loaded_mtimes() -> None:
    mtimes: dict[str, float] = getattr(sys, "_study_hub_mod_mtimes", {})
    setattr(sys, "_study_hub_mod_mtimes", mtimes)
    for mod_name in _WATCHED_MODULES:
        mod = sys.modules.get(mod_name)
        mod_file = getattr(mod, "__file__", None) if mod is not None else None
        if mod_file and mod_name not in mtimes:
            try:
                mtimes[mod_name] = Path(mod_file).stat().st_mtime
            except OSError:
                pass


_reload_stale_submodules()

from src.ai_assistant import (
    AI_PROVIDERS,
    PROVIDER_LABELS,
    AIConfig,
    draft_course_candidates,
    draft_vocab_candidates,
    explain_or_practice_course_card,
    explain_vocab_card,
    generate_vocab_practice,
    probe_ollama,
    send_chat_message,
)
from src.i18n import group_label, nav_label, tr
from src.importer import (
    entries_to_csv_string,
    entries_to_json_string,
    export_course_to_quizlet_tsv,
    export_vocab_to_quizlet_tsv,
    parse_course_csv,
    parse_course_json,
    parse_deck_upload,
    parse_vocab_csv,
    parse_vocab_json,
    parse_vocab_lines,
    parse_vocab_tsv,
)
from src.scaffold import scaffold_course, scaffold_language
from src.schemas import (
    CEFR_LEVELS,
    COMMON_POS_TAGS,
    VOCAB_GROUPS,
)
from src.srs import (
    apply_daily_limits,
    build_activity_heatmap,
    build_cloze_prompt,
    build_quiz_question,
    check_cloze_answer,
    compute_study_analytics,
    compute_target_date_plan,
    count_study_buckets,
    diff_typed_answer,
    extract_card_details,
    highlight_term_html,
    normalize_card_progress,
    preview_sm2_intervals,
    status_label,
)
from src.storage import StudyHubStorage
from src.supabase_sync import (
    DEFAULT_RESET_REDIRECT_URL,
    SupabaseConfig,
    SupabaseSyncClient,
    is_valid_email,
    merge_card_progress_rows_into_state,
    supabase_row_to_state,
)
from src.ui.components import (
    mount_flashcard_interactions,
    render_activity_heatmap,
    render_analytics_panel,
    render_course_flashcard,
    render_due_counter_strip,
    render_hands_free_player,
    render_kpi_strip,
    render_page_header,
    render_session_progress_bar,
    render_speech_bar,
    render_vocab_flashcard,
)
from src.ui.theme import apply_theme

_record_loaded_mtimes()

BASE_DIR = Path(__file__).resolve().parent
NAV_PAGE_IDS: tuple[str, ...] = ("study", "library", "import_ai", "ai_chat", "courses")
STUDY_SCOPE_IDS: tuple[str, ...] = ("all_vocab", "filtered", "custom_deck", "review_queue", "leeches")


def _vocab_mtime_signature(storage: StudyHubStorage, lang_code: str) -> tuple[tuple[str, float], ...]:
    if not storage.vocab_dir.exists():
        return ()
    return tuple(
        (p.name, p.stat().st_mtime)
        for p in sorted(storage.vocab_dir.glob(f"{lang_code}_*.json"))
    )


@st.cache_data(ttl=3600, show_spinner=False)
def _load_vocab_cached(
    base_dir_str: str, lang_code: str, mtime_sig: tuple[tuple[str, float], ...]
) -> list[dict[str, Any]]:
    _ = mtime_sig
    return StudyHubStorage(base_dir_str).load_vocab_entries(lang_code)


@st.cache_data(ttl=3600, show_spinner=False)
def _get_sorted_terms_cached(
    base_dir_str: str, lang_code: str, mtime_sig: tuple[tuple[str, float], ...]
) -> list[str]:
    entries = _load_vocab_cached(base_dir_str, lang_code, mtime_sig)
    return sorted({e["term"] for e in entries if e.get("term")}, key=str.lower)


@st.cache_data(ttl=3600, show_spinner=False)
def _get_avail_pos_cached(
    base_dir_str: str, lang_code: str, mtime_sig: tuple[tuple[str, float], ...]
) -> list[str]:
    entries = _load_vocab_cached(base_dir_str, lang_code, mtime_sig)
    return sorted({e.get("pos", "unspecified") for e in entries})


@st.cache_data(ttl=600, show_spinner=False)
def _filter_vocab_static_cached(
    base_dir_str: str,
    lang_code: str,
    mtime_sig: tuple[tuple[str, float], ...],
    level_filter: str = "ALL",
    group_filter: str = "ALL",
    pos_filter: str = "ALL",
) -> list[dict[str, Any]]:
    entries = _load_vocab_cached(base_dir_str, lang_code, mtime_sig)
    if level_filter == "ALL" and group_filter == "ALL" and pos_filter == "ALL":
        return entries
    return [
        e
        for e in entries
        if (level_filter == "ALL" or e.get("level") == level_filter)
        and (group_filter == "ALL" or e.get("group") == group_filter)
        and (pos_filter == "ALL" or e.get("pos") == pos_filter)
    ]


def _init_session_defaults() -> None:
    defaults: dict[str, Any] = {
        "nav_page": "study",
        "study_mode": "all_vocab",
        "card_index": 0,
        "card_flipped": False,
        "shuffle_seed": None,
        "study_level": "ALL",
        "study_group": "ALL",
        "study_pos": "ALL",
        "lib_level": "ALL",
        "lib_group": "ALL",
        "lib_pos": "ALL",
        "lib_status": "ALL",
        "gemini_api_key": "",
        "openai_api_key": "",
        "ai_chat_history": [],
        "ollama_health": None,
        "card_ai_output": {},
        "import_staging_rows": [],
        "import_staging_errors": [],
        "import_staging_label": "",
        "ai_staging_rows": [],
        "ai_staging_target": "vocab",
        "ai_staging_course": "",
        "ai_staging_notice": "",
        "ai_staging_raw": "",
        "course_card_index": 0,
        "course_card_flipped": False,
        "course_queue_only": False,
        "course_ai_output": {},
        "supabase_session": None,
        "cloud_state": None,
        "supabase_sync_status": "",
        "sb_auth_mode": "login",
        "auth_ui_lang": "tr",
        "auth_flash_success": "",
        "recovery_access_token": "",
        "study_activity_mode": "flashcard",
        "undo_stack": [],
        "session_completed_count": 0,
        "session_requeue_ids": [],
        "typing_result": None,
        "typing_hint_shown": False,
        "quiz_state": {"score": 0, "answered": 0, "selected": None, "seed": 1},
        "quiz_direction": "en_to_tr",
        "cloze_result": None,
        "cloze_hint_shown": False,
        "_session_hydrated": False,
        "resume_notice": "",
        "card_appearance_seed": 1,
        "_pending_cookie_action": None,
        "_logged_out_this_run": False,
        "is_authenticated": False,
        "user_id": "",
        "user_email": "",
        "quiz_filter_sig": None,
        "quiz_card_ids": [],
        "quiz_pos": 0,
        "quiz_answered": False,
        "quiz_selected": None,
        "quiz_score_correct": 0,
        "quiz_score_total": 0,
        "quiz_current_card_id": None,
        "quiz_built_dir": "",
        "quiz_options": [],
        "quiz_correct_text": "",
        "quiz_prompt": "",
        "quiz_prompt_level": "",
        "quiz_prompt_pos": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    # Migrate any legacy string page/mode names cleanly
    legacy_nav = {
        "Study Workspace": "study",
        "Library & Decks": "library",
        "Import & AI Studio": "import_ai",
        "AI Sohbet": "ai_chat",
        "Course Modules": "courses",
    }
    if st.session_state["nav_page"] in legacy_nav:
        st.session_state["nav_page"] = legacy_nav[st.session_state["nav_page"]]
    if st.session_state["nav_page"] not in NAV_PAGE_IDS:
        st.session_state["nav_page"] = "study"
    if st.session_state["study_mode"] not in STUDY_SCOPE_IDS:
        st.session_state["study_mode"] = "all_vocab"


def _jump_to_review_queue() -> None:
    st.session_state["nav_page"] = "study"
    st.session_state["study_mode"] = "review_queue"
    st.session_state["card_index"] = 0
    st.session_state["card_flipped"] = False


def _jump_to_leeches() -> None:
    st.session_state["nav_page"] = "study"
    st.session_state["study_mode"] = "leeches"
    st.session_state["card_index"] = 0
    st.session_state["card_flipped"] = False


def get_cookie_manager() -> Any:
    """Create a per-run CookieManager safely (avoids cross-user cookie leakage on Streamlit Cloud)."""
    if stx is None:
        return None
    try:
        return stx.CookieManager(key="sh_cookie_mgr")
    except Exception:
        return None


def _read_auth_cookies(cm: Any) -> dict[str, str]:
    """Read 30-minute Study Hub auth cookies from `st.context.cookies` first, falling back to CookieManager."""
    keys = (_COOKIE_UID, _COOKIE_EMAIL, _COOKIE_EXP, _COOKIE_TOK, _COOKIE_RTOK)
    out: dict[str, str] = {k: "" for k in keys}
    try:
        ctx_cookies = getattr(st.context, "cookies", None)
        if ctx_cookies is not None:
            for k in keys:
                val = ctx_cookies.get(k)
                if val is not None:
                    out[k] = str(val).strip()
    except Exception:
        pass
    if cm is not None and (not out[_COOKIE_UID] or not out[_COOKIE_EXP]):
        try:
            all_ck = cm.get_all(key="sh_ck_get_all") or {}
            if isinstance(all_ck, dict):
                for k in keys:
                    if not out[k] and all_ck.get(k) is not None:
                        out[k] = str(all_ck.get(k)).strip()
        except Exception:
            pass
    return out


def save_login_cookie(
    cm: Any,
    user_id: str,
    email: str,
    access_token: str = "",
    refresh_token: str = "",
) -> None:
    """Persist 30-minute Supabase auth cookies (`max_age=1800`) and mark session authenticated."""
    expires_at = time.time() + SESSION_DURATION_SECONDS
    exp_dt = datetime.now() + timedelta(seconds=SESSION_DURATION_SECONDS)
    if cm is not None:
        try:
            cm.set(_COOKIE_UID, user_id, key="set_uid", max_age=SESSION_DURATION_SECONDS, expires_at=exp_dt, same_site="lax")
            cm.set(_COOKIE_EMAIL, email, key="set_email", max_age=SESSION_DURATION_SECONDS, expires_at=exp_dt, same_site="lax")
            cm.set(_COOKIE_EXP, str(expires_at), key="set_exp", max_age=SESSION_DURATION_SECONDS, expires_at=exp_dt, same_site="lax")
            if access_token:
                cm.set(_COOKIE_TOK, access_token, key="set_tok", max_age=SESSION_DURATION_SECONDS, expires_at=exp_dt, same_site="lax")
            if refresh_token:
                cm.set(_COOKIE_RTOK, refresh_token, key="set_rtok", max_age=SESSION_DURATION_SECONDS, expires_at=exp_dt, same_site="lax")
        except Exception:
            pass
    st.session_state["user_id"] = user_id
    st.session_state["user_email"] = email
    st.session_state["is_authenticated"] = True


def clear_login_cookie(cm: Any) -> None:
    """Delete all 30-minute auth cookies and clear in-memory authentication state."""
    if cm is not None:
        for k in (_COOKIE_UID, _COOKIE_EMAIL, _COOKIE_EXP, _COOKIE_TOK, _COOKIE_RTOK):
            try:
                cm.delete(k, key=f"del_{k}")
            except Exception:
                pass
    st.session_state["is_authenticated"] = False
    st.session_state["user_id"] = ""
    st.session_state["user_email"] = ""
    st.session_state["supabase_session"] = None
    st.session_state["cloud_state"] = None
    st.session_state["_session_hydrated"] = False


def _flush_pending_cookie_action(cm: Any) -> None:
    """Commit queued set/clear cookie operations cleanly without interrupting reruns."""
    action = st.session_state.get("_pending_cookie_action")
    if not action or cm is None:
        return
    kind = action[0]
    if kind == "set":
        _, uid, email, at, rt = action
        save_login_cookie(cm, uid, email, at, rt)
    elif kind == "clear":
        clear_login_cookie(cm)
    st.session_state["_pending_cookie_action"] = None


def restore_session_from_cookie(
    cm: Any,
    sb_client: SupabaseSyncClient,
    base_reader: StudyHubStorage,
    default_lang: str,
) -> bool:
    """Restore authenticated Supabase session from 30-minute cookie if still valid."""
    if st.session_state.get("supabase_session") is not None:
        st.session_state["is_authenticated"] = True
        return True
    if st.session_state.get("_logged_out_this_run"):
        return False

    cookies = _read_auth_cookies(cm)
    uid = cookies.get(_COOKIE_UID, "")
    email = cookies.get(_COOKIE_EMAIL, "")
    exp_str = cookies.get(_COOKIE_EXP, "")
    tok = cookies.get(_COOKIE_TOK, "")
    rtok = cookies.get(_COOKIE_RTOK, "")

    if not uid or not exp_str:
        return False

    try:
        is_valid_window = time.time() < float(exp_str)
    except ValueError:
        is_valid_window = False

    if not is_valid_window:
        st.session_state["_pending_cookie_action"] = ("clear",)
        st.session_state["_logged_out_this_run"] = True
        return False

    from src.supabase_sync import SupabaseSession as _SbSess

    session_obj: Any = None
    if sb_client.config.configured and (tok or rtok):
        restored = sb_client.set_session(tok, rtok)
        if restored.ok and restored.session:
            session_obj = restored.session
            if (restored.data or {}).get("refreshed"):
                st.session_state["_pending_cookie_action"] = (
                    "set",
                    session_obj.user_id,
                    session_obj.email,
                    session_obj.access_token,
                    session_obj.refresh_token,
                )
        else:
            # Valid cookie window fallback if server was transiently unreachable
            session_obj = _SbSess(uid, email, tok, rtok)
    else:
        session_obj = _SbSess(uid, email, tok, rtok)

    _hydrate_cloud_state_for_session(base_reader, sb_client, session_obj, default_lang, ui_lang="tr")
    st.session_state["user_id"] = session_obj.user_id
    st.session_state["user_email"] = session_obj.email
    st.session_state["is_authenticated"] = True
    return True


def _sync_cloud_async(
    sb_client: Any,
    session: Any,
    clean_state: dict[str, Any] | None = None,
    lang_code: str = "",
    card_id: str = "",
    record: dict[str, Any] | None = None,
) -> None:
    """Persist Supabase progress on a background daemon thread so quiz clicks never block."""
    if sb_client is None or session is None or not getattr(sb_client.config, "configured", False):
        return
    state_copy = copy.deepcopy(clean_state) if isinstance(clean_state, dict) else None
    rec_copy = copy.deepcopy(record) if isinstance(record, dict) else None

    def _worker() -> None:
        try:
            if state_copy is not None:
                sb_client.save_user_progress(session, state_copy)
            if lang_code and card_id and rec_copy is not None:
                sb_client.upsert_card_progress(session, f"vocab.{lang_code}", card_id, rec_copy)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def _hydrate_cloud_state_for_session(
    base_reader: StudyHubStorage,
    sb_client: SupabaseSyncClient,
    session: Any,
    default_lang: str,
    ui_lang: str = "tr",
    is_new_signup: bool = False,
) -> None:
    """Load `user_progress` and merge `user_card_progress` SM-2 rows into session_state."""
    fallback_template = base_reader.load_state(default_language=default_lang)
    st.session_state["supabase_session"] = session
    if is_new_signup:
        fresh_state = fallback_template
        fresh_state["preferences"]["ui_language"] = ui_lang
        st.session_state["cloud_state"] = fresh_state
        sb_client.save_user_progress(session, fresh_state)
        return

    load_res = sb_client.load_user_progress(session)
    if load_res.session:
        st.session_state["supabase_session"] = load_res.session
    if load_res.ok and load_res.data:
        hydrated = supabase_row_to_state(load_res.data, fallback_state=fallback_template)
        migrated, _, _ = base_reader.migrate_state(hydrated, default_language=default_lang)
        st.session_state["cloud_state"] = migrated
    else:
        fresh_state = fallback_template
        fresh_state["preferences"]["ui_language"] = ui_lang
        st.session_state["cloud_state"] = fresh_state
        sb_client.save_user_progress(st.session_state["supabase_session"], fresh_state)

    cp_res = sb_client.load_card_progress_rows(st.session_state["supabase_session"])
    if cp_res.session:
        st.session_state["supabase_session"] = cp_res.session
    if cp_res.ok and cp_res.data and cp_res.data.get("rows"):
        merge_card_progress_rows_into_state(st.session_state["cloud_state"], cp_res.data["rows"])


def _sync_card_progress_cloud(
    lang_code: str,
    card_id: str,
    record_or_none: dict[str, Any] | None,
) -> None:
    """Non-blocking sync of a single card's SM-2 record to `public.user_card_progress`."""
    sb_client = st.session_state.get("_active_sb_client")
    active_sess = st.session_state.get("supabase_session")
    if sb_client is None or active_sess is None or not getattr(sb_client.config, "configured", False):
        return
    ns_full = f"vocab.{lang_code}"
    if record_or_none is None:
        res = sb_client.delete_card_progress(active_sess, ns_full, card_id)
    else:
        res = sb_client.upsert_card_progress(active_sess, ns_full, card_id, record_or_none)
    if res.session:
        if res.session.access_token != active_sess.access_token:
            st.session_state["_pending_cookie_action"] = (
                "set",
                res.session.user_id,
                res.session.email,
                res.session.access_token,
                res.session.refresh_token,
            )
        st.session_state["supabase_session"] = res.session


def _record_card_rating_with_undo(
    storage: StudyHubStorage,
    state: dict[str, Any],
    lang_code: str,
    card_id: str,
    rating: str,
) -> dict[str, Any]:
    """Snapshot previous card state for Undo (Z), apply SM-2 rating, and sync Supabase."""
    import copy as _copy

    bucket = storage.ensure_namespace(state, "vocab", lang_code)
    prev_record = _copy.deepcopy(bucket["progress"].get(card_id))
    prev_queue = list(bucket.get("review_queue") or [])
    day_iso = datetime.now(timezone.utc).date().isoformat()
    daily_log = (state.get("study_stats") or {}).get("daily_log") or {}
    daily_bd = (state.get("study_stats") or {}).get("daily_breakdown") or {}
    prev_daily_count = int(daily_log.get(day_iso) or 0)
    prev_daily_breakdown = _copy.deepcopy(daily_bd.get(day_iso) or {"new": 0, "review": 0})
    prev_requeue = list(st.session_state.get("session_requeue_ids") or [])
    prev_completed = int(st.session_state.get("session_completed_count") or 0)
    prev_idx = int(st.session_state.get("card_index") or 0)

    stack: list[dict[str, Any]] = list(st.session_state.get("undo_stack") or [])
    stack.append(
        {
            "lang_code": lang_code,
            "card_id": card_id,
            "prev_record": prev_record,
            "prev_queue": prev_queue,
            "day_iso": day_iso,
            "prev_daily_count": prev_daily_count,
            "prev_daily_breakdown": prev_daily_breakdown,
            "prev_requeue": prev_requeue,
            "prev_completed": prev_completed,
            "prev_idx": prev_idx,
            "rating": rating,
        }
    )
    st.session_state["undo_stack"] = stack[-30:]

    new_record = storage.record_rating(state, "vocab", lang_code, card_id, rating)
    _sync_card_progress_cloud(lang_code, card_id, new_record)
    return new_record


def _undo_last_rating(
    storage: StudyHubStorage,
    state: dict[str, Any],
    lang_code: str,
) -> bool:
    """Undo the most recent SM-2 rating inside the active language namespace."""
    stack: list[dict[str, Any]] = list(st.session_state.get("undo_stack") or [])
    if not stack:
        return False
    snap = stack.pop()
    st.session_state["undo_stack"] = stack
    target_lang = str(snap.get("lang_code") or lang_code)
    storage.restore_card_snapshot(state, "vocab", target_lang, snap)
    _sync_card_progress_cloud(target_lang, str(snap["card_id"]), snap.get("prev_record"))
    st.session_state["session_requeue_ids"] = list(snap.get("prev_requeue") or [])
    st.session_state["session_completed_count"] = int(snap.get("prev_completed") or 0)
    st.session_state["card_index"] = int(snap.get("prev_idx") or 0)
    st.session_state["card_flipped"] = False
    return True


def _clear_study_filters() -> None:
    st.session_state["study_search"] = None
    st.session_state["study_level"] = "ALL"
    st.session_state["study_group"] = "ALL"
    st.session_state["study_pos"] = "ALL"
    st.session_state["card_index"] = 0
    st.session_state["card_flipped"] = False


def _clear_library_filters() -> None:
    st.session_state["lib_search"] = None
    st.session_state["lib_level"] = "ALL"
    st.session_state["lib_group"] = "ALL"
    st.session_state["lib_pos"] = "ALL"
    st.session_state["lib_status"] = "ALL"


def _filter_vocab_entries(
    entries: list[dict[str, Any]],
    search_query: str = "",
    level_filter: str = "ALL",
    group_filter: str = "ALL",
    pos_filter: str = "ALL",
    rating_filter: str = "ALL",
    progress_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    query = (search_query or "").strip().lower()
    progress_map = progress_map or {}
    filtered: list[dict[str, Any]] = []

    for entry in entries:
        if level_filter != "ALL" and entry.get("level") != level_filter:
            continue
        if group_filter != "ALL" and entry.get("group") != group_filter:
            continue
        if pos_filter != "ALL" and entry.get("pos") != pos_filter:
            continue

        rec = progress_map.get(entry["id"]) or {}
        norm_rec = normalize_card_progress(rec)
        card_rating = str(norm_rec.get("rating") or "new")
        card_status = str(norm_rec.get("status") or "new")
        if rating_filter != "ALL":
            if rating_filter == "new" and card_status != "new":
                continue
            if rating_filter == "learning" and card_status != "learning":
                continue
            if rating_filter == "reviewing" and card_status != "reviewing":
                continue
            if rating_filter == "mastered" and card_status != "mastered":
                continue
            if rating_filter == "leech" and not norm_rec.get("is_leech"):
                continue
            if rating_filter == "again_hard" and card_rating not in ("again", "hard"):
                continue
            if rating_filter == "good" and card_rating not in ("good", "easy"):
                continue

        if query:
            haystack = " ".join(
                [
                    str(entry.get("term") or ""),
                    str(entry.get("meaning") or ""),
                    str(entry.get("example") or ""),
                    str(entry.get("notes") or ""),
                    str(entry.get("pos") or ""),
                    " ".join(entry.get("tags") or []),
                ]
            ).lower()
            if query not in haystack:
                continue

        filtered.append(entry)
    return filtered


def _render_sidebar(
    storage: StudyHubStorage,
    state: dict[str, Any],
    languages: dict[str, dict[str, Any]],
    active_lang: str,
    review_queue_count: int,
    sb_client: SupabaseSyncClient,
    default_lang: str,
) -> tuple[str, str, AIConfig]:
    prefs = state["preferences"]
    ai_prefs = prefs["ai"]
    ui_lang = prefs.get("ui_language", "tr")
    if ui_lang not in ("tr", "en"):
        ui_lang = "tr"

    with st.sidebar:
        # 1) Top-of-sidebar Bilingual UI Selector (TR / EN)
        st.caption(tr(ui_lang, "ui_language"))
        lang_btn_cols = st.columns(2)
        with lang_btn_cols[0]:
            if st.button(
                "TR",
                key="btn_lang_tr",
                type="secondary",
                width="stretch",
                help="Türkçe arayüz",
            ):
                if ui_lang != "tr":
                    prefs["ui_language"] = "tr"
                    storage.save_state(state)
                    st.rerun()
        with lang_btn_cols[1]:
            if st.button(
                "EN",
                key="btn_lang_en",
                type="secondary",
                width="stretch",
                help="English interface",
            ):
                if ui_lang != "en":
                    prefs["ui_language"] = "en"
                    storage.save_state(state)
                    st.rerun()

        st.html(
            '<div class="sh-brand">'
            "<div>"
            '<div class="sh-brand-title">◈ Study Hub</div>'
            f'<div class="sh-brand-sub">{tr(ui_lang, "brand_sub")}</div>'
            "</div>"
            "</div>"
        )

        # Theme toggle (Dark / Light — custom high-contrast secondary buttons)
        current_theme = prefs.get("theme", "dark")
        st.caption(tr(ui_lang, "interface_theme"))
        theme_cols = st.columns(2)
        with theme_cols[0]:
            if st.button(
                tr(ui_lang, "dark_mode"),
                key="btn_theme_dark",
                type="secondary",
                width="stretch",
            ):
                if current_theme != "dark":
                    prefs["theme"] = "dark"
                    storage.save_state(state)
                    st.rerun()
        with theme_cols[1]:
            if st.button(
                tr(ui_lang, "light_mode"),
                key="btn_theme_light",
                type="secondary",
                width="stretch",
            ):
                if current_theme != "light":
                    prefs["theme"] = "light"
                    storage.save_state(state)
                    st.rerun()

        # Vocabulary Language switcher (data/deck layer switch without UI rewrite)
        lang_codes = list(languages.keys())
        if active_lang not in lang_codes:
            active_lang = lang_codes[0]

        def _format_lang(code: str) -> str:
            meta = languages[code]
            status_tag = "" if meta.get("status") == "active" else tr(ui_lang, "reserved_tag")
            return f"{meta['name']} ({code}){status_tag}"

        selected_lang = st.selectbox(
            tr(ui_lang, "vocab_language"),
            options=lang_codes,
            index=lang_codes.index(active_lang),
            format_func=_format_lang,
            placeholder="Seçin..." if ui_lang == "tr" else "Choose an option",
        )
        if selected_lang != active_lang:
            prefs["active_language"] = selected_lang
            storage.save_state(state)
            st.session_state["card_index"] = 0
            st.session_state["card_flipped"] = False
            st.session_state["shuffle_seed"] = None
            st.session_state["study_search"] = None
            st.session_state["lib_search"] = None
            st.rerun()

        st.markdown("---")

        # Primary navigation
        st.radio(
            "Workspace",
            options=list(NAV_PAGE_IDS),
            format_func=lambda pid: nav_label(ui_lang, pid),
            key="nav_page",
            label_visibility="collapsed",
        )

        st.button(
            tr(ui_lang, "review_queue_btn", n=review_queue_count),
            width="stretch",
            on_click=_jump_to_review_queue,
            help=tr(ui_lang, "review_queue_help"),
        )

        st.markdown("---")

        # Strictly Opt-In AI Settings (Gemini + ChatGPT + Local Ollama)
        with st.expander(tr(ui_lang, "ai_expander"), expanded=False):
            current_provider = str(ai_prefs.get("provider") or "ollama").strip().lower()
            if current_provider not in AI_PROVIDERS:
                current_provider = "ollama"

            ai_enabled = st.toggle(
                tr(ui_lang, "ai_enable"),
                value=bool(ai_prefs.get("enabled", False)),
                help=tr(ui_lang, "ai_enable_help"),
            )

            quick_sw = st.columns(2)
            with quick_sw[0]:
                if st.button(
                    "✦ Gemini",
                    key="sb_quick_gemini",
                    type="primary" if current_provider == "gemini" else "secondary",
                    width="stretch",
                ):
                    ai_prefs["provider"] = "gemini"
                    storage.save_state(state)
                    st.rerun()
            with quick_sw[1]:
                if st.button(
                    "◈ ChatGPT",
                    key="sb_quick_chatgpt",
                    type="primary" if current_provider == "chatgpt" else "secondary",
                    width="stretch",
                ):
                    ai_prefs["provider"] = "chatgpt"
                    storage.save_state(state)
                    st.rerun()

            provider_choice = st.selectbox(
                tr(ui_lang, "primary_provider"),
                options=list(AI_PROVIDERS),
                index=AI_PROVIDERS.index(current_provider),
                format_func=lambda p: PROVIDER_LABELS[p],
            )

            st.caption("Gemini (Google AI Studio)")
            gemini_model = st.text_input(
                "Gemini Model",
                value=str(ai_prefs.get("gemini_model", "gemini-2.5-flash")),
                placeholder="gemini-2.5-flash",
            )
            st.text_input(
                "Gemini API Key",
                type="password",
                key="gemini_api_key",
                placeholder="AIza...",
                help="Never saved to state.json. Can also use GEMINI_API_KEY env var.",
            )

            st.caption("ChatGPT (OpenAI)")
            openai_model = st.text_input(
                "ChatGPT Model",
                value=str(ai_prefs.get("openai_model", "gpt-4o-mini")),
                placeholder="gpt-4o-mini",
            )
            st.text_input(
                "OpenAI API Key",
                type="password",
                key="openai_api_key",
                placeholder="sk-...",
                help="Never saved to state.json. Can also use OPENAI_API_KEY env var.",
            )
            openai_base = st.text_input(
                "OpenAI Base URL",
                value=str(ai_prefs.get("openai_base_url", "https://api.openai.com/v1")),
                placeholder="https://api.openai.com/v1",
            )

            st.caption("Local Ollama")
            ollama_url = st.text_input(
                "Ollama Base URL",
                value=str(ai_prefs.get("ollama_base_url", "http://localhost:11434")),
                placeholder="http://localhost:11434",
            )
            ollama_model = st.text_input(
                "Ollama Model",
                value=str(ai_prefs.get("ollama_model", "llama3.1:8b")),
                placeholder="llama3.1:8b",
            )
            timeout_s = st.slider(
                "Timeout (s)",
                min_value=3,
                max_value=60,
                value=int(ai_prefs.get("timeout_seconds", 15)),
            )

            ai_changed = (
                ai_enabled != bool(ai_prefs.get("enabled", False))
                or provider_choice != str(ai_prefs.get("provider", "ollama"))
                or gemini_model.strip() != str(ai_prefs.get("gemini_model", "gemini-2.5-flash"))
                or openai_model.strip() != str(ai_prefs.get("openai_model", "gpt-4o-mini"))
                or openai_base.strip() != str(ai_prefs.get("openai_base_url", "https://api.openai.com/v1"))
                or ollama_url.strip() != str(ai_prefs.get("ollama_base_url", ""))
                or ollama_model.strip() != str(ai_prefs.get("ollama_model", ""))
                or int(timeout_s) != int(ai_prefs.get("timeout_seconds", 15))
            )
            if ai_changed:
                ai_prefs.update(
                    {
                        "enabled": ai_enabled,
                        "provider": provider_choice,
                        "gemini_model": gemini_model.strip() or "gemini-2.5-flash",
                        "openai_model": openai_model.strip() or "gpt-4o-mini",
                        "openai_base_url": openai_base.strip() or "https://api.openai.com/v1",
                        "ollama_base_url": ollama_url.strip() or "http://localhost:11434",
                        "ollama_model": ollama_model.strip() or "llama3.1:8b",
                        "timeout_seconds": int(timeout_s),
                    }
                )
                storage.save_state(state)

            if st.button(tr(ui_lang, "check_ollama"), width="stretch"):
                st.session_state["ollama_health"] = probe_ollama(
                    ai_prefs["ollama_base_url"], timeout_seconds=min(4, int(ai_prefs["timeout_seconds"]))
                )

            health = st.session_state.get("ollama_health")
            if health is not None:
                if health.reachable:
                    st.success(health.message)
                    if health.models:
                        st.caption("Local models: " + ", ".join(health.models[:6]))
                else:
                    st.caption(f"● {health.message}")
            else:
                st.caption(tr(ui_lang, "active_provider_caption", label=PROVIDER_LABELS[provider_choice]))

        # Minimal Account panel (background auto-sync is automatic; show only email + Sign Out)
        sb_session = st.session_state.get("supabase_session")
        if sb_session is not None:
            st.markdown("---")
            st.caption(tr(ui_lang, "cloud_expander"))
            safe_email = html.escape(str(sb_session.email or ""))
            st.html(f'<div class="sh-account-email" title="{safe_email}">{safe_email}</div>')
            if st.button(tr(ui_lang, "cloud_sign_out"), key="btn_sb_sign_out", width="stretch"):
                sb_client.sign_out(sb_session)
                st.session_state["supabase_session"] = None
                st.session_state["cloud_state"] = None
                st.session_state["is_authenticated"] = False
                st.session_state["user_id"] = ""
                st.session_state["user_email"] = ""
                st.session_state["supabase_sync_status"] = ""
                st.session_state["_session_hydrated"] = False
                st.session_state["_logged_out_this_run"] = True
                st.session_state["_pending_cookie_action"] = ("clear",)
                st.rerun()

    def _safe_secret(name: str) -> str:
        try:
            return str(st.secrets.get(name, "") or "")
        except Exception:
            return ""

    ai_config = AIConfig.from_preferences(
        ai_prefs=state["preferences"]["ai"],
        gemini_api_key=st.session_state.get("gemini_api_key") or _safe_secret("GEMINI_API_KEY"),
        openai_api_key=st.session_state.get("openai_api_key") or _safe_secret("OPENAI_API_KEY"),
    )
    return ui_lang, selected_lang, ai_config


# ----------------------------------------------------------------------
# Page 1: Study Workspace
# ----------------------------------------------------------------------


def _render_empty_language_activation(
    storage: StudyHubStorage, lang_code: str, lang_meta: dict[str, Any], ui_lang: str
) -> None:
    title_txt = (
        f"{lang_meta['name']} ({lang_code}) Paketi Henüz Boş"
        if ui_lang == "tr"
        else f"{lang_meta['name']} ({lang_code}) Pack Not Yet Populated"
    )
    body_txt = (
        "Bu dil ad alanı İngilizce ilerlemenizden tamamen izoledir. Seed dosyasını hemen başlatabilir veya "
        "<strong>İçe Aktar ve AI Stüdyo</strong> sekmesinden CSV/JSON/satır içe aktarabilirsiniz."
        if ui_lang == "tr"
        else "This language namespace is ready and completely isolated from your English progress. "
        "You can initialize its seed file now or import CSV/JSON/line entries in "
        "<strong>Import &amp; AI Studio</strong>."
    )
    st.html(
        '<div class="sh-panel">'
        f'<h3 style="margin-top:0;">{title_txt}</h3>'
        f'<p style="color:var(--sh-muted);margin-bottom:0.65rem;">{body_txt}</p>'
        "</div>"
    )
    st.code(
        f'python -m src.scaffold language {lang_code} --name "{lang_meta["name"]}" '
        f'--native-name "{lang_meta["native_name"]}" --locale "{lang_meta["speech_locale"]}"',
        language="bash",
    )
    btn_txt = (
        f"Boş data/vocab/{lang_code}_seed.json Oluştur"
        if ui_lang == "tr"
        else f"Initialize Empty data/vocab/{lang_code}_seed.json"
    )
    if st.button(btn_txt, type="primary"):
        scaffold_language(
            base_dir=BASE_DIR,
            code=lang_code,
            name=lang_meta["name"],
            native_name=lang_meta["native_name"],
            speech_locale=lang_meta["speech_locale"],
        )
        st.success(f"data/vocab/{lang_code}_seed.json created.")
        st.rerun()


def _render_cloze_drills(
    cloze_items: list[dict[str, str]],
    ui_lang: str,
    key_prefix: str,
) -> None:
    """Render interactive Cloze drills with hidden answers by default (type-to-check + reveal toggle)."""
    for idx_c, item in enumerate(cloze_items):
        if idx_c > 0:
            st.markdown("---")
        st.markdown(f"**{item['title']}**")
        st.markdown(f"> {item['prompt']}")
        st.markdown(f"- **{tr(ui_lang, 'cloze_hint')}:** {item['hint']}")

        item_key = f"{key_prefix}_{idx_c}_{item.get('card_id', idx_c)}"
        guess = st.text_input(
            tr(ui_lang, "cloze_input_label"),
            placeholder=tr(ui_lang, "cloze_input_ph"),
            key=f"cloze_guess_{item_key}",
        )
        expected = item.get("answer", "").strip()
        if guess.strip():
            if guess.strip().lower() == expected.lower():
                st.success(f"{tr(ui_lang, 'cloze_correct')} `{expected}`")
            else:
                st.warning(tr(ui_lang, "cloze_wrong"))

        reveal = st.toggle(
            tr(ui_lang, "cloze_show_answer"),
            value=False,
            key=f"cloze_reveal_{item_key}",
        )
        if reveal:
            st.info(f"**{tr(ui_lang, 'cloze_answer')}:** `{expected}`")
            if item.get("example"):
                st.caption(item["example"])


def _persist_resume_checkpoint(
    storage: StudyHubStorage,
    state: dict[str, Any],
    lang_code: str,
    study_mode: str,
    activity_mode: str,
    card_index: int,
    card_id: str,
    completed_count: int,
    total_count: int,
) -> None:
    """Save today's study checkpoint so page refreshes or disconnects resume cleanly."""
    storage.save_active_session(
        state,
        {
            "date": datetime.now(timezone.utc).date().isoformat(),
            "lang_code": lang_code,
            "study_mode": study_mode,
            "activity_mode": activity_mode,
            "card_index": int(card_index),
            "card_id": str(card_id or ""),
            "completed_count": int(completed_count),
            "total_count": int(total_count),
            "requeue_ids": list(st.session_state.get("session_requeue_ids") or [])[:50],
        },
    )


# ----------------------------------------------------------------------
# Quick Quiz (@st.fragment + Fixed Question State + Non-Blocking Callbacks)
# ----------------------------------------------------------------------


def _init_or_reset_quiz(pool_cards: list[dict[str, Any]], filter_signature: str) -> None:
    """Initialize or reset the frozen quiz card order ONLY when the filter signature changes."""
    if st.session_state.get("quiz_filter_sig") != filter_signature:
        card_ids = [c["id"] for c in pool_cards if c.get("id")]
        random.shuffle(card_ids)
        st.session_state["quiz_filter_sig"] = filter_signature
        st.session_state["quiz_card_ids"] = card_ids
        st.session_state["quiz_pos"] = 0
        st.session_state["quiz_answered"] = False
        st.session_state["quiz_selected"] = None
        st.session_state["quiz_score_correct"] = 0
        st.session_state["quiz_score_total"] = 0
        st.session_state["quiz_current_card_id"] = None
        st.session_state["quiz_built_dir"] = ""
        st.session_state["quiz_options"] = []
        st.session_state["quiz_correct_text"] = ""
        st.session_state["quiz_prompt"] = ""
        st.session_state["quiz_prompt_level"] = ""
        st.session_state["quiz_prompt_pos"] = ""


def _build_quiz_options_once(
    current_card: dict[str, Any],
    primary_pool: list[dict[str, Any]],
    all_entries: list[dict[str, Any]],
    direction: str,
) -> None:
    """Generate and freeze the 4 options once per active card (never regenerate on option click)."""
    card_id = current_card["id"]
    if (
        st.session_state.get("quiz_current_card_id") == card_id
        and st.session_state.get("quiz_built_dir") == direction
        and st.session_state.get("quiz_options")
    ):
        return
    q_data = build_quiz_question(
        card=current_card,
        primary_pool=primary_pool,
        fallback_pool=all_entries,
        direction=direction,
        seed=random.randint(1, 999_999),
    )
    st.session_state["quiz_current_card_id"] = card_id
    st.session_state["quiz_built_dir"] = direction
    st.session_state["quiz_options"] = list(q_data["options"])
    st.session_state["quiz_correct_text"] = str(q_data["correct_text"])
    st.session_state["quiz_prompt"] = str(q_data["prompt"])
    st.session_state["quiz_prompt_level"] = str(q_data["level"])
    st.session_state["quiz_prompt_pos"] = str(q_data["pos"])


def _select_quiz_answer_cb(
    chosen_option: str,
    storage: StudyHubStorage,
    state: dict[str, Any],
    lang_code: str,
    card_id: str,
) -> None:
    """Record the user's choice WITHOUT advancing the question or mutating the option list."""
    if st.session_state.get("quiz_answered"):
        return
    st.session_state["quiz_answered"] = True
    st.session_state["quiz_selected"] = chosen_option
    st.session_state["quiz_score_total"] = int(st.session_state.get("quiz_score_total") or 0) + 1
    is_right = chosen_option == st.session_state.get("quiz_correct_text")
    if is_right:
        st.session_state["quiz_score_correct"] = int(st.session_state.get("quiz_score_correct") or 0) + 1
        st.session_state["session_completed_count"] = int(st.session_state.get("session_completed_count") or 0) + 1

    # Update local in-memory state immediately, then sync Supabase asynchronously (non-blocking)
    from src.srs import compute_sm2, normalize_card_progress

    bucket = storage.ensure_namespace(state, "vocab", lang_code)
    prev = bucket["progress"].get(card_id)
    was_new = normalize_card_progress(prev)["status"] == "new"
    new_rec = compute_sm2(prev, "good" if is_right else "again")
    bucket["progress"][card_id] = new_rec
    rq = bucket.setdefault("review_queue", [])
    if is_right:
        rq[:] = [cid for cid in rq if cid != card_id]
    elif card_id not in rq:
        rq.append(card_id)
    storage._bump_daily_log(state, delta=1, kind="new" if was_new else "review")
    st.session_state["cloud_state"] = state
    _sync_cloud_async(
        st.session_state.get("_active_sb_client"),
        st.session_state.get("supabase_session"),
        clean_state=state,
        lang_code=lang_code,
        card_id=card_id,
        record=new_rec,
    )


def _next_quiz_question_cb() -> None:
    """Advance to the next question ONLY when 'Sonraki Soru →' is clicked."""
    st.session_state["quiz_pos"] = int(st.session_state.get("quiz_pos") or 0) + 1
    st.session_state["quiz_answered"] = False
    st.session_state["quiz_selected"] = None
    st.session_state["quiz_current_card_id"] = None
    st.session_state["quiz_options"] = []
    st.session_state["card_appearance_seed"] = int(st.session_state.get("card_appearance_seed") or 1) + 1


def _reset_quiz_cb() -> None:
    """Reset the active quiz so a fresh shuffled order is generated."""
    st.session_state["quiz_filter_sig"] = None
    st.session_state["quiz_answered"] = False
    st.session_state["quiz_selected"] = None
    st.session_state["quiz_current_card_id"] = None
    st.session_state["quiz_options"] = []


@st.fragment
def _render_quick_quiz_fragment(
    pool_cards: list[dict[str, Any]],
    entries_by_id: dict[str, dict[str, Any]],
    all_entries: list[dict[str, Any]],
    filter_base_sig: str,
    storage: StudyHubStorage,
    state: dict[str, Any],
    lang_code: str,
    speech_locale: str,
    speech_rate_val: float,
) -> None:
    """Isolated instant-response Quick Quiz fragment with pinned active card & options."""
    if not pool_cards:
        st.warning("Bu filtreye uygun kelime bulunamadı.")
        return

    q_top = st.columns([2.2, 1.1, 1.1], gap="small")
    with q_top[0]:
        q_dir = st.radio(
            "Soru Yönü",
            options=["en_to_tr", "tr_to_en"],
            format_func=lambda k: "İngilizce → Türkçe" if k == "en_to_tr" else "Türkçe → İngilizce",
            horizontal=True,
            key="quiz_direction",
            label_visibility="collapsed",
        )
    full_sig = f"{filter_base_sig}|{q_dir}"
    _init_or_reset_quiz(pool_cards, full_sig)

    score_ok = int(st.session_state.get("quiz_score_correct") or 0)
    score_tot = int(st.session_state.get("quiz_score_total") or 0)
    with q_top[1]:
        st.html(
            f'<div class="sh-pill sh-pill-accent" style="width:100%;justify-content:center;padding:0.42rem;">'
            f"Skor: {score_ok} / {score_tot}</div>"
        )
    with q_top[2]:
        st.button("Skoru Sıfırla", key="btn_quiz_reset", width="stretch", on_click=_reset_quiz_cb)

    card_ids: list[str] = list(st.session_state.get("quiz_card_ids") or [])
    pos = int(st.session_state.get("quiz_pos") or 0)

    if pos >= len(card_ids):
        st.success(f"🎉 Test tamamlandı! Skor: {score_ok} / {score_tot}")
        st.button("Yeniden Başlat", type="primary", width="stretch", key="btn_quiz_restart", on_click=_reset_quiz_cb)
        return

    active_id = card_ids[pos]
    current_card = entries_by_id.get(active_id)
    if current_card is None:
        _next_quiz_question_cb()
        st.rerun(scope="fragment")
        return

    _build_quiz_options_once(current_card, pool_cards, all_entries, q_dir)

    answered = bool(st.session_state.get("quiz_answered"))
    selected = st.session_state.get("quiz_selected")
    options: list[str] = list(st.session_state.get("quiz_options") or [])
    correct_text = str(st.session_state.get("quiz_correct_text") or "")
    prompt_text = str(st.session_state.get("quiz_prompt") or "")
    prompt_level = str(st.session_state.get("quiz_prompt_level") or "")
    prompt_pos = str(st.session_state.get("quiz_prompt_pos") or "")

    st.html(
        '<div class="sh-panel">'
        '<div class="sh-card-top">'
        '<div class="sh-pill-row">'
        f'<span class="sh-pill sh-pill-accent">{html.escape(prompt_level)}</span>'
        f'<span class="sh-pill">Tür: {html.escape(prompt_pos)}</span>'
        "</div>"
        f'<div class="sh-counter">Soru {pos + 1} / {len(card_ids)}</div>'
        "</div>"
        f'<div class="sh-term" style="font-size:1.6rem;text-align:center;margin:0.55rem 0;">{html.escape(prompt_text)}</div>'
        "</div>"
    )

    letters = ("A", "B", "C", "D")
    col_left, col_right = st.columns(2, gap="small")
    cols = (col_left, col_right, col_left, col_right)

    for o_idx, opt_txt in enumerate(options):
        prefix = ""
        if answered:
            if opt_txt == correct_text:
                prefix = "✓ "
            elif opt_txt == selected and opt_txt != correct_text:
                prefix = "✗ "
        with cols[o_idx]:
            st.button(
                f"{prefix}{letters[o_idx]}) {opt_txt}",
                key=f"quiz_opt_{active_id}_{o_idx}",
                width="stretch",
                disabled=answered,
                on_click=_select_quiz_answer_cb,
                args=(opt_txt, storage, state, lang_code, active_id),
            )

    if answered:
        if selected == correct_text:
            st.success(f"✓ Doğru cevap! ({correct_text})")
        else:
            st.error(f"✗ Yanlış! Doğru cevap: {correct_text}")

        appearance_seed = int(st.session_state.get("card_appearance_seed") or 1)
        details = extract_card_details(current_card, seed=appearance_seed)
        if details["examples"]:
            st.html(
                f'<div class="sh-example-box">{highlight_term_html(details["examples"][0], str(current_card.get("term") or ""))}</div>'
            )
        st.button(
            "Sonraki Soru →",
            type="primary",
            key="btn_quiz_next",
            width="stretch",
            on_click=_next_quiz_question_cb,
        )

    mount_flashcard_interactions(
        term=str(current_card.get("term") or ""),
        speech_locale=speech_locale,
        speech_rate=speech_rate_val,
        enable_shortcuts=False,
    )


def _render_study_workspace(
    storage: StudyHubStorage,
    state: dict[str, Any],
    ui_lang: str,
    lang_code: str,
    lang_meta: dict[str, Any],
    entries: list[dict[str, Any]],
    ai_config: AIConfig,
) -> None:
    bucket = storage.ensure_namespace(state, "vocab", lang_code)
    progress_map: dict[str, dict[str, Any]] = bucket["progress"]
    decks: dict[str, dict[str, Any]] = bucket["decks"]
    valid_ids = {e["id"] for e in entries}
    review_queue_ids = storage.get_review_queue_ids(state, "vocab", lang_code, valid_card_ids=valid_ids)
    leech_ids = storage.get_leech_ids(state, "vocab", lang_code, valid_card_ids=valid_ids)
    buckets = count_study_buckets(entries, progress_map)
    analytics = compute_study_analytics(entries, progress_map, state.get("study_stats"))

    scope_labels = {
        "all_vocab": tr(ui_lang, "scope_all_vocab"),
        "filtered": tr(ui_lang, "scope_filtered"),
        "custom_deck": tr(ui_lang, "scope_custom_deck"),
        "review_queue": tr(ui_lang, "scope_review_queue"),
        "leeches": tr(ui_lang, "scope_leeches"),
    }

    render_page_header(
        title=tr(ui_lang, "study_title", lang=lang_meta["name"]),
        subtitle=tr(ui_lang, "study_subtitle"),
        right_badge=f"vocab.{lang_code} · {len(entries)}",
    )

    if not entries:
        _render_empty_language_activation(storage, lang_code, lang_meta, ui_lang)
        return

    entries_by_id = {e["id"]: e for e in entries}
    mtime_sig = _vocab_mtime_signature(storage, lang_code)
    all_terms = _get_sorted_terms_cached(str(BASE_DIR), lang_code, mtime_sig)
    search_ph = "Kelime yazın..." if ui_lang == "tr" else "Type a word..."
    sel_level = "ALL"
    sel_group = "ALL"
    sel_pos = "ALL"
    selected_deck_id = ""

    # Balanced 3-column top control & search bar:
    # Col 1 (left): Study Scope + Audio Speed | Col 2 (mid): Shuffle + Queue | Col 3 (right): Autocomplete Search
    ctrl_cols = st.columns([1.4, 0.9, 1.7], gap="small")
    with ctrl_cols[0]:
        study_mode = st.selectbox(
            tr(ui_lang, "study_scope"),
            options=list(STUDY_SCOPE_IDS),
            format_func=lambda sid: scope_labels[sid],
            placeholder="Seçin..." if ui_lang == "tr" else "Choose an option",
            key="study_mode",
        )
        current_rate = float(state["preferences"].get("speech_rate", 1.0))
        speed_opts = [0.75, 1.0, 1.25]
        snapped_rate = min(speed_opts, key=lambda x: abs(x - current_rate))
        speech_rate = st.select_slider(
            tr(ui_lang, "audio_speed"),
            options=speed_opts,
            value=snapped_rate,
            format_func=lambda v: f"{v:.2f}×".replace(".00×", ".0×"),
            key="study_speed_slider",
        )
        if abs(speech_rate - current_rate) > 1e-6:
            state["preferences"]["speech_rate"] = float(speech_rate)
            storage.save_state(state)

    with ctrl_cols[1]:
        st.html('<div class="sh-col-spacer" aria-hidden="true">&nbsp;</div>')
        if st.button(tr(ui_lang, "shuffle_btn"), width="stretch", key="btn_shuffle_study"):
            st.session_state["shuffle_seed"] = random.randint(1, 999_999)
            st.session_state["card_index"] = 0
            st.session_state["card_flipped"] = False
            st.rerun()
        st.button(
            tr(ui_lang, "queue_short_btn", n=len(review_queue_ids)),
            width="stretch",
            key="btn_queue_study",
            on_click=_jump_to_review_queue,
        )

    with ctrl_cols[2]:
        selected_term = st.selectbox(
            tr(ui_lang, "search_offline"),
            options=all_terms,
            index=None,
            placeholder=search_ph,
            key="study_search",
        )
        if selected_term:
            matched_entries = [e for e in entries if e["term"] == selected_term]
            if decks and matched_entries:
                qc_cols = st.columns([1.45, 0.95], gap="small")
                with qc_cols[0]:
                    quick_deck_id = st.selectbox(
                        "Hedef Deste",
                        options=list(decks.keys()),
                        format_func=lambda did: decks[did]["name"],
                        label_visibility="collapsed",
                        key="quick_search_deck_pick",
                    )
                with qc_cols[1]:
                    if st.button(tr(ui_lang, "add_selected_to_deck_btn"), key="btn_quick_add_searched", width="stretch"):
                        added = storage.add_cards_to_deck(
                            state, "vocab", lang_code, quick_deck_id, [e["id"] for e in matched_entries]
                        )
                        if added:
                            st.success(f"'{selected_term}' desteye eklendi.")
                        else:
                            st.info(f"'{selected_term}' zaten bu destede.")
            else:
                st.caption(f"Seçili kelime: **{selected_term}**")

    # Resume-from-where-you-left-off notice
    resume_msg = str(st.session_state.get("resume_notice") or "").strip()
    if resume_msg:
        res_cols = st.columns([4.2, 0.8], gap="small")
        with res_cols[0]:
            st.html(f'<div class="sh-resume-banner"><span>↻ {html.escape(resume_msg)}</span></div>')
        with res_cols[1]:
            if st.button("Kapat", key="btn_dismiss_resume", width="stretch"):
                st.session_state["resume_notice"] = ""
                st.rerun()

    # Compact Direction (EN↔TR) & Autoplay quick-toggle row
    prefs = state["preferences"]
    cur_dir = str(prefs.get("study_direction") or "en_to_tr")
    cur_autoplay = bool(prefs.get("autoplay_audio", False))
    qs_cols = st.columns([1.35, 1.55, 1.1], gap="small")
    with qs_cols[0]:
        rev_on = st.toggle(
            tr(ui_lang, "reverse_toggle_label"),
            value=(cur_dir == "tr_to_en"),
            key="toggle_reverse_dir",
        )
        new_dir = "tr_to_en" if rev_on else "en_to_tr"
        if new_dir != cur_dir:
            prefs["study_direction"] = new_dir
            st.session_state["card_flipped"] = False
            storage.save_state(state)
            st.rerun()
    with qs_cols[1]:
        ap_on = st.toggle(
            tr(ui_lang, "autoplay_toggle_label"),
            value=cur_autoplay,
            key="toggle_autoplay_audio",
        )
        if ap_on != cur_autoplay:
            prefs["autoplay_audio"] = ap_on
            storage.save_state(state)
    with qs_cols[2]:
        dir_label = "TR → EN (Ters)" if cur_dir == "tr_to_en" else "EN → TR (Standart)"
        st.html(
            f'<div class="sh-pill sh-pill-accent" style="width:100%;justify-content:center;padding:0.32rem;">'
            f"{dir_label}</div>"
        )

    # 3 Daily SM-2 Counters (+ Leech quick trigger if any)
    render_due_counter_strip(buckets, ui_lang=ui_lang)
    if leech_ids and study_mode != "leeches":
        st.button(
            f"⚠ Zorlanılan Kelimelerle Tekrar Başlat ({len(leech_ids)})",
            key="btn_launch_leeches",
            type="secondary",
            width="stretch",
            on_click=_jump_to_leeches,
        )

    # Collapsible Motivation, Analytics, 90-Day Heatmap, Target Date Planner & Daily Limits Panel
    with st.expander(tr(ui_lang, "analytics_exp"), expanded=False):
        render_analytics_panel(analytics, ui_lang=ui_lang)
        render_activity_heatmap(build_activity_heatmap(state.get("study_stats"), days=90))

        lim_cols = st.columns([1.2, 1.1, 1.1, 1.2], gap="small")
        with lim_cols[0]:
            cur_goal = int((state.get("study_stats") or {}).get("daily_goal") or 30)
            new_goal = st.number_input(
                tr(ui_lang, "daily_goal_label"),
                min_value=5,
                max_value=200,
                step=5,
                value=cur_goal,
                key="study_daily_goal_input",
            )
            if int(new_goal) != cur_goal:
                state.setdefault("study_stats", {"daily_goal": 30, "daily_log": {}, "daily_breakdown": {}})["daily_goal"] = int(new_goal)
                storage.save_state(state)
                st.rerun()
        with lim_cols[1]:
            cur_new_lim = int(prefs.get("daily_new_limit", 20))
            new_lim_val = st.number_input(
                tr(ui_lang, "limit_new_label"),
                min_value=1,
                max_value=200,
                step=5,
                value=max(1, min(200, cur_new_lim)),
                key="input_daily_new_limit",
            )
            if int(new_lim_val) != cur_new_lim:
                prefs["daily_new_limit"] = int(new_lim_val)
                storage.save_state(state)
                st.rerun()
        with lim_cols[2]:
            cur_rev_lim = int(prefs.get("daily_review_limit", 100))
            rev_lim_val = st.number_input(
                tr(ui_lang, "limit_review_label"),
                min_value=5,
                max_value=500,
                step=10,
                value=max(5, min(500, cur_rev_lim)),
                key="input_daily_review_limit",
            )
            if int(rev_lim_val) != cur_rev_lim:
                prefs["daily_review_limit"] = int(rev_lim_val)
                storage.save_state(state)
                st.rerun()
        with lim_cols[3]:
            st.html('<div class="sh-col-spacer" aria-hidden="true">&nbsp;</div>')
            cur_enforce = bool(prefs.get("enforce_daily_limits", True))
            enf_val = st.toggle(
                "Limitleri Uygula",
                value=cur_enforce,
                key="toggle_enforce_limits",
                help=tr(ui_lang, "limit_enforce_label"),
            )
            if enf_val != cur_enforce:
                prefs["enforce_daily_limits"] = enf_val
                storage.save_state(state)
                st.rerun()

        # Target Date Planner
        st.markdown("##### 📅 Hedef Tarih Planlayıcı")
        plan_opts = ["all"] + [f"cefr:{lv}" for lv in CEFR_LEVELS] + [f"deck:{did}" for did in decks.keys()]

        def _fmt_plan_opt(k: str) -> str:
            if k == "all":
                return f"Tüm Kelimeler ({len(entries)})"
            if k.startswith("cefr:"):
                lv = k.split(":", 1)[1]
                return f"Seviye: {lv}"
            did = k.split(":", 1)[1]
            return f"Deste: {decks[did]['name']}"

        pl_cols = st.columns([1.6, 1.2, 1.2], gap="small")
        with pl_cols[0]:
            plan_target_key = st.selectbox(
                "Hedef Deste / Kapsam",
                options=plan_opts,
                format_func=_fmt_plan_opt,
                key="planner_target_scope",
            )
        with pl_cols[1]:
            default_end = datetime.now(timezone.utc).date() + timedelta(days=30)
            plan_end_date = st.date_input(
                "Bitiş Tarihi",
                value=default_end,
                min_value=datetime.now(timezone.utc).date(),
                key="planner_end_date",
            )
        if plan_target_key == "all":
            plan_cards = entries
        elif plan_target_key.startswith("cefr:"):
            lv_pick = plan_target_key.split(":", 1)[1]
            plan_cards = [e for e in entries if e.get("level") == lv_pick]
        else:
            d_pick = plan_target_key.split(":", 1)[1]
            d_ids = set((decks.get(d_pick) or {}).get("card_ids") or [])
            plan_cards = [e for e in entries if e["id"] in d_ids]

        plan_res = compute_target_date_plan(plan_end_date, plan_cards, progress_map)
        with pl_cols[2]:
            st.html('<div class="sh-col-spacer" aria-hidden="true">&nbsp;</div>')
            rec_new = int(plan_res["recommended_daily_new"])
            if st.button(
                f"Limiti {max(1, rec_new)} Yap",
                key="btn_apply_plan_limit",
                width="stretch",
                disabled=(rec_new <= 0),
                help="Önerilen günlük yeni kart sayısını limite uygular.",
            ):
                prefs["daily_new_limit"] = max(1, min(200, rec_new))
                prefs["enforce_daily_limits"] = True
                storage.save_state(state)
                st.success(f"Günlük yeni kart limiti {rec_new} olarak güncellendi.")
                st.rerun()

        st.html(
            '<div class="sh-plan-box">'
            '<div class="sh-plan-grid">'
            f'<div class="sh-plan-metric"><div class="k">Kalan Gün</div><div class="v">{max(0, plan_res["days_left"])}</div></div>'
            f'<div class="sh-plan-metric"><div class="k">Öğrenilmemiş Kart</div><div class="v">{plan_res["unlearned_new"]}</div></div>'
            f'<div class="sh-plan-metric"><div class="k">Günlük Önerilen Yeni</div><div class="v">{plan_res["recommended_daily_new"]} kart</div></div>'
            "</div>"
            "</div>"
        )

    session_cards: list[dict[str, Any]] = []
    export_slug = f"{lang_code}_study"

    if study_mode == "all_vocab":
        session_cards = [e for e in entries if e["term"] == selected_term] if selected_term else list(entries)
        export_slug = f"{lang_code}_all_vocabulary"
    elif study_mode == "review_queue":
        if selected_term:
            session_cards = [e for e in entries if e["term"] == selected_term]
        else:
            session_cards = [entries_by_id[cid] for cid in review_queue_ids if cid in entries_by_id]
        export_slug = f"{lang_code}_review_queue"
    elif study_mode == "leeches":
        if selected_term:
            session_cards = [e for e in entries if e["term"] == selected_term]
        else:
            session_cards = [entries_by_id[cid] for cid in leech_ids if cid in entries_by_id]
        export_slug = f"{lang_code}_leeches"
    elif study_mode == "custom_deck":
        if not decks:
            st.info(tr(ui_lang, "no_custom_decks_info"))
            session_cards = [e for e in entries if e["term"] == selected_term] if selected_term else []
        else:
            deck_ids = list(decks.keys())
            selected_deck_id = st.selectbox(
                tr(ui_lang, "select_custom_deck"),
                options=deck_ids,
                format_func=lambda did: f"{decks[did]['name']} ({len(decks[did].get('card_ids') or [])})",
            )
            deck = decks[selected_deck_id]
            if selected_term:
                session_cards = [e for e in entries if e["term"] == selected_term]
            else:
                session_cards = [entries_by_id[cid] for cid in (deck.get("card_ids") or []) if cid in entries_by_id]
            export_slug = f"{lang_code}_{selected_deck_id}"
    else:
        avail_pos = _get_avail_pos_cached(str(BASE_DIR), lang_code, mtime_sig)
        f_cols = st.columns([1.15, 1.55, 1.3, 1.6], gap="small")
        with f_cols[0]:
            sel_level = st.selectbox(
                tr(ui_lang, "cefr_level"),
                options=["ALL"] + list(CEFR_LEVELS),
                format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else v,
                key="study_level",
            )
        with f_cols[1]:
            sel_group = st.selectbox(
                tr(ui_lang, "sub_group"),
                options=["ALL"] + list(VOCAB_GROUPS),
                format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else group_label(ui_lang, v),
                key="study_group",
            )
        with f_cols[2]:
            sel_pos = st.selectbox(
                tr(ui_lang, "pos_meta"),
                options=["ALL"] + avail_pos,
                format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else v,
                key="study_pos",
            )
        with f_cols[3]:
            st.html('<div class="sh-col-spacer" aria-hidden="true">&nbsp;</div>')
            st.button(
                tr(ui_lang, "clear_filters_btn"),
                key="btn_clear_study_filters",
                width="stretch",
                on_click=_clear_study_filters,
            )

        if selected_term:
            session_cards = [e for e in entries if e["term"] == selected_term]
        else:
            session_cards = _filter_vocab_static_cached(
                str(BASE_DIR), lang_code, mtime_sig, sel_level, sel_group, sel_pos
            )

    current_study_term = st.session_state.get("study_search")
    if current_study_term != st.session_state.get("_last_study_term"):
        st.session_state["_last_study_term"] = current_study_term
        st.session_state["card_index"] = 0
        st.session_state["card_flipped"] = False
        st.session_state["typing_result"] = None
        st.session_state["typing_hint_shown"] = False

    if st.session_state.get("shuffle_seed") is not None and len(session_cards) > 1:
        rng = random.Random(st.session_state["shuffle_seed"])
        session_cards = list(session_cards)
        rng.shuffle(session_cards)

    # Daily card limits (yığılma önleyici) — skipped only when user searched a specific word
    enforce_limits = bool(prefs.get("enforce_daily_limits", True)) and not bool(selected_term) and study_mode not in ("leeches", "review_queue")
    lim_info = apply_daily_limits(
        session_cards=session_cards,
        progress_map=progress_map,
        study_stats=state.get("study_stats"),
        daily_new_limit=int(prefs.get("daily_new_limit", 20)),
        daily_review_limit=int(prefs.get("daily_review_limit", 100)),
        enforce=enforce_limits,
    )
    if enforce_limits:
        session_cards = lim_info["cards"]

    # Append any cards marked 'Tekrar' in this session so they reappear at the end (<10 dk)
    requeue_ids = [cid for cid in (st.session_state.get("session_requeue_ids") or []) if cid in entries_by_id]
    if requeue_ids and not selected_term:
        session_cards = list(session_cards) + [entries_by_id[cid] for cid in requeue_ids]

    if not session_cards:
        if lim_info.get("limit_reached"):
            st.success(
                f"🎉 Bugünkü kart limitinize ulaştınız! "
                f"(Yeni: {lim_info['today_new_done']}/{int(prefs.get('daily_new_limit', 20))} · "
                f"Tekrar: {lim_info['today_review_done']}/{int(prefs.get('daily_review_limit', 100))}). "
                "İsterseniz yukarıdaki 'Günlük Limitler' panelinden limiti artırabilir veya kapatabilirsiniz."
            )
        elif study_mode == "review_queue":
            st.success(tr(ui_lang, "queue_clear_msg"))
        elif study_mode == "leeches":
            st.success("Harika! Şu an zorlanılan (Leech) olarak işaretlenmiş kelime bulunmuyor.")
        else:
            st.info(tr(ui_lang, "no_cards_match"))
        return

    if enforce_limits:
        st.html(
            '<div class="sh-limit-row">'
            f'<span class="sh-limit-chip">Yeni kalan: {lim_info["new_remaining"]} / {int(prefs.get("daily_new_limit", 20))}</span>'
            f'<span class="sh-limit-chip">Tekrar kalan: {lim_info["review_remaining"]} / {int(prefs.get("daily_review_limit", 100))}</span>'
            "</div>"
        )

    # 4-Mode Study Switcher (Quizlet + Anki Hybrid — mobile 2×2 friendly)
    act_mode = st.session_state.get("study_activity_mode", "flashcard")
    if act_mode not in ("flashcard", "typing", "quiz", "cloze"):
        act_mode = "flashcard"
    with st.container(key="study_mode_bar"):
        mode_cols = st.columns(4, gap="small")
        mode_defs = [
            ("flashcard", tr(ui_lang, "mode_flashcard")),
            ("typing", tr(ui_lang, "mode_typing")),
            ("quiz", tr(ui_lang, "mode_quiz")),
            ("cloze", tr(ui_lang, "mode_cloze")),
        ]
        for col, (m_key, m_lbl) in zip(mode_cols, mode_defs):
            with col:
                if st.button(
                    m_lbl,
                    key=f"btn_mode_{m_key}",
                    type="primary" if act_mode == m_key else "secondary",
                    width="stretch",
                ):
                    if act_mode != m_key:
                        st.session_state["study_activity_mode"] = m_key
                        st.session_state["card_flipped"] = False
                        st.session_state["typing_result"] = None
                        st.session_state["typing_hint_shown"] = False
                        st.session_state["cloze_result"] = None
                        st.session_state["cloze_hint_shown"] = False
                        st.session_state["quiz_state"]["selected"] = None
                        _persist_resume_checkpoint(
                            storage, state, lang_code, study_mode, m_key,
                            int(st.session_state.get("card_index", 0)),
                            "",
                            int(st.session_state.get("session_completed_count") or 0),
                            len(session_cards),
                        )
                        st.rerun()

    # Thin Session Progress Bar
    completed_n = int(st.session_state.get("session_completed_count") or 0)
    render_session_progress_bar(
        completed=completed_n,
        total=len(session_cards),
        today_count=analytics["today_count"],
        daily_goal=analytics["daily_goal"],
        streak_days=analytics["streak_days"],
        ui_lang=ui_lang,
    )

    idx = int(st.session_state.get("card_index", 0)) % len(session_cards)
    st.session_state["card_index"] = idx
    card = session_cards[idx]
    flipped = bool(st.session_state.get("card_flipped", False))
    card_progress = progress_map.get(card["id"])
    card_decks = storage.get_card_decks(state, "vocab", lang_code, card["id"])
    speech_locale = lang_meta.get("speech_locale", "en-US")
    speech_rate_val = float(state["preferences"].get("speech_rate", 1.0))
    appearance_seed = int(st.session_state.get("card_appearance_seed") or 1)

    # Hands-Free Audio Loop Mode (Yürüyüş Modu)
    with st.expander("🎧 Sesli Döngü Modu (Eller Serbest / Yürüyüş)", expanded=False):
        hf_cols = st.columns([1.4, 1.6], gap="small")
        with hf_cols[0]:
            hf_pause = st.selectbox(
                "İngilizce sonrası bekleme süresi",
                options=[2, 3, 5, 8],
                index=1,
                format_func=lambda s: f"{s} saniye",
                key="hands_free_pause",
            )
        with hf_cols[1]:
            st.html('<div class="sh-col-spacer" aria-hidden="true">&nbsp;</div>')
            hf_inc_ex = st.checkbox("Örnek cümleyi de sesli oku", value=False, key="hands_free_inc_ex")
        render_hands_free_player(
            cards=session_cards[:100],
            speech_locale=speech_locale,
            speech_rate=speech_rate_val,
            pause_seconds=int(hf_pause),
            include_example=bool(hf_inc_ex),
            theme_name=state["preferences"].get("theme", "dark"),
        )

    # ------------------------------------------------------------------
    # MODE 1: Klasik Kart (3D Flip + EN↔TR + SM-2 + Mnemonic + Undo)
    # ------------------------------------------------------------------
    if act_mode == "flashcard":
        render_vocab_flashcard(
            card=card,
            flipped=flipped,
            position=idx + 1,
            total=len(session_cards),
            progress_record=card_progress,
            deck_names=[d["name"] for d in card_decks],
            ui_lang=ui_lang,
            speech_locale=speech_locale,
            speech_rate=speech_rate_val,
            direction=cur_dir,
            example_seed=appearance_seed,
        )

        nav_cols = st.columns([1.05, 1.85, 1.05, 1.1, 1.35], gap="small")
        with nav_cols[0]:
            if st.button(tr(ui_lang, "prev_btn"), width="stretch", key="btn_prev_card"):
                new_i = (idx - 1) % len(session_cards)
                st.session_state["card_index"] = new_i
                st.session_state["card_flipped"] = False
                st.session_state["card_appearance_seed"] = appearance_seed + 1
                _persist_resume_checkpoint(
                    storage, state, lang_code, study_mode, act_mode,
                    new_i, session_cards[new_i]["id"], completed_n, len(session_cards),
                )
                st.rerun()
        with nav_cols[1]:
            flip_label = tr(ui_lang, "flip_hide") if flipped else tr(ui_lang, "flip_show")
            if st.button(flip_label, width="stretch", type="primary", key="btn_flip_card"):
                st.session_state["card_flipped"] = not flipped
                st.rerun()
        with nav_cols[2]:
            if st.button(tr(ui_lang, "next_btn"), width="stretch", key="btn_next_card"):
                new_i = (idx + 1) % len(session_cards)
                st.session_state["card_index"] = new_i
                st.session_state["card_flipped"] = False
                st.session_state["card_appearance_seed"] = appearance_seed + 1
                _persist_resume_checkpoint(
                    storage, state, lang_code, study_mode, act_mode,
                    new_i, session_cards[new_i]["id"], completed_n, len(session_cards),
                )
                st.rerun()
        with nav_cols[3]:
            undo_disabled = len(st.session_state.get("undo_stack") or []) == 0
            if st.button(
                tr(ui_lang, "undo_btn"),
                width="stretch",
                key="btn_undo_rating",
                disabled=undo_disabled,
                help="Son yapılan puanlamayı geri al (Z)",
            ):
                if _undo_last_rating(storage, state, lang_code):
                    st.toast("Son puanlama geri alındı.")
                    st.rerun()
        with nav_cols[4]:
            tsv_data = export_vocab_to_quizlet_tsv(session_cards, include_example=True)
            st.download_button(
                tr(ui_lang, "quizlet_tsv_btn"),
                data=tsv_data,
                file_name=f"{export_slug}_quizlet.tsv",
                mime="text/tab-separated-values",
                width="stretch",
                help=tr(ui_lang, "quizlet_tsv_help"),
            )

        if flipped:
            previews = preview_sm2_intervals(card_progress)
            with st.container(key="sm2_rate_bar"):
                rate_cols = st.columns(4, gap="small")
                rating_specs = [
                    ("again", f"1 · Tekrar ({previews['again']})", "btn_rate_again"),
                    ("hard", f"2 · Zor ({previews['hard']})", "btn_rate_hard"),
                    ("good", f"3 · İyi ({previews['good']})", "btn_rate_good"),
                    ("easy", f"4 · Kolay ({previews['easy']})", "btn_rate_easy"),
                ]
                for r_col, (r_val, r_lbl, r_key) in zip(rate_cols, rating_specs):
                    with r_col:
                        if st.button(r_lbl, width="stretch", key=r_key):
                            new_rec = _record_card_rating_with_undo(storage, state, lang_code, card["id"], r_val)
                            rq = list(st.session_state.get("session_requeue_ids") or [])
                            new_completed = completed_n
                            if r_val == "again":
                                if card["id"] not in rq:
                                    rq.append(card["id"])
                                if new_rec.get("is_leech"):
                                    st.toast("⚠ Bu kelime 'Zorlanılan (Leech)' olarak işaretlendi.")
                            else:
                                rq = [cid for cid in rq if cid != card["id"]]
                                new_completed = completed_n + 1
                                st.session_state["session_completed_count"] = new_completed
                            st.session_state["session_requeue_ids"] = rq
                            next_i = (
                                idx % max(1, len(session_cards))
                                if (r_val in ("good", "easy") and study_mode == "review_queue")
                                else (idx + 1) % max(1, len(session_cards))
                            )
                            st.session_state["card_index"] = next_i
                            st.session_state["card_flipped"] = False
                            _persist_resume_checkpoint(
                                storage, state, lang_code, study_mode, act_mode,
                                next_i, card["id"], new_completed, len(session_cards),
                            )
                            st.rerun()

            # Personal Mnemonic / Memory Note (stored privately in Supabase `user_card_progress.mnemonic`)
            cur_mnemonic = str(normalize_card_progress(card_progress).get("mnemonic") or "")
            with st.expander(tr(ui_lang, "mnemonic_heading"), expanded=bool(cur_mnemonic)):
                with st.form(f"mnemonic_form_{card['id']}", border=False):
                    note_val = st.text_area(
                        "Kişisel Not",
                        value=cur_mnemonic,
                        height=78,
                        placeholder=tr(ui_lang, "mnemonic_ph"),
                        label_visibility="collapsed",
                        key=f"mnemonic_txt_{card['id']}",
                    )
                    if st.form_submit_button(tr(ui_lang, "mnemonic_save_btn"), type="secondary", width="stretch"):
                        updated_rec = storage.save_card_mnemonic(state, "vocab", lang_code, card["id"], note_val)
                        _sync_card_progress_cloud(lang_code, card["id"], updated_rec)
                        st.success(tr(ui_lang, "mnemonic_saved"))
                        st.rerun()
        else:
            st.caption("Kartı çevirdiğinizde SM-2 değerlendirme butonları (1 Tekrar / 2 Zor / 3 İyi / 4 Kolay) ve kişisel not alanı açılır.")

        render_speech_bar(
            term=card.get("term", ""),
            example=card.get("example", ""),
            locale=speech_locale,
            speech_rate=speech_rate_val,
            theme_name=state["preferences"].get("theme", "dark"),
            ui_lang=ui_lang,
        )
        should_autoplay = bool(prefs.get("autoplay_audio", False)) and (
            (cur_dir == "en_to_tr" and not flipped) or (cur_dir == "tr_to_en" and flipped)
        )
        ap_key = f"{lang_code}:{card['id']}:{cur_dir}:{'back' if flipped else 'front'}:{idx}"
        mount_flashcard_interactions(
            term=card.get("term", ""),
            speech_locale=speech_locale,
            speech_rate=speech_rate_val,
            enable_shortcuts=True,
            autoplay=should_autoplay,
            autoplay_key=ap_key,
        )

    # ------------------------------------------------------------------
    # MODE 2: Yazarak Öğren (Active Recall + Character-Level Diff)
    # ------------------------------------------------------------------
    elif act_mode == "typing":
        tr_prompt = str(card.get("meaning_tr") or "").strip() or str(card.get("meaning") or "").strip()
        en_hint = str(card.get("meaning") or "").strip()
        expected_term = str(card.get("term") or "").strip()
        details = extract_card_details(card, seed=appearance_seed)
        safe_loc = html.escape(speech_locale)
        rate_s = f"{speech_rate_val:.2f}"

        hint_html = ""
        if st.session_state.get("typing_hint_shown"):
            masked = (expected_term[0] + " " + " ".join("_" for _ in expected_term[1:])) if expected_term else ""
            hint_html = f'<div class="sh-en-def-box" style="margin-top:0.45rem;"><strong>İlk Harf İpucu:</strong> <code>{html.escape(masked)}</code></div>'

        st.html(
            '<div class="sh-panel">'
            '<div class="sh-card-top">'
            '<div class="sh-pill-row">'
            f'<span class="sh-pill sh-pill-accent">{html.escape(str(card.get("level") or "B1"))}</span>'
            f'<span class="sh-pill">Tür: {html.escape(str(card.get("pos") or ""))}</span>'
            f'<button type="button" class="sh-tts-btn" data-sh-speak="{html.escape(expected_term)}" '
            f'data-sh-locale="{safe_loc}" data-sh-rate="{rate_s}" data-sh-no-flip="true">🔊 Telaffuz</button>'
            "</div>"
            f'<div class="sh-counter">{idx + 1} / {len(session_cards)}</div>'
            "</div>"
            f'<div class="sh-tr-meaning" style="margin-top:0.35rem;">{html.escape(tr_prompt)}</div>'
            + (
                f'<div class="sh-notes-text"><strong>İngilizce Tanım:</strong> {html.escape(en_hint)}</div>'
                if en_hint and tr_prompt != en_hint
                else ""
            )
            + hint_html
            + "</div>"
        )

        # Keep feedback pinned on the card the user just answered even if SM-2 re-prioritizes the list
        typing_res = st.session_state.get("typing_result")
        if typing_res is not None and typing_res.get("card_id") in entries_by_id:
            card = entries_by_id[typing_res["card_id"]]
            tr_prompt = str(card.get("meaning_tr") or "").strip() or str(card.get("meaning") or "").strip()
            en_hint = str(card.get("meaning") or "").strip()
            expected_term = str(card.get("term") or "").strip()
            details = extract_card_details(card, seed=appearance_seed)

        if typing_res is None or typing_res.get("card_id") != card["id"]:
            with st.form(f"typing_recall_form_{card['id']}", border=False):
                user_typed = st.text_input(
                    "İngilizce karşılığını yazın",
                    key=f"typing_input_{card['id']}",
                    placeholder="Kelimeyi buraya yazın (büyük/küçük harf duyarsız)...",
                )
                t_btns = st.columns([1.4, 1.0, 1.0], gap="small")
                with t_btns[0]:
                    submitted_t = st.form_submit_button("Kontrol Et", type="primary", width="stretch")
                with t_btns[1]:
                    hint_t = st.form_submit_button("💡 İlk Harf İpucu", width="stretch")
                with t_btns[2]:
                    skip_t = st.form_submit_button("Cevabı Göster", width="stretch")

                if hint_t:
                    st.session_state["typing_hint_shown"] = True
                    st.rerun()
                if skip_t:
                    diff_r = diff_typed_answer("", expected_term)
                    diff_r["card_id"] = card["id"]
                    diff_r["skipped"] = True
                    _record_card_rating_with_undo(storage, state, lang_code, card["id"], "again")
                    st.session_state["typing_result"] = diff_r
                    st.rerun()
                if submitted_t:
                    diff_r = diff_typed_answer(user_typed, expected_term)
                    diff_r["card_id"] = card["id"]
                    diff_r["skipped"] = False
                    rating_auto = "good" if diff_r["is_correct"] else "again"
                    _record_card_rating_with_undo(storage, state, lang_code, card["id"], rating_auto)
                    if diff_r["is_correct"]:
                        st.session_state["session_completed_count"] = completed_n + 1
                    st.session_state["typing_result"] = diff_r
                    st.rerun()
        else:
            if typing_res["is_correct"]:
                st.success("✓ Mükemmel! Doğru yazdınız (SM-2: İyi).")
            else:
                st.error("✗ Yazımda fark var (SM-2: Tekrar listesine eklendi).")

            st.html(
                '<div class="sh-diff-box">'
                f'<div><small style="color:var(--sh-muted);">Sizin cevabınız:</small> {typing_res["typed_html"]}</div>'
                f'<div style="margin-top:0.25rem;"><small style="color:var(--sh-muted);">Doğru cevap:</small> {typing_res["expected_html"]}</div>'
                "</div>"
            )
            if details["examples"]:
                st.html(
                    f'<div class="sh-example-box">{highlight_term_html(details["examples"][0], expected_term)}</div>'
                )
            if st.button("Sonraki Kart →", type="primary", key="btn_typing_next", width="stretch"):
                st.session_state["card_index"] = (idx + 1) % len(session_cards)
                st.session_state["card_appearance_seed"] = appearance_seed + 1
                st.session_state["typing_result"] = None
                st.session_state["typing_hint_shown"] = False
                st.rerun()

        mount_flashcard_interactions(
            term=expected_term,
            speech_locale=speech_locale,
            speech_rate=speech_rate_val,
            enable_shortcuts=False,
        )

    # ------------------------------------------------------------------
    # MODE 3: Hızlı Test (@st.fragment — Fixed Card State, Instant Response)
    # ------------------------------------------------------------------
    elif act_mode == "quiz":
        quiz_filter_base_sig = (
            f"{lang_code}|{study_mode}|{selected_deck_id}|"
            f"{sel_level}|{sel_group}|{sel_pos}|{selected_term or ''}"
        )
        _render_quick_quiz_fragment(
            pool_cards=session_cards,
            entries_by_id=entries_by_id,
            all_entries=entries,
            filter_base_sig=quiz_filter_base_sig,
            storage=storage,
            state=state,
            lang_code=lang_code,
            speech_locale=speech_locale,
            speech_rate_val=speech_rate_val,
        )

    # ------------------------------------------------------------------
    # MODE 4: Boşluk Doldurma (Inline Cloze — Cümle İçi Satır Yazma)
    # ------------------------------------------------------------------
    else:
        cloze_res = st.session_state.get("cloze_result")
        if cloze_res is not None and cloze_res.get("card_id") in entries_by_id:
            card = entries_by_id[cloze_res["card_id"]]

        cloze = build_cloze_prompt(card, seed=appearance_seed)
        safe_loc = html.escape(speech_locale)
        rate_s = f"{speech_rate_val:.2f}"
        expected_base = str(cloze["expected_base"] or "")
        before_txt = str(cloze.get("before_blank") or "").strip()
        after_txt = str(cloze.get("after_blank") or "").strip()

        with st.container(border=True, key="cloze_inline_card"):
            st.html(
                '<div class="sh-card-top">'
                '<div class="sh-pill-row">'
                f'<span class="sh-pill sh-pill-accent">{html.escape(cloze["level"])}</span>'
                f'<span class="sh-pill">Tür: {html.escape(cloze["pos"])}</span>'
                '<span class="sh-pill">🧩 Boşluk Doldurma</span>'
                "</div>"
                f'<div class="sh-counter">{idx + 1} / {len(session_cards)}</div>'
                "</div>"
            )

            if cloze_res is None or cloze_res.get("card_id") != card["id"]:
                with st.form(f"cloze_mode_form_{card['id']}", border=False):
                    # Inline input placed horizontally right where `_____` appears in the sentence
                    with st.container(key="cloze_inline_row"):
                        if before_txt and after_txt:
                            ic = st.columns([1.4, 1.0, 1.6], gap="small", vertical_alignment="center")
                            with ic[0]:
                                st.html(f'<div class="sh-cloze-inline-txt sh-cloze-before">{html.escape(before_txt)}</div>')
                            with ic[1]:
                                guess_val = st.text_input(
                                    "Boşluk",
                                    key=f"cloze_mode_input_{card['id']}",
                                    placeholder="...",
                                    label_visibility="collapsed",
                                )
                            with ic[2]:
                                st.html(f'<div class="sh-cloze-inline-txt sh-cloze-after">{html.escape(after_txt)}</div>')
                        elif after_txt:
                            ic = st.columns([0.55, 1.05, 1.9, 0.5], gap="small", vertical_alignment="center")
                            with ic[1]:
                                guess_val = st.text_input(
                                    "Boşluk",
                                    key=f"cloze_mode_input_{card['id']}",
                                    placeholder="...",
                                    label_visibility="collapsed",
                                )
                            with ic[2]:
                                st.html(f'<div class="sh-cloze-inline-txt sh-cloze-after">{html.escape(after_txt)}</div>')
                        elif before_txt:
                            ic = st.columns([0.5, 1.9, 1.05, 0.55], gap="small", vertical_alignment="center")
                            with ic[1]:
                                st.html(f'<div class="sh-cloze-inline-txt sh-cloze-before">{html.escape(before_txt)}</div>')
                            with ic[2]:
                                guess_val = st.text_input(
                                    "Boşluk",
                                    key=f"cloze_mode_input_{card['id']}",
                                    placeholder="...",
                                    label_visibility="collapsed",
                                )
                        else:
                            ic = st.columns([1.2, 1.4, 1.2], gap="small", vertical_alignment="center")
                            with ic[1]:
                                guess_val = st.text_input(
                                    "Boşluk",
                                    key=f"cloze_mode_input_{card['id']}",
                                    placeholder="...",
                                    label_visibility="collapsed",
                                )

                    if cloze["hint_tr"]:
                        st.html(
                            f'<div class="sh-notes-text" style="text-align:center;margin:0.2rem 0 0.45rem 0;">'
                            f'<strong>İpucu (Türkçe):</strong> {html.escape(cloze["hint_tr"])}</div>'
                        )
                    if st.session_state.get("cloze_hint_shown") and expected_base:
                        masked_word = expected_base[0] + " " + " ".join("_" for _ in expected_base[1:])
                        st.html(
                            f'<div class="sh-en-def-box" style="text-align:center;margin-bottom:0.45rem;">'
                            f'<strong>İlk Harf İpucu:</strong> <code>{html.escape(masked_word)}</code></div>'
                        )

                    c_btns = st.columns([1.4, 1.0, 1.0], gap="small")
                    with c_btns[0]:
                        sub_c = st.form_submit_button("Kontrol Et", type="primary", width="stretch")
                    with c_btns[1]:
                        hint_c = st.form_submit_button("💡 İlk Harf İpucu", width="stretch")
                    with c_btns[2]:
                        show_c = st.form_submit_button("Cevabı Göster", width="stretch")

                    if hint_c:
                        st.session_state["cloze_hint_shown"] = True
                        st.rerun()
                    if show_c:
                        diff_c = check_cloze_answer("", cloze)
                        diff_c["card_id"] = card["id"]
                        _record_card_rating_with_undo(storage, state, lang_code, card["id"], "again")
                        st.session_state["cloze_result"] = diff_c
                        st.rerun()
                    if sub_c:
                        diff_c = check_cloze_answer(guess_val, cloze)
                        diff_c["card_id"] = card["id"]
                        new_completed = completed_n
                        if diff_c["is_correct"]:
                            new_completed = completed_n + 1
                            st.session_state["session_completed_count"] = new_completed
                        _record_card_rating_with_undo(
                            storage, state, lang_code, card["id"], "good" if diff_c["is_correct"] else "again"
                        )
                        _persist_resume_checkpoint(
                            storage, state, lang_code, study_mode, act_mode,
                            idx, card["id"], new_completed, len(session_cards),
                        )
                        st.session_state["cloze_result"] = diff_c
                        st.rerun()
            else:
                if cloze_res["is_correct"]:
                    st.success("✓ Harika! Boşluğu doğru doldurdunuz (SM-2: İyi).")
                else:
                    st.error("✗ Doğru kelimeyle eşleşmedi (SM-2: Tekrar listesine eklendi).")

                st.html(
                    '<div class="sh-diff-box">'
                    f'<div><small style="color:var(--sh-muted);">Sizin cevabınız:</small> {cloze_res["typed_html"]}</div>'
                    f'<div style="margin-top:0.25rem;"><small style="color:var(--sh-muted);">Doğru cevap:</small> {cloze_res["expected_html"]}</div>'
                    "</div>"
                )
                st.html(
                    '<div class="sh-example-box">'
                    '<div class="sh-example-row">'
                    f'<div class="sh-example-text">{highlight_term_html(cloze["full_sentence"], expected_base)}</div>'
                    f'<button type="button" class="sh-tts-btn sh-tts-mini" data-sh-speak="{html.escape(cloze["full_sentence"])}" '
                    f'data-sh-locale="{safe_loc}" data-sh-rate="{rate_s}" data-sh-no-flip="true">🔊</button>'
                    "</div></div>"
                )
                if st.button("Sonraki Kart →", type="primary", key="btn_cloze_next", width="stretch"):
                    st.session_state["card_index"] = (idx + 1) % len(session_cards)
                    st.session_state["card_appearance_seed"] = appearance_seed + 1
                    st.session_state["cloze_result"] = None
                    st.session_state["cloze_hint_shown"] = False
                    st.rerun()

        mount_flashcard_interactions(
            term=expected_base,
            speech_locale=speech_locale,
            speech_rate=speech_rate_val,
            enable_shortcuts=False,
        )

    lower_cols = st.columns([1.1, 1.9])
    with lower_cols[0]:
        with st.expander(tr(ui_lang, "assign_decks_exp"), expanded=False):
            if not decks:
                st.caption(tr(ui_lang, "create_deck_hint"))
            else:
                current_deck_ids = [d["id"] for d in card_decks]
                picked = st.multiselect(
                    tr(ui_lang, "deck_membership"),
                    options=list(decks.keys()),
                    default=current_deck_ids,
                    format_func=lambda did: decks[did]["name"],
                    placeholder=tr(ui_lang, "choose_deck_ph"),
                    key=f"card_decks_pick_{card['id']}",
                )
                if st.button(tr(ui_lang, "save_deck_membership"), key=f"save_card_decks_{card['id']}", width="stretch"):
                    storage.set_card_decks(state, "vocab", lang_code, card["id"], picked)
                    st.success(tr(ui_lang, "deck_membership_saved"))
                    st.rerun()

    with lower_cols[1]:
        with st.expander(tr(ui_lang, "ai_card_helper_exp"), expanded=False):
            if not ai_config.enabled:
                st.caption(tr(ui_lang, "ai_off_hint"))
            ai_btn_cols = st.columns([1.15, 1.05, 0.85])
            cache_key = f"{lang_code}:{card['id']}"
            with ai_btn_cols[0]:
                if st.button(tr(ui_lang, "ai_explain_btn"), key=f"ai_explain_{card['id']}", width="stretch"):
                    with st.spinner("..."):
                        st.session_state["card_ai_output"][cache_key] = explain_vocab_card(
                            ai_config, card, ui_lang=ui_lang
                        )
            with ai_btn_cols[1]:
                if st.button(tr(ui_lang, "ai_cloze_btn"), key=f"ai_cloze_{card['id']}", width="stretch"):
                    with st.spinner("..."):
                        st.session_state["card_ai_output"][cache_key] = generate_vocab_practice(
                            ai_config, [card], mode_kind="examples_and_cloze", ui_lang=ui_lang
                        )
            with ai_btn_cols[2]:
                if st.button(tr(ui_lang, "ai_mcq_btn"), key=f"ai_mcq_{card['id']}", width="stretch"):
                    with st.spinner("..."):
                        st.session_state["card_ai_output"][cache_key] = generate_vocab_practice(
                            ai_config, [card], mode_kind="mcq", ui_lang=ui_lang
                        )

            ai_res = st.session_state["card_ai_output"].get(cache_key)
            if ai_res is not None:
                if ai_res.notice:
                    mode_lbl = "Mod" if ui_lang == "tr" else "Mode"
                    mode_val = "çevrimdışı" if (ui_lang == "tr" and ai_res.mode == "offline") else ai_res.mode
                    st.caption(f"{mode_lbl}: `{mode_val}` · {ai_res.notice}")
                if ai_res.cloze_items:
                    _render_cloze_drills(ai_res.cloze_items, ui_lang=ui_lang, key_prefix=f"card_{card['id']}")
                elif ai_res.content:
                    st.markdown(ai_res.content)


# ----------------------------------------------------------------------
# Page 2: Library, Custom Decks & Quizlet Export (No Horizontal Scroll!)
# ----------------------------------------------------------------------


def _render_library_and_decks(
    storage: StudyHubStorage,
    state: dict[str, Any],
    ui_lang: str,
    lang_code: str,
    lang_meta: dict[str, Any],
    entries: list[dict[str, Any]],
    ai_config: AIConfig,
) -> None:
    bucket = storage.ensure_namespace(state, "vocab", lang_code)
    progress_map = bucket["progress"]
    decks = bucket["decks"]
    review_queue_ids = storage.get_review_queue_ids(
        state, "vocab", lang_code, valid_card_ids={e["id"] for e in entries}
    )

    render_page_header(
        title=tr(ui_lang, "lib_title", lang=lang_meta["name"]),
        subtitle=tr(ui_lang, "lib_subtitle"),
        right_badge=tr(ui_lang, "lib_badge", n=len(entries)),
    )

    if not entries:
        _render_empty_language_activation(storage, lang_code, lang_meta, ui_lang)
        return

    status_labels = {
        "ALL": tr(ui_lang, "status_all"),
        "new": "Yeni",
        "learning": "Öğreniliyor",
        "reviewing": "Tekrar Ediliyor",
        "mastered": "Ustalaşıldı",
        "leech": "⚠ Zorlanılan (Leech)",
        "again_hard": tr(ui_lang, "status_again_hard"),
        "good": tr(ui_lang, "status_good"),
    }
    lib_mtime_sig = _vocab_mtime_signature(storage, lang_code)
    avail_pos = _get_avail_pos_cached(str(BASE_DIR), lang_code, lib_mtime_sig)
    all_terms = _get_sorted_terms_cached(str(BASE_DIR), lang_code, lib_mtime_sig)
    search_ph = "Kelime yazın..." if ui_lang == "tr" else "Type a word..."

    # Row 1: Autocomplete Word Search (overrides filters) + One-Click Show All
    top_f = st.columns([3.4, 1.6])
    with top_f[0]:
        selected_lib_term = st.selectbox(
            tr(ui_lang, "lib_search"),
            options=all_terms,
            index=None,
            placeholder=search_ph,
            key="lib_search",
        )
    with top_f[1]:
        st.write("")
        st.button(
            tr(ui_lang, "clear_filters_btn"),
            key="btn_clear_lib_filters",
            width="stretch",
            on_click=_clear_library_filters,
        )

    # Row 2: CEFR, Group, POS, Status — all defaulting to "All / Tümü"
    f_cols = st.columns(4)
    with f_cols[0]:
        sel_level = st.selectbox(
            tr(ui_lang, "cefr_level"),
            options=["ALL"] + list(CEFR_LEVELS),
            format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else v,
            key="lib_level",
        )
    with f_cols[1]:
        sel_group = st.selectbox(
            tr(ui_lang, "sub_group"),
            options=["ALL"] + list(VOCAB_GROUPS),
            format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else group_label(ui_lang, v),
            key="lib_group",
        )
    with f_cols[2]:
        sel_pos = st.selectbox(
            tr(ui_lang, "pos_meta"),
            options=["ALL"] + avail_pos,
            format_func=lambda v: tr(ui_lang, "all_option") if v == "ALL" else v,
            key="lib_pos",
        )
    with f_cols[3]:
        rating_filter = st.selectbox(
            tr(ui_lang, "lib_status"),
            options=["ALL", "new", "learning", "reviewing", "mastered", "leech", "again_hard", "good"],
            format_func=lambda v: status_labels[v],
            key="lib_status",
        )

    if selected_lib_term:
        filtered = [e for e in entries if e["term"] == selected_lib_term]
    else:
        static_filtered = _filter_vocab_static_cached(
            str(BASE_DIR), lang_code, lib_mtime_sig, sel_level, sel_group, sel_pos
        )
        if rating_filter == "ALL":
            filtered = static_filtered
        else:
            filtered = _filter_vocab_entries(
                entries=static_filtered,
                level_filter="ALL",
                group_filter="ALL",
                pos_filter="ALL",
                rating_filter=rating_filter,
                progress_map=progress_map,
            )

    st.caption(tr(ui_lang, "showing_rows", shown=len(filtered), total=len(entries), lang=lang_code))

    # Compact, wrapped, zero-horizontal-scroll table (hides Origin & overflowing columns)
    if filtered:
        table_rows = []
        for e in filtered:
            rec = normalize_card_progress(progress_map.get(e["id"]))
            status_disp = status_label(rec["status"], ui_lang=ui_lang)
            if rec["is_leech"]:
                status_disp = f"⚠ {status_disp}"
            meaning_cell = (
                f"{e['meaning_tr']} — {e['meaning']}"
                if (ui_lang == "tr" and e.get("meaning_tr") and e.get("meaning"))
                else (e.get("meaning_tr") or e.get("meaning") or "")
            )
            table_rows.append(
                {
                    "term": e["term"],
                    "level": e["level"],
                    "group": group_label(ui_lang, e["group"]),
                    "pos": e["pos"],
                    "meaning": meaning_cell,
                    "status": status_disp,
                }
            )
        st.dataframe(
            pd.DataFrame(table_rows),
            width="stretch",
            hide_index=True,
            height=430,
            row_height=56,
            column_config={
                "term": st.column_config.TextColumn(tr(ui_lang, "col_term"), width=125),
                "level": st.column_config.TextColumn(tr(ui_lang, "col_level"), width=58),
                "group": st.column_config.TextColumn(tr(ui_lang, "col_group"), width=120),
                "pos": st.column_config.TextColumn(tr(ui_lang, "col_pos"), width=84),
                "meaning": st.column_config.TextColumn(tr(ui_lang, "col_meaning"), width="large"),
                "status": st.column_config.TextColumn(tr(ui_lang, "col_status"), width=74),
            },
        )
    else:
        st.info(tr(ui_lang, "no_cards_match"))

    st.markdown("---")
    tab_decks, tab_export, tab_practice = st.tabs(
        [tr(ui_lang, "tab_decks"), tr(ui_lang, "tab_export"), tr(ui_lang, "tab_practice")]
    )

    with tab_decks:
        c_left, c_right = st.columns([1.15, 1.35])
        with c_left:
            st.subheader(tr(ui_lang, "create_deck_heading"))
            with st.form("create_deck_form", clear_on_submit=True):
                deck_name = st.text_input(
                    tr(ui_lang, "deck_name_label"),
                    placeholder=tr(ui_lang, "deck_name_ph"),
                )
                deck_desc = st.text_input(
                    tr(ui_lang, "deck_desc_label"),
                    placeholder=tr(ui_lang, "deck_desc_ph"),
                )
                dk_level = st.selectbox(
                    "CEFR Seviyesi",
                    options=["ALL"] + list(CEFR_LEVELS),
                    format_func=lambda v: "Tümü" if v == "ALL" else v,
                    key="dk_create_cefr",
                )
                dk_group = st.selectbox(
                    "Kategori",
                    options=["ALL"] + list(VOCAB_GROUPS),
                    format_func=lambda v: "Tümü" if v == "ALL" else group_label(ui_lang, v),
                    key="dk_create_group",
                )
                src_choice = st.radio(
                    "Çalışma Kapsamı",
                    options=["by_criteria", "filtered", "all_vocab", "leeches", "empty"],
                    format_func=lambda k: {
                        "by_criteria": "Seçili CEFR & Kategoriye Göre",
                        "filtered": tr(ui_lang, "deck_src_filtered", n=len(filtered)),
                        "all_vocab": tr(ui_lang, "deck_src_all", n=len(entries)),
                        "leeches": "⚠ Zorlanılan Kelimeler (Leech)",
                        "empty": tr(ui_lang, "deck_src_empty"),
                    }[k],
                )
                submitted = st.form_submit_button(
                    tr(ui_lang, "create_deck_submit"), type="primary", width="stretch"
                )
                if submitted:
                    if not deck_name.strip():
                        st.error(tr(ui_lang, "deck_name_required"))
                    else:
                        if src_choice == "by_criteria":
                            init_ids = [
                                e["id"]
                                for e in entries
                                if (dk_level == "ALL" or e.get("level") == dk_level)
                                and (dk_group == "ALL" or e.get("group") == dk_group)
                            ]
                        elif src_choice == "all_vocab":
                            init_ids = [e["id"] for e in entries]
                        elif src_choice == "leeches":
                            init_ids = storage.get_leech_ids(
                                state, "vocab", lang_code, valid_card_ids={e["id"] for e in entries}
                            )
                        elif src_choice == "filtered":
                            init_ids = [e["id"] for e in filtered]
                        else:
                            init_ids = []
                        storage.create_deck(state, "vocab", lang_code, deck_name, deck_desc, init_ids)
                        st.success(tr(ui_lang, "deck_created_ok", name=deck_name.strip(), n=len(init_ids)))
                        st.rerun()

        with c_right:
            st.subheader(tr(ui_lang, "manage_decks_heading"))
            if not decks:
                st.caption(tr(ui_lang, "no_decks_yet"))
            else:
                all_valid_ids = {e["id"] for e in entries}
                for did, deck in list(decks.items()):
                    valid_members = [cid for cid in (deck.get("card_ids") or []) if cid in all_valid_ids]
                    with st.expander(f"{deck['name']}  ·  {len(valid_members)}", expanded=False):
                        if deck.get("description"):
                            st.caption(deck["description"])
                        action_cols = st.columns([1.2, 1.2, 0.85, 0.85, 0.85])
                        with action_cols[0]:
                            if st.button(
                                tr(ui_lang, "add_filtered_to_deck", n=len(filtered)),
                                key=f"add_filtered_{did}",
                                width="stretch",
                                disabled=(len(filtered) == 0),
                            ):
                                added = storage.add_cards_to_deck(
                                    state, "vocab", lang_code, did, [e["id"] for e in filtered]
                                )
                                st.success(f"+{added}")
                                st.rerun()
                        with action_cols[1]:
                            if st.button(
                                tr(ui_lang, "add_all_to_deck", n=len(entries)),
                                key=f"add_all_{did}",
                                width="stretch",
                            ):
                                added = storage.add_cards_to_deck(
                                    state, "vocab", lang_code, did, [e["id"] for e in entries]
                                )
                                st.success(f"+{added}")
                                st.rerun()
                        with action_cols[2]:
                            deck_entries = [e for e in entries if e["id"] in set(valid_members)]
                            st.download_button(
                                "⬇ TSV",
                                data=export_vocab_to_quizlet_tsv(deck_entries, include_example=True),
                                file_name=f"{lang_code}_{did}_quizlet.tsv",
                                mime="text/tab-separated-values",
                                key=f"dl_deck_tsv_{did}",
                                width="stretch",
                            )
                        with action_cols[3]:
                            deck_entries = [e for e in entries if e["id"] in set(valid_members)]
                            st.download_button(
                                "⬇ CSV",
                                data=entries_to_csv_string(deck_entries),
                                file_name=f"{lang_code}_{did}.csv",
                                mime="text/csv",
                                key=f"dl_deck_csv_{did}",
                                width="stretch",
                            )
                        with action_cols[4]:
                            if st.button(tr(ui_lang, "delete_deck_btn"), key=f"del_deck_{did}", width="stretch"):
                                storage.delete_deck(state, "vocab", lang_code, did)
                                st.rerun()

                st.markdown(f"##### {tr(ui_lang, 'quick_multi_deck')}")
                picker_pool = filtered[:300] if filtered else entries[:300]
                card_map = {e["id"]: e for e in picker_pool}
                picked_card_id = st.selectbox(
                    tr(ui_lang, "choose_card"),
                    options=list(card_map.keys()),
                    format_func=lambda cid: f"{card_map[cid]['term']} ({card_map[cid]['level']} · {card_map[cid]['pos']})",
                )
                current_dids = [d["id"] for d in storage.get_card_decks(state, "vocab", lang_code, picked_card_id)]
                new_dids = st.multiselect(
                    tr(ui_lang, "belongs_to_decks"),
                    options=list(decks.keys()),
                    default=current_dids,
                    format_func=lambda did: decks[did]["name"],
                    placeholder=tr(ui_lang, "choose_deck_ph"),
                    key=f"lib_card_decks_{picked_card_id}",
                )
                if st.button(tr(ui_lang, "update_card_decks"), key="btn_update_lib_card_decks"):
                    storage.set_card_decks(state, "vocab", lang_code, picked_card_id, new_dids)
                    st.success(tr(ui_lang, "updated_deck_members"))
                    st.rerun()

        st.markdown("---")
        with st.expander(f"📥 {tr(ui_lang, 'deck_import_heading')}", expanded=False):
            imp_deck_name = st.text_input(
                "Yeni Deste Adı",
                placeholder="ör. Quizlet YDS Kelimelerim",
                key="deck_import_name",
            )
            imp_file = st.file_uploader(
                "TSV / CSV / TXT dosyası yükleyin",
                type=["tsv", "csv", "txt"],
                key="deck_import_uploader",
            )
            imp_raw_paste = st.text_area(
                "Veya doğrudan TSV / CSV satırlarını yapıştırın (terim[TAB]anlam)",
                height=110,
                placeholder="allocate\tpaylaştırmak, tahsis etmek\nresilient\tdayanıklı, esnek",
                key="deck_import_paste",
            )
            if st.button("Dosyadan Deste Oluştur", type="primary", key="btn_create_deck_from_upload", width="stretch"):
                raw_txt = ""
                fname = "pasted.tsv"
                if imp_file is not None:
                    fname = imp_file.name
                    raw_txt = imp_file.getvalue().decode("utf-8", errors="replace")
                elif imp_raw_paste.strip():
                    raw_txt = imp_raw_paste
                if not imp_deck_name.strip():
                    st.error("Lütfen oluşturulacak deste için bir ad girin.")
                elif not raw_txt.strip():
                    st.error("Lütfen bir TSV/CSV dosyası yükleyin veya satır yapıştırın.")
                else:
                    parsed = parse_deck_upload(fname, raw_txt, default_language=lang_code)
                    if parsed.errors:
                        for err in parsed.errors[:5]:
                            st.warning(err)
                    if not parsed.rows:
                        st.error("Geçerli kart satırı bulunamadı.")
                    else:
                        new_deck = storage.create_deck(
                            state, "vocab", lang_code, imp_deck_name.strip(), "TSV/CSV içe aktarım", []
                        )
                        report = storage.merge_vocab_entries(
                            lang_code, parsed.rows, state=state, target_deck_id=new_deck["id"]
                        )
                        st.success(
                            f"'{new_deck['name']}' destesi oluşturuldu! "
                            f"({report.added} yeni eklendi, {report.skipped_duplicates} mevcut kart bağlandı)."
                        )
                        st.rerun()

    with tab_export:
        export_keys = ["all_vocab", "filtered", "review_queue"] + [f"deck:{did}" for did in decks.keys()]

        def _fmt_export(k: str) -> str:
            if k == "all_vocab":
                return tr(ui_lang, "export_all_vocab", n=len(entries))
            if k == "filtered":
                return tr(ui_lang, "export_filtered", n=len(filtered))
            if k == "review_queue":
                return tr(ui_lang, "export_queue", n=len(review_queue_ids))
            did = k.split(":", 1)[1]
            return f"Deck: {decks[did]['name']}"

        chosen_key = st.selectbox(tr(ui_lang, "export_scope"), options=export_keys, format_func=_fmt_export)
        opt_cols = st.columns(2)
        with opt_cols[0]:
            inc_ex = st.checkbox(tr(ui_lang, "inc_example_chk"), value=True)
        with opt_cols[1]:
            inc_meta = st.checkbox(tr(ui_lang, "inc_meta_chk"), value=False)

        by_id = {e["id"]: e for e in entries}
        if chosen_key == "all_vocab":
            export_cards = entries
            file_stem = f"{lang_code}_all_vocabulary"
        elif chosen_key == "filtered":
            export_cards = filtered
            file_stem = f"{lang_code}_filtered"
        elif chosen_key == "review_queue":
            export_cards = [by_id[cid] for cid in review_queue_ids if cid in by_id]
            file_stem = f"{lang_code}_review_queue"
        else:
            did = chosen_key.split(":", 1)[1]
            matched_deck = decks.get(did)
            export_cards = (
                [by_id[cid] for cid in (matched_deck.get("card_ids") or []) if cid in by_id]
                if matched_deck
                else []
            )
            file_stem = f"{lang_code}_{did}"

        tsv_payload = export_vocab_to_quizlet_tsv(
            export_cards, include_example=inc_ex, include_metadata=inc_meta
        )
        dl_cols = st.columns([1.6, 1.4, 2.0])
        with dl_cols[0]:
            st.download_button(
                tr(ui_lang, "download_tsv", n=len(export_cards)),
                data=tsv_payload,
                file_name=f"{file_stem}_quizlet.tsv",
                mime="text/tab-separated-values",
                type="primary",
                width="stretch",
                disabled=(len(export_cards) == 0),
            )
        with dl_cols[1]:
            st.download_button(
                tr(ui_lang, "download_csv"),
                data=entries_to_csv_string(export_cards),
                file_name=f"{file_stem}.csv",
                mime="text/csv",
                width="stretch",
                disabled=(len(export_cards) == 0),
            )
        with st.expander(tr(ui_lang, "tsv_preview"), expanded=False):
            preview_text = "\n".join(tsv_payload.splitlines()[:100])
            st.text_area("TSV Preview", value=preview_text, height=180, label_visibility="collapsed")

    with tab_practice:
        practice_pool = filtered[:200] if filtered else entries[:200]
        by_id_p = {e["id"]: e for e in practice_pool}
        chosen_ids = st.multiselect(
            tr(ui_lang, "choose_card"),
            options=list(by_id_p.keys()),
            default=list(by_id_p.keys())[:3],
            format_func=lambda cid: f"{by_id_p[cid]['term']} ({by_id_p[cid]['level']} · {group_label(ui_lang, by_id_p[cid]['group'])})",
            placeholder=tr(ui_lang, "choose_words_ph"),
            max_selections=6,
        )
        p_cols = st.columns([1.6, 1.4])
        with p_cols[0]:
            practice_kind = st.selectbox(
                "Format",
                options=["examples_and_cloze", "mcq", "examples"],
                format_func=lambda k: {
                    "examples_and_cloze": "Examples + Cloze" if ui_lang == "en" else "Örnek Cümle + Boşluk Doldurma",
                    "mcq": "4-Option Mini MCQ" if ui_lang == "en" else "4 Şıklı Mini Test (MCQ)",
                    "examples": "Spoken vs Formal Examples" if ui_lang == "en" else "Günlük vs Resmi Örnek Cümleler",
                }[k],
            )
        with p_cols[1]:
            st.write("")
            run_batch = st.button(
                "Generate Practice" if ui_lang == "en" else "Pratik Üret",
                type="primary",
                width="stretch",
            )

        if run_batch:
            selected_cards = [by_id_p[cid] for cid in chosen_ids if cid in by_id_p]
            with st.spinner("..."):
                st.session_state["batch_practice_output"] = generate_vocab_practice(
                    ai_config, selected_cards, mode_kind=practice_kind, ui_lang=ui_lang
                )

        batch_res = st.session_state.get("batch_practice_output")
        if batch_res is not None:
            if batch_res.notice:
                mode_lbl = "Mod" if ui_lang == "tr" else "Mode"
                mode_val = "çevrimdışı" if (ui_lang == "tr" and batch_res.mode == "offline") else batch_res.mode
                st.caption(f"{mode_lbl}: `{mode_val}` · {batch_res.notice}")
            if batch_res.cloze_items:
                _render_cloze_drills(batch_res.cloze_items, ui_lang=ui_lang, key_prefix="batch")
            elif batch_res.content:
                st.markdown(batch_res.content)


# ----------------------------------------------------------------------
# Page 3: Bulk Import & AI Candidate Drafter (Staging Preview)
# ----------------------------------------------------------------------


def _render_import_and_ai_studio(
    storage: StudyHubStorage,
    state: dict[str, Any],
    ui_lang: str,
    lang_code: str,
    lang_meta: dict[str, Any],
    entries: list[dict[str, Any]],
    ai_config: AIConfig,
) -> None:
    bucket = storage.ensure_namespace(state, "vocab", lang_code)
    decks = bucket["decks"]
    existing_ids = {e["id"] for e in entries}
    existing_keys = {(e["term"].strip().lower(), e["pos"].strip().lower()) for e in entries}

    render_page_header(
        title=tr(ui_lang, "import_title"),
        subtitle=tr(ui_lang, "import_subtitle"),
        right_badge=f"vocab.{lang_code}",
    )

    tab_bulk, tab_ai = st.tabs([tr(ui_lang, "tab_bulk_import"), tr(ui_lang, "tab_ai_drafter")])

    with tab_bulk:
        fmt = st.radio(
            "Format",
            options=["CSV", "JSON", "Quick Lines"],
            horizontal=True,
        )
        def_cols = st.columns(4)
        with def_cols[0]:
            def_level = st.selectbox(tr(ui_lang, "cefr_level"), options=list(CEFR_LEVELS), index=2)
        with def_cols[1]:
            def_group = st.selectbox(
                tr(ui_lang, "sub_group"),
                options=list(VOCAB_GROUPS),
                format_func=lambda g: group_label(ui_lang, g),
            )
        with def_cols[2]:
            def_pos = st.selectbox(tr(ui_lang, "pos_meta"), options=list(COMMON_POS_TAGS), index=0)
        with def_cols[3]:
            deck_options = ["(None)"] + list(decks.keys())
            target_deck = st.selectbox(
                tr(ui_lang, "belongs_to_decks"),
                options=deck_options,
                format_func=lambda d: "—" if d == "(None)" else decks[d]["name"],
            )

        raw_text = ""
        if fmt in ("CSV", "JSON"):
            uploaded = st.file_uploader(
                f"{fmt} Dosyası Yükle" if ui_lang == "tr" else f"Upload {fmt} file",
                type=["csv", "txt"] if fmt == "CSV" else ["json"],
                key=f"uploader_{fmt}",
            )
            if uploaded is not None:
                raw_text = uploaded.getvalue().decode("utf-8", errors="replace")

        placeholder_map = {
            "CSV": "term,level,group,pos,meaning,example,notes,source_list,tags\nmitigate,C1,formal_written,verb,to make less severe,Hedging helps mitigate risk.,Collocation: mitigate risk,oxford_5000,finance;risk",
            "JSON": '[{"term": "pragmatic", "level": "C1", "group": "formal_written", "pos": "adjective", "meaning": "practical and realistic", "example": "She offered a pragmatic plan."}]',
            "Quick Lines": "cut back on | to reduce spending or usage | Families cut back on travel. | B2 | phrasal_verbs | phrasal verb",
        }
        pasted = st.text_area(
            f"{fmt} İçeriği Yapıştır" if ui_lang == "tr" else f"Or Paste {fmt} Content",
            value=raw_text,
            height=160,
            placeholder=placeholder_map[fmt],
        )

        if st.button(
            "Doğrula ve Önizle" if ui_lang == "tr" else "Validate & Preview Staging",
            type="primary",
        ):
            if fmt == "CSV":
                parsed = parse_vocab_csv(pasted, lang_code, def_level, def_group, def_pos)
            elif fmt == "JSON":
                parsed = parse_vocab_json(pasted, lang_code)
            else:
                parsed = parse_vocab_lines(pasted, lang_code, def_level, def_group, def_pos)
            st.session_state["import_staging_rows"] = parsed.rows
            st.session_state["import_staging_errors"] = parsed.errors
            st.session_state["import_staging_label"] = f"{fmt} ({lang_code})"

        if st.session_state["import_staging_errors"]:
            with st.expander(f"Warnings ({len(st.session_state['import_staging_errors'])})", expanded=True):
                for err in st.session_state["import_staging_errors"]:
                    st.warning(err)

        staged_import = st.session_state["import_staging_rows"]
        if staged_import:
            preview_records = []
            new_count = 0
            dup_count = 0
            for row in staged_import:
                is_dup = row["id"] in existing_ids or (
                    row["term"].strip().lower(),
                    row["pos"].strip().lower(),
                ) in existing_keys
                if is_dup:
                    dup_count += 1
                else:
                    new_count += 1
                preview_records.append(
                    {
                        tr(ui_lang, "col_status"): "DUP" if is_dup else "NEW",
                        tr(ui_lang, "col_term"): row["term"],
                        tr(ui_lang, "col_level"): row["level"],
                        tr(ui_lang, "col_group"): group_label(ui_lang, row["group"]),
                        tr(ui_lang, "col_pos"): row["pos"],
                        tr(ui_lang, "col_meaning"): row["meaning"],
                    }
                )
            st.info(f"**{new_count}** new · **{dup_count}** duplicates")
            st.dataframe(pd.DataFrame(preview_records), width="stretch", hide_index=True, row_height=52)

            act_cols = st.columns([1.8, 1.2])
            with act_cols[0]:
                if st.button(tr(ui_lang, "confirm_merge_vocab"), type="primary", width="stretch"):
                    report = storage.merge_vocab_entries(
                        language=lang_code,
                        raw_entries=staged_import,
                        state=state,
                        target_deck_id=None if target_deck == "(None)" else target_deck,
                    )
                    st.session_state["import_staging_rows"] = []
                    st.session_state["import_staging_errors"] = []
                    st.success(f"+{report.added} added, {report.skipped_duplicates} skipped.")
                    st.rerun()
            with act_cols[1]:
                if st.button(tr(ui_lang, "discard_preview"), width="stretch"):
                    st.session_state["import_staging_rows"] = []
                    st.session_state["import_staging_errors"] = []
                    st.rerun()

    with tab_ai:
        courses = storage.list_courses()
        target_kind = st.radio(
            "Hedef" if ui_lang == "tr" else "Draft Target Namespace",
            options=["vocab", "course"],
            horizontal=True,
            format_func=lambda k: (
                f"vocab.{lang_code} ({lang_meta['name']})"
                if k == "vocab"
                else f"courses ({len(courses)})"
            ),
        )

        if target_kind == "vocab":
            ai_cols = st.columns([1.2, 1.6, 1.0])
            with ai_cols[0]:
                draft_level = st.selectbox(tr(ui_lang, "cefr_level"), options=list(CEFR_LEVELS), index=2, key="ai_draft_lvl")
            with ai_cols[1]:
                draft_group = st.selectbox(
                    tr(ui_lang, "sub_group"),
                    options=list(VOCAB_GROUPS),
                    index=2,
                    format_func=lambda g: group_label(ui_lang, g),
                    key="ai_draft_grp",
                )
            with ai_cols[2]:
                draft_count = st.number_input("Adet" if ui_lang == "tr" else "Count", min_value=1, max_value=15, value=5, step=1)
            draft_prompt = st.text_area(
                "Konu / Yönerge" if ui_lang == "tr" else "Topic / Instructions",
                placeholder="e.g., B1-B2 business_economics terms on inflation and fiscal policy",
                height=90,
            )
            if st.button("Aday Kelime Taslağı Üret" if ui_lang == "tr" else "Draft Vocabulary Candidates", type="primary"):
                if not draft_prompt.strip():
                    st.error("Prompt required.")
                else:
                    with st.spinner("..."):
                        resp = draft_vocab_candidates(
                            config=ai_config,
                            topic_prompt=draft_prompt,
                            language=lang_code,
                            level=draft_level,
                            group=draft_group,
                            count=int(draft_count),
                        )
                    st.session_state["ai_staging_target"] = "vocab"
                    st.session_state["ai_staging_rows"] = resp.staged_rows
                    st.session_state["ai_staging_notice"] = f"Mode: `{resp.mode}` · {resp.notice}"
                    st.session_state["ai_staging_raw"] = resp.content
        else:
            if not courses:
                st.info(
                    "Henüz ders modülü yok. Ders Modülleri sekmesinden veya CLI ile ekleyebilirsiniz."
                    if ui_lang == "tr"
                    else "No isolated course modules exist yet. Scaffold one in Course Modules or via CLI."
                )
            else:
                course_by_slug = {c["slug"]: c for c in courses}
                selected_course_slug = st.selectbox(
                    "Course Module",
                    options=list(course_by_slug.keys()),
                    format_func=lambda s: f"{course_by_slug[s]['title']} ({s})",
                )
                draft_count = st.number_input("Count", min_value=1, max_value=15, value=5, step=1, key="ai_c_cnt")
                course_prompt = st.text_area("Topic / Lecture Notes", height=100)
                if st.button("Draft Course Card Candidates", type="primary"):
                    if course_prompt.strip():
                        c_meta = course_by_slug[selected_course_slug]
                        with st.spinner("..."):
                            resp = draft_course_candidates(
                                config=ai_config,
                                course_slug=selected_course_slug,
                                course_title=c_meta["title"],
                                language=c_meta["language"],
                                topic_prompt=course_prompt,
                                count=int(draft_count),
                            )
                        st.session_state["ai_staging_target"] = "course"
                        st.session_state["ai_staging_course"] = selected_course_slug
                        st.session_state["ai_staging_rows"] = resp.staged_rows
                        st.session_state["ai_staging_notice"] = f"Mode: `{resp.mode}` · {resp.notice}"
                        st.session_state["ai_staging_raw"] = resp.content

        if st.session_state["ai_staging_notice"]:
            st.caption(st.session_state["ai_staging_notice"])

        staged_ai = st.session_state["ai_staging_rows"]
        if staged_ai:
            if st.session_state["ai_staging_target"] == "vocab":
                df_stage = pd.DataFrame(
                    [
                        {
                            "term": r.get("term", ""),
                            "level": r.get("level", "B1"),
                            "group": r.get("group", "daily_spoken"),
                            "pos": r.get("pos", "unspecified"),
                            "meaning": r.get("meaning", ""),
                            "example": r.get("example", ""),
                            "notes": r.get("notes", ""),
                        }
                        for r in staged_ai
                    ]
                )
                edited_df = st.data_editor(df_stage, num_rows="dynamic", width="stretch", key="ai_vocab_editor")
                edited_rows = edited_df.fillna("").to_dict(orient="records")

                dl_cols = st.columns(2)
                with dl_cols[0]:
                    st.download_button(
                        "⬇ CSV",
                        data=entries_to_csv_string(edited_rows),
                        file_name=f"{lang_code}_ai_staged.csv",
                        mime="text/csv",
                        width="stretch",
                    )
                with dl_cols[1]:
                    st.download_button(
                        "⬇ JSON",
                        data=entries_to_json_string(edited_rows, language=lang_code),
                        file_name=f"{lang_code}_ai_staged.json",
                        mime="application/json",
                        width="stretch",
                    )

                ai_deck_opt = ["(None)"] + list(decks.keys())
                ai_target_deck = st.selectbox(
                    tr(ui_lang, "belongs_to_decks"),
                    options=ai_deck_opt,
                    format_func=lambda d: "—" if d == "(None)" else decks[d]["name"],
                    key="ai_merge_deck",
                )
                btn_cols = st.columns([1.8, 1.2])
                with btn_cols[0]:
                    if st.button(tr(ui_lang, "confirm_merge_vocab"), type="primary", width="stretch", key="ai_commit_v"):
                        report = storage.merge_vocab_entries(
                            language=lang_code,
                            raw_entries=edited_rows,
                            state=state,
                            target_deck_id=None if ai_target_deck == "(None)" else ai_target_deck,
                        )
                        st.session_state["ai_staging_rows"] = []
                        st.session_state["ai_staging_notice"] = ""
                        st.success(f"+{report.added} added, {report.skipped_duplicates} skipped.")
                        st.rerun()
                with btn_cols[1]:
                    if st.button(tr(ui_lang, "discard_preview"), width="stretch", key="ai_disc_v"):
                        st.session_state["ai_staging_rows"] = []
                        st.session_state["ai_staging_notice"] = ""
                        st.rerun()
            else:
                target_slug = st.session_state["ai_staging_course"]
                df_cstage = pd.DataFrame(
                    [
                        {
                            "topic": r.get("topic", "General"),
                            "prompt": r.get("prompt", ""),
                            "answer": r.get("answer", ""),
                            "explanation": r.get("explanation", ""),
                            "difficulty": r.get("difficulty", "core"),
                        }
                        for r in staged_ai
                    ]
                )
                edited_cdf = st.data_editor(df_cstage, num_rows="dynamic", width="stretch", key="ai_course_editor")
                edited_crows = edited_cdf.fillna("").to_dict(orient="records")
                c_btn_cols = st.columns([1.8, 1.2])
                with c_btn_cols[0]:
                    if st.button(f"✓ Merge -> courses.{target_slug}", type="primary", width="stretch"):
                        report = storage.merge_course_cards(target_slug, edited_crows)
                        st.session_state["ai_staging_rows"] = []
                        st.session_state["ai_staging_notice"] = ""
                        st.success(f"+{report.added} added.")
                        st.rerun()
                with c_btn_cols[1]:
                    if st.button(tr(ui_lang, "discard_preview"), key="discard_course_stage", width="stretch"):
                        st.session_state["ai_staging_rows"] = []
                        st.session_state["ai_staging_notice"] = ""
                        st.rerun()


# ----------------------------------------------------------------------
# Page 4: Optional AI Chat (Gemini + ChatGPT + Local Ollama)
# ----------------------------------------------------------------------


def _render_ai_chat(
    storage: StudyHubStorage,
    state: dict[str, Any],
    ui_lang: str,
    lang_code: str,
    lang_meta: dict[str, Any],
    ai_config: AIConfig,
) -> None:
    ai_prefs = state["preferences"]["ai"]
    active_provider = ai_config.provider
    active_model = ai_config.active_model()

    render_page_header(
        title=tr(ui_lang, "chat_title"),
        subtitle=tr(ui_lang, "chat_subtitle"),
        right_badge=f"{PROVIDER_LABELS[active_provider]} · {active_model}",
    )

    sw_cols = st.columns([1.3, 1.3, 1.3, 1.1])
    with sw_cols[0]:
        if st.button(
            f"✦ Gemini ({ai_config.gemini_model})",
            key="chat_sw_gemini",
            type="primary" if active_provider == "gemini" else "secondary",
            width="stretch",
        ):
            ai_prefs["provider"] = "gemini"
            storage.save_state(state)
            st.rerun()
    with sw_cols[1]:
        if st.button(
            f"◈ ChatGPT ({ai_config.openai_model})",
            key="chat_sw_chatgpt",
            type="primary" if active_provider == "chatgpt" else "secondary",
            width="stretch",
        ):
            ai_prefs["provider"] = "chatgpt"
            storage.save_state(state)
            st.rerun()
    with sw_cols[2]:
        if st.button(
            f"⬡ Local Ollama ({ai_config.ollama_model})",
            key="chat_sw_ollama",
            type="primary" if active_provider == "ollama" else "secondary",
            width="stretch",
        ):
            ai_prefs["provider"] = "ollama"
            storage.save_state(state)
            st.rerun()
    with sw_cols[3]:
        if st.button(tr(ui_lang, "clear_chat_btn"), key="btn_clear_chat", width="stretch"):
            st.session_state["ai_chat_history"] = []
            st.rerun()

    persona_map = {
        "general": (
            f"You are a concise, clear study and language coach inside Study Hub. "
            f"Active study language: {lang_meta['name']} ({lang_code}). "
            "Answer in the language the user writes in, with practical examples."
        ),
        "register": (
            f"You specialize in {lang_meta['name']} vocabulary nuance, CEFR levels (A1-C1), "
            "register contrasts (daily_spoken vs formal_written vs business_economics), and phrasal verbs. "
            "Keep explanations crisp and structured."
        ),
        "quiz": (
            f"You are an interactive quiz coach for {lang_meta['name']} and university subjects. "
            "Ask concise practice questions (cloze or MCQ), give clear feedback, and keep responses compact."
        ),
    }
    persona_key = st.selectbox(
        tr(ui_lang, "assistant_mode"),
        options=["general", "register", "quiz"],
        format_func=lambda k: {
            "general": (
                f"Genel Dil & Ders Koçu ({lang_meta['name']})"
                if ui_lang == "tr"
                else f"General Language & Study Coach ({lang_meta['name']})"
            ),
            "register": (
                "Register, Nüans & Collocation Uzmanı"
                if ui_lang == "tr"
                else "Register, Nuance & Collocation Tutor"
            ),
            "quiz": "Mini Quiz & Örnek Cümle Pratiği" if ui_lang == "tr" else "Mini Quiz & Sentence Practice",
        }[k],
        key="ai_chat_persona",
    )

    missing_provider = ai_config.missing_key_provider()
    if missing_provider:
        st.info(tr(ui_lang, "chat_missing_key", provider=missing_provider))

    history: list[dict[str, str]] = st.session_state["ai_chat_history"]
    if not history:
        st.caption(tr(ui_lang, "chat_empty_hint"))

    for msg in history:
        role = msg.get("role", "assistant")
        with st.chat_message(role):
            st.markdown(msg.get("content", ""))
            if role == "assistant" and msg.get("meta"):
                st.caption(msg["meta"])

    user_prompt = st.chat_input(tr(ui_lang, "chat_input_ph"))
    if user_prompt:
        history.append({"role": "user", "content": user_prompt})
        with st.chat_message("user"):
            st.markdown(user_prompt)

        with st.chat_message("assistant"):
            with st.spinner("..."):
                resp = send_chat_message(
                    config=ai_config,
                    history=history[:-1],
                    user_message=user_prompt,
                    system_prompt=persona_map[persona_key],
                )
            st.markdown(resp.content)
            meta_label = (
                f"{PROVIDER_LABELS.get(resp.mode, resp.mode)} · {resp.model}"
                if resp.ok
                else f"Offline / Info · {resp.notice}"
            )
            st.caption(meta_label)

        history.append({"role": "assistant", "content": resp.content, "meta": meta_label})
        st.rerun()


# ----------------------------------------------------------------------
# Page 5: Strictly Isolated Course Modules
# ----------------------------------------------------------------------


def _render_course_modules(
    storage: StudyHubStorage,
    state: dict[str, Any],
    ui_lang: str,
    ai_config: AIConfig,
) -> None:
    courses = storage.list_courses()
    render_page_header(
        title=tr(ui_lang, "courses_title"),
        subtitle=tr(ui_lang, "courses_subtitle"),
        right_badge=tr(ui_lang, "courses_badge", n=len(courses)),
    )

    exp_label = (
        "Boş Ders Modülü Ekle (Ayrılan: genel_isletme, hukuka_giris, iktisada_giris)"
        if ui_lang == "tr"
        else "Add Empty Course Module Shell (Reserved: genel_isletme, hukuka_giris, iktisada_giris)"
    )
    with st.expander(exp_label, expanded=(len(courses) == 0)):
        st.code(
            'python -m src.scaffold course genel_isletme --title "Genel İşletme" --language tr --term "2026-Fall"\n'
            'python -m src.scaffold course hukuka_giris --title "Hukuka Giriş" --language tr --term "2026-Fall"\n'
            'python -m src.scaffold course iktisada_giris --title "İktisada Giriş" --language tr --term "2026-Fall"',
            language="bash",
        )
        with st.form("scaffold_course_form", clear_on_submit=True):
            fc = st.columns([1.4, 1.6, 0.8, 1.0])
            with fc[0]:
                c_slug = st.text_input("Course Slug", placeholder="genel_isletme")
            with fc[1]:
                c_title = st.text_input("Course Title", placeholder="Genel İşletme")
            with fc[2]:
                c_lang = st.text_input("Language", value="tr")
            with fc[3]:
                c_term = st.text_input("Term", placeholder="2026-Fall")
            create_shell = st.form_submit_button(
                "Boş Modül Oluştur" if ui_lang == "tr" else "Create Empty Module Shell",
                width="stretch",
            )
            if create_shell:
                if not c_slug.strip() or not c_title.strip():
                    st.error("Slug & title required.")
                else:
                    res = scaffold_course(BASE_DIR, c_slug, c_title, language=c_lang, term=c_term)
                    st.success(f"data/courses/{res['course_slug']}/ created.")
                    st.rerun()

    if not courses:
        return

    by_slug = {c["slug"]: c for c in courses}
    active_slug = st.selectbox(
        "Aktif Ders Modülü" if ui_lang == "tr" else "Active Course Namespace",
        options=list(by_slug.keys()),
        format_func=lambda s: f"{by_slug[s]['title']} (courses.{s} · {by_slug[s]['card_count']})",
    )
    course = storage.load_course(active_slug)
    if not course:
        return

    c_bucket = storage.ensure_namespace(state, "courses", active_slug)
    c_progress = c_bucket["progress"]
    c_cards = course["cards"]
    c_queue_ids = storage.get_review_queue_ids(
        state, "courses", active_slug, valid_card_ids={c["id"] for c in c_cards}
    )
    c_good = sum(1 for c in c_cards if (c_progress.get(c["id"]) or {}).get("rating") == "good")

    render_kpi_strip(
        [
            ("Ders Kartları" if ui_lang == "tr" else "Course Cards", str(len(c_cards)), f"courses.{active_slug}"),
            (tr(ui_lang, "kpi_mastered"), str(c_good), "isolated"),
            (tr(ui_lang, "kpi_queue"), str(len(c_queue_ids)), tr(ui_lang, "kpi_queue_sub")),
            ("Dil" if ui_lang == "tr" else "Language", course["language"].upper(), course["term"] or "Active"),
        ]
    )

    tab_study, tab_notes, tab_import = st.tabs(
        [
            "Kartlar & Tekrar Kuyruğu" if ui_lang == "tr" else "Flashcards & Review Queue",
            "Ders Notları (notes.md)" if ui_lang == "tr" else "Course Notes (notes.md)",
            "Ders Kartı İçe Aktar" if ui_lang == "tr" else "Import Course Cards",
        ]
    )

    with tab_study:
        if not c_cards:
            st.info("0 cards.")
        else:
            q_cols = st.columns([1.8, 1.4, 1.8])
            with q_cols[0]:
                queue_only = st.toggle(
                    f"Sadece Yanlış/Zor Kuyruğu ({len(c_queue_ids)})"
                    if ui_lang == "tr"
                    else f"Wrong-Answer Queue Only ({len(c_queue_ids)})",
                    key="course_queue_only",
                )
            with q_cols[2]:
                st.download_button(
                    tr(ui_lang, "quizlet_tsv_btn"),
                    data=export_course_to_quizlet_tsv(c_cards, include_explanation=True),
                    file_name=f"{active_slug}_quizlet.tsv",
                    mime="text/tab-separated-values",
                    width="stretch",
                )

            c_by_id = {c["id"]: c for c in c_cards}
            active_cards = [c_by_id[cid] for cid in c_queue_ids if cid in c_by_id] if queue_only else c_cards
            if not active_cards:
                st.success(tr(ui_lang, "queue_clear_msg"))
            else:
                c_idx = int(st.session_state.get("course_card_index", 0)) % len(active_cards)
                st.session_state["course_card_index"] = c_idx
                c_card = active_cards[c_idx]
                c_flipped = bool(st.session_state.get("course_card_flipped", False))

                render_course_flashcard(
                    card=c_card,
                    flipped=c_flipped,
                    position=c_idx + 1,
                    total=len(active_cards),
                    progress_record=c_progress.get(c_card["id"]),
                    course_title=course["title"],
                    ui_lang=ui_lang,
                )

                cn_cols = st.columns([1.2, 2.2, 1.2])
                with cn_cols[0]:
                    if st.button(tr(ui_lang, "prev_btn"), key="c_prev", width="stretch"):
                        st.session_state["course_card_index"] = (c_idx - 1) % len(active_cards)
                        st.session_state["course_card_flipped"] = False
                        st.rerun()
                with cn_cols[1]:
                    if st.button(tr(ui_lang, "flip_hide") if c_flipped else tr(ui_lang, "flip_show"), key="c_flip", type="primary", width="stretch"):
                        st.session_state["course_card_flipped"] = not c_flipped
                        st.rerun()
                with cn_cols[2]:
                    if st.button(tr(ui_lang, "next_btn"), key="c_next", width="stretch"):
                        st.session_state["course_card_index"] = (c_idx + 1) % len(active_cards)
                        st.session_state["course_card_flipped"] = False
                        st.rerun()

                cr_cols = st.columns(3)
                with cr_cols[0]:
                    if st.button(tr(ui_lang, "rate_again"), key="c_again", width="stretch"):
                        storage.record_rating(state, "courses", active_slug, c_card["id"], "again")
                        st.session_state["course_card_index"] = (c_idx + 1) % len(active_cards)
                        st.session_state["course_card_flipped"] = False
                        st.rerun()
                with cr_cols[1]:
                    if st.button(tr(ui_lang, "rate_hard"), key="c_hard", width="stretch"):
                        storage.record_rating(state, "courses", active_slug, c_card["id"], "hard")
                        st.session_state["course_card_index"] = (c_idx + 1) % len(active_cards)
                        st.session_state["course_card_flipped"] = False
                        st.rerun()
                with cr_cols[2]:
                    if st.button(tr(ui_lang, "rate_good"), key="c_good", width="stretch"):
                        storage.record_rating(state, "courses", active_slug, c_card["id"], "good")
                        if not queue_only:
                            st.session_state["course_card_index"] = (c_idx + 1) % len(active_cards)
                        st.session_state["course_card_flipped"] = False
                        st.rerun()

                mount_flashcard_interactions()

                with st.expander(tr(ui_lang, "ai_card_helper_exp"), expanded=False):
                    ca_cols = st.columns(2)
                    c_cache_key = f"course:{active_slug}:{c_card['id']}"
                    with ca_cols[0]:
                        if st.button("Kavramı Açıkla" if ui_lang == "tr" else "Explain Concept", key=f"c_ai_exp_{c_card['id']}", width="stretch"):
                            st.session_state["course_ai_output"][c_cache_key] = explain_or_practice_course_card(
                                ai_config, course["title"], c_card, mode_kind="explain"
                            )
                    with ca_cols[1]:
                        if st.button("Sınav MCQ Üret" if ui_lang == "tr" else "Generate Exam MCQs", key=f"c_ai_mcq_{c_card['id']}", width="stretch"):
                            st.session_state["course_ai_output"][c_cache_key] = explain_or_practice_course_card(
                                ai_config, course["title"], c_card, mode_kind="mcq"
                            )
                    c_ai_res = st.session_state["course_ai_output"].get(c_cache_key)
                    if c_ai_res is not None:
                        if c_ai_res.notice:
                            st.caption(f"Mode: `{c_ai_res.mode}` · {c_ai_res.notice}")
                        if c_ai_res.content:
                            st.markdown(c_ai_res.content)

    with tab_notes:
        edited_notes = st.text_area(f"data/courses/{active_slug}/notes.md", value=course["notes"], height=300)
        if st.button("Notları Kaydet" if ui_lang == "tr" else "Save Course Notes", type="primary"):
            storage.save_course_notes(active_slug, edited_notes)
            st.success("Saved.")

    with tab_import:
        c_fmt = st.radio("Format", options=["CSV", "JSON"], horizontal=True, key="course_imp_fmt")
        c_raw = st.text_area(f"Course {c_fmt}", height=160)
        if st.button("Onayla ve Birleştir" if ui_lang == "tr" else "Confirm & Merge", type="primary"):
            parsed = parse_course_csv(c_raw, active_slug) if c_fmt == "CSV" else parse_course_json(c_raw, active_slug)
            if parsed.errors:
                for err in parsed.errors:
                    st.warning(err)
            if parsed.rows:
                report = storage.merge_course_cards(active_slug, parsed.rows)
                st.success(f"+{report.added} added, {report.skipped_duplicates} skipped.")
                st.rerun()


# ----------------------------------------------------------------------
# Mandatory Auth Gate (Sidebar Hidden Until Authenticated)
# ----------------------------------------------------------------------


def _qp_str(name: str) -> str:
    """Safely read a single query parameter value as a stripped string."""
    val = st.query_params.get(name)
    if isinstance(val, list):
        return str(val[0] or "").strip() if val else ""
    return str(val or "").strip()


def _inject_auth_card_css() -> None:
    """Hide sidebar completely & center a sleek max-420px auth card."""
    st.html(
        "<style>"
        '[data-testid="stSidebar"],'
        '[data-testid="collapsedControl"],'
        '[data-testid="stSidebarCollapsedControl"]'
        "{display:none!important;}"
        ".block-container{"
        "max-width:420px!important;"
        "margin:0 auto!important;"
        "padding-top:4rem!important;"
        "padding-left:1rem!important;"
        "padding-right:1rem!important;"
        "}"
        '[data-testid="stVerticalBlockBorderWrapper"],'
        ".st-key-auth_gate_card{"
        "background:var(--sh-surface)!important;"
        "border:1px solid var(--sh-border-strong)!important;"
        "border-radius:14px!important;"
        "padding:1.35rem 1.35rem 1.15rem 1.35rem!important;"
        "box-shadow:var(--sh-shadow)!important;"
        "}"
        "</style>"
    )


def _render_password_reset_screen(sb_client: SupabaseSyncClient) -> None:
    """Automatic Turkish 'Yeni Şifre Belirle' screen for Supabase recovery redirects."""
    _inject_auth_card_css()

    url_code = _qp_str("code")
    url_token_hash = _qp_str("token_hash")
    url_access_token = _qp_str("access_token")
    if url_access_token:
        st.session_state["recovery_access_token"] = url_access_token

    session_token = str(st.session_state.get("recovery_access_token") or "").strip()

    # Bridge implicit-flow `#access_token=...` hash fragments into query params for Streamlit
    if not url_code and not url_token_hash and not session_token:
        st.iframe(
            "<script>"
            "(function(){"
            "try{"
            "var win=window.parent;"
            "var h=win.location.hash||'';"
            "if(!h||h.indexOf('access_token=')===-1)return;"
            "var p=new URLSearchParams(h.slice(1));"
            "var tok=p.get('access_token');"
            "if(!tok)return;"
            "var q=new URLSearchParams(win.location.search||'');"
            "q.set('mode','reset');"
            "q.set('access_token',tok);"
            "win.location.replace(win.location.pathname+'?'+q.toString());"
            "}catch(e){}"
            "})();"
            "</script>",
            height=1,
        )

    with st.container(border=True, key="auth_gate_card"):
        st.html(
            '<div class="sh-auth-header">'
            '<h1 class="sh-auth-title">Yeni Şifre Belirle</h1>'
            '<p class="sh-auth-sub">Hesabınız için en az 6 karakterli yeni bir şifre oluşturun.</p>'
            "</div>"
        )

        if not sb_client.config.configured:
            st.warning("Bulut kimlik doğrulama sistemi henüz yapılandırılmamış.")
            return

        if not url_code and not url_token_hash and not session_token:
            st.info(
                "Şifre sıfırlama bağlantınız doğrulanıyor. Bağlantı açılmazsa veya süresi dolduysa "
                "giriş ekranından yeni bir şifre sıfırlama bağlantısı isteyebilirsiniz."
            )

        with st.form("auth_reset_password_form", border=False):
            new_pass = st.text_input(
                "Yeni Şifre",
                type="password",
                key="reset_new_pass",
                placeholder="En az 6 karakter",
            )
            new_pass_confirm = st.text_input(
                "Yeni Şifre (Tekrar)",
                type="password",
                key="reset_new_pass_confirm",
                placeholder="Yeni şifrenizi tekrar girin",
            )
            if st.form_submit_button("Şifremi Güncelle", type="primary", width="stretch"):
                if not new_pass or not new_pass_confirm:
                    st.error("Lütfen yeni şifre alanlarının ikisini de doldurun.")
                elif new_pass != new_pass_confirm:
                    st.error("Girilen şifreler birbiriyle eşleşmiyor.")
                elif len(new_pass) < 6:
                    st.error("Şifre en az 6 karakter olmalıdır.")
                else:
                    active_tok = str(st.session_state.get("recovery_access_token") or "").strip()
                    exchange_err = ""
                    if not active_tok and url_code:
                        ex_res = sb_client.exchange_code_for_session(url_code, ui_lang="tr")
                        if ex_res.ok and ex_res.session and ex_res.session.access_token:
                            active_tok = ex_res.session.access_token
                            st.session_state["recovery_access_token"] = active_tok
                        else:
                            exchange_err = ex_res.message
                    elif not active_tok and url_token_hash:
                        ver_res = sb_client.verify_recovery_token_hash(url_token_hash, ui_lang="tr")
                        if ver_res.ok and ver_res.session and ver_res.session.access_token:
                            active_tok = ver_res.session.access_token
                            st.session_state["recovery_access_token"] = active_tok
                        else:
                            exchange_err = ver_res.message

                    if not active_tok:
                        st.error(
                            exchange_err
                            or "Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Lütfen yeni bir bağlantı isteyin."
                        )
                    else:
                        upd_res = sb_client.update_user_password(active_tok, new_pass, ui_lang="tr")
                        if upd_res.ok:
                            st.session_state["recovery_access_token"] = ""
                            st.session_state["supabase_session"] = None
                            st.session_state["sb_auth_mode"] = "login"
                            st.session_state["auth_flash_success"] = upd_res.message
                            st.query_params.clear()
                            st.rerun()
                        else:
                            st.error(upd_res.message)

        if st.button("Giriş Ekranına Dön", key="reset_back_to_login", type="secondary", width="stretch"):
            st.session_state["recovery_access_token"] = ""
            st.session_state["sb_auth_mode"] = "login"
            st.query_params.clear()
            st.rerun()


def _render_auth_gate(
    base_reader: StudyHubStorage,
    sb_client: SupabaseSyncClient,
    default_lang: str,
) -> None:
    ui_lang = "tr"
    _inject_auth_card_css()

    with st.container(border=True, key="auth_gate_card"):
        st.html(
            '<div class="sh-auth-header">'
            '<h1 class="sh-auth-title">◈ Study Hub</h1>'
            '<p class="sh-auth-sub">İlerlemenizi ve destelerinizi kaydetmek için giriş yapın.</p>'
            "</div>"
        )

        flash_msg = str(st.session_state.get("auth_flash_success") or "").strip()
        if flash_msg:
            st.success(flash_msg)
            st.session_state["auth_flash_success"] = ""

        if not sb_client.config.configured:
            st.warning("Bulut kimlik doğrulama sistemi henüz yapılandırılmamış.")
            return

        auth_mode = st.session_state.get("sb_auth_mode", "login")
        if auth_mode not in ("login", "signup"):
            auth_mode = "login"

        sw_cols = st.columns(2)
        with sw_cols[0]:
            if st.button(
                "Giriş Yap",
                key="auth_gate_mode_login",
                type="primary" if auth_mode == "login" else "secondary",
                width="stretch",
            ):
                if auth_mode != "login":
                    st.session_state["sb_auth_mode"] = "login"
                    st.rerun()
        with sw_cols[1]:
            if st.button(
                "Kayıt Ol",
                key="auth_gate_mode_signup",
                type="primary" if auth_mode == "signup" else "secondary",
                width="stretch",
            ):
                if auth_mode != "signup":
                    st.session_state["sb_auth_mode"] = "signup"
                    st.rerun()

        fallback_template = base_reader.load_state(default_language=default_lang)

        if auth_mode == "login":
            with st.form("auth_gate_login_form", border=False):
                in_email = st.text_input(
                    "E-posta",
                    key="auth_in_email",
                    placeholder="ornek@email.com",
                )
                in_pass = st.text_input(
                    "Şifre",
                    type="password",
                    key="auth_in_pass",
                    placeholder="••••••••",
                )
                if st.form_submit_button("Giriş Yap", type="primary", width="stretch"):
                    clean_in_email = (in_email or "").strip()
                    if not clean_in_email or not in_pass:
                        st.error("Lütfen e-posta ve şifre alanlarını doldurun.")
                    elif not is_valid_email(clean_in_email):
                        st.error("Lütfen geçerli bir e-posta adresi girin.")
                    else:
                        auth_res = sb_client.sign_in(clean_in_email, in_pass, ui_lang=ui_lang)
                        if auth_res.ok and auth_res.session:
                            _hydrate_cloud_state_for_session(
                                base_reader, sb_client, auth_res.session, default_lang, ui_lang=ui_lang
                            )
                            active_s = st.session_state["supabase_session"]
                            st.session_state["_logged_out_this_run"] = False
                            st.session_state["user_id"] = active_s.user_id
                            st.session_state["user_email"] = active_s.email
                            st.session_state["is_authenticated"] = True
                            st.session_state["_pending_cookie_action"] = (
                                "set",
                                active_s.user_id,
                                active_s.email,
                                active_s.access_token,
                                active_s.refresh_token,
                            )
                            st.rerun()
                        else:
                            st.error(auth_res.message)

            with st.expander("Şifremi Unuttum", expanded=False):
                with st.form("auth_forgot_password_form", border=False):
                    reset_email = st.text_input(
                        "Kayıtlı E-posta Adresiniz",
                        key="auth_forgot_email",
                        placeholder="ornek@email.com",
                    )
                    if st.form_submit_button("Şifre Sıfırlama Bağlantısı Gönder", type="secondary", width="stretch"):
                        clean_reset_email = (reset_email or "").strip()
                        if not is_valid_email(clean_reset_email):
                            st.error("Lütfen geçerli bir e-posta adresi girin.")
                        else:
                            rec_res = sb_client.reset_password_for_email(
                                clean_reset_email,
                                redirect_to=DEFAULT_RESET_REDIRECT_URL,
                                ui_lang="tr",
                            )
                            if rec_res.ok:
                                st.success(rec_res.message)
                            else:
                                st.error(rec_res.message)
        else:
            with st.form("auth_gate_signup_form", border=False):
                up_email = st.text_input(
                    "E-posta",
                    key="auth_up_email",
                    placeholder="ornek@email.com",
                )
                up_pass = st.text_input(
                    "Şifre",
                    type="password",
                    key="auth_up_pass",
                    placeholder="En az 6 karakter",
                )
                if st.form_submit_button("Kayıt Ol", type="primary", width="stretch"):
                    clean_up_email = (up_email or "").strip()
                    if not clean_up_email or not up_pass:
                        st.error("Lütfen e-posta ve şifre alanlarını doldurun.")
                    elif not is_valid_email(clean_up_email):
                        st.error("Lütfen geçerli bir e-posta adresi girin (ör. adiniz@ornek.com).")
                    elif len(up_pass) < 6:
                        st.error("Şifre en az 6 karakter olmalıdır.")
                    else:
                        reg_res = sb_client.sign_up(clean_up_email, up_pass, ui_lang=ui_lang)
                        if reg_res.ok and reg_res.session:
                            _hydrate_cloud_state_for_session(
                                base_reader, sb_client, reg_res.session, default_lang, ui_lang=ui_lang, is_new_signup=True
                            )
                            st.session_state["_logged_out_this_run"] = False
                            st.session_state["user_id"] = reg_res.session.user_id
                            st.session_state["user_email"] = reg_res.session.email
                            st.session_state["is_authenticated"] = True
                            st.session_state["_pending_cookie_action"] = (
                                "set",
                                reg_res.session.user_id,
                                reg_res.session.email,
                                reg_res.session.access_token,
                                reg_res.session.refresh_token,
                            )
                            st.rerun()
                        elif reg_res.ok and reg_res.needs_email_confirmation:
                            st.success(reg_res.message)
                        else:
                            st.error(reg_res.message)


# ----------------------------------------------------------------------
# Application Entrypoint
# ----------------------------------------------------------------------


def main() -> None:
    st.set_page_config(
        page_title="Study Hub",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_session_defaults()

    def _safe_app_secret(name: str) -> str:
        try:
            return str(st.secrets.get(name, "") or "")
        except Exception:
            return ""

    sb_config = SupabaseConfig.from_env_or_secrets(secret_getter=_safe_app_secret)
    sb_client = SupabaseSyncClient(sb_config)
    st.session_state["_active_sb_client"] = sb_client

    # 30-minute persistent browser cookie manager (keeps session open across F5 refreshes)
    cm = get_cookie_manager()
    _flush_pending_cookie_action(cm)

    # Automatic password reset route when arriving via email recovery link
    reset_mode = _qp_str("mode").lower() == "reset"
    if _qp_str("code") or _qp_str("token_hash") or reset_mode:
        apply_theme("light")
        _render_password_reset_screen(sb_client)
        return

    base_reader = StudyHubStorage(BASE_DIR)
    languages = base_reader.load_languages()
    default_lang = "en" if "en" in languages else next(iter(languages.keys()))

    # Auto-restore Supabase session from 30-minute cookie if session_state was reset by F5
    restore_session_from_cookie(cm, sb_client, base_reader, default_lang)
    sb_session = st.session_state.get("supabase_session")

    # Mandatory Auth Gate: hide sidebar & main app completely until authenticated
    if sb_session is None:
        apply_theme("light")
        _render_auth_gate(base_reader, sb_client, default_lang)
        return

    def _cloud_save_hook(clean_state: dict[str, Any]) -> None:
        st.session_state["cloud_state"] = clean_state
        active_sess = st.session_state.get("supabase_session")
        if active_sess is None or not sb_config.configured:
            return
        sync_res = sb_client.save_user_progress(active_sess, clean_state)
        if sync_res.session:
            if sync_res.session.access_token != active_sess.access_token:
                st.session_state["_pending_cookie_action"] = (
                    "set",
                    sync_res.session.user_id,
                    sync_res.session.email,
                    sync_res.session.access_token,
                    sync_res.session.refresh_token,
                )
            st.session_state["supabase_session"] = sync_res.session

    storage = StudyHubStorage(BASE_DIR, save_hook=_cloud_save_hook, persist_local=False)
    raw_cloud = st.session_state.get("cloud_state")
    if not isinstance(raw_cloud, dict):
        raw_cloud = base_reader.load_state(default_language=default_lang)
        st.session_state["cloud_state"] = raw_cloud
    state, _, _ = storage.migrate_state(raw_cloud, default_language=default_lang)
    st.session_state["cloud_state"] = state

    # Auto-resume today's saved study session checkpoint from Supabase once per browser load
    if not st.session_state.get("_session_hydrated"):
        saved_sess = state.get("active_session") or {}
        today_iso = datetime.now(timezone.utc).date().isoformat()
        if isinstance(saved_sess, dict) and str(saved_sess.get("date") or "") == today_iso:
            saved_mode = str(saved_sess.get("study_mode") or "")
            saved_act = str(saved_sess.get("activity_mode") or "")
            saved_idx = max(0, int(saved_sess.get("card_index") or 0))
            saved_done = max(0, int(saved_sess.get("completed_count") or 0))
            saved_total = max(0, int(saved_sess.get("total_count") or 0))
            if saved_done > 0 or saved_idx > 0:
                if saved_mode in STUDY_SCOPE_IDS:
                    st.session_state["study_mode"] = saved_mode
                if saved_act in ("flashcard", "typing", "quiz", "cloze"):
                    st.session_state["study_activity_mode"] = saved_act
                st.session_state["card_index"] = saved_idx
                st.session_state["session_completed_count"] = saved_done
                if isinstance(saved_sess.get("requeue_ids"), list):
                    st.session_state["session_requeue_ids"] = list(saved_sess["requeue_ids"])
                rem = max(0, saved_total - saved_done) if saved_total > 0 else 0
                st.session_state["resume_notice"] = (
                    f"Kaldığınız yerden devam ediliyor — bugün {saved_done} kart tamamlandı"
                    + (f", {rem} kart kaldı." if rem > 0 else ".")
                )
        st.session_state["_session_hydrated"] = True

    active_lang = state["preferences"].get("active_language", default_lang)
    if active_lang not in languages:
        active_lang = default_lang
        state["preferences"]["active_language"] = active_lang
        storage.save_state(state)

    apply_theme(state["preferences"].get("theme", "dark"))

    mtime_sig = _vocab_mtime_signature(storage, active_lang)
    entries = _load_vocab_cached(str(BASE_DIR), active_lang, mtime_sig)
    review_queue_ids = storage.get_review_queue_ids(
        state, "vocab", active_lang, valid_card_ids={e["id"] for e in entries}
    )

    ui_lang, active_lang, ai_config = _render_sidebar(
        storage=storage,
        state=state,
        languages=languages,
        active_lang=active_lang,
        review_queue_count=len(review_queue_ids),
        sb_client=sb_client,
        default_lang=default_lang,
    )
    lang_meta = languages[active_lang]
    page = st.session_state["nav_page"]

    if page == "study":
        _render_study_workspace(storage, state, ui_lang, active_lang, lang_meta, entries, ai_config)
    elif page == "library":
        _render_library_and_decks(storage, state, ui_lang, active_lang, lang_meta, entries, ai_config)
    elif page == "import_ai":
        _render_import_and_ai_studio(storage, state, ui_lang, active_lang, lang_meta, entries, ai_config)
    elif page == "ai_chat":
        _render_ai_chat(storage, state, ui_lang, active_lang, lang_meta, ai_config)
    elif page == "courses":
        _render_course_modules(storage, state, ui_lang, ai_config)


if __name__ == "__main__":
    main()
