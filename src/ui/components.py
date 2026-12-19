"""Reusable high-contrast flashcard, KPI, keyboard bridge, and SpeechSynthesis components."""

from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st

from src.i18n import group_label as i18n_group_label
from src.i18n import tr
from src.srs import (
    extract_card_details,
    format_interval_short,
    highlight_term_html,
    normalize_card_progress,
    status_label,
)
from src.ui.theme import get_palette


def _embed_html(markup: str, height: int) -> None:
    """Embed trusted local HTML/JS cleanly across Streamlit versions."""
    if hasattr(st, "iframe"):
        st.iframe(markup, height=max(1, int(height)))
    else:
        import streamlit.components.v1 as components

        components.html(markup, height=height)


def render_page_header(title: str, subtitle: str, right_badge: str = "") -> None:
    """Render a clean babader-inspired header with clear typographic hierarchy."""
    badge_html = (
        f'<span class="sh-pill sh-pill-accent">{html.escape(right_badge)}</span>' if right_badge else ""
    )
    markup = (
        '<div class="sh-page-header">'
        "<div>"
        f'<h1 class="sh-page-title">{html.escape(title)}</h1>'
        f'<p class="sh-page-sub">{html.escape(subtitle)}</p>'
        "</div>"
        f"<div>{badge_html}</div>"
        "</div>"
    )
    st.html(markup)


def render_kpi_strip(items: list[tuple[str, str, str]]) -> None:
    """Render 4 compact KPI metric cards."""
    cards_html = [
        (
            '<div class="sh-kpi-card">'
            f'<div class="sh-kpi-label">{html.escape(label)}</div>'
            f'<div class="sh-kpi-value">{html.escape(value)}</div>'
            f'<div class="sh-kpi-sub">{html.escape(sub)}</div>'
            "</div>"
        )
        for label, value, sub in items
    ]
    st.html(f'<div class="sh-kpi-grid">{"".join(cards_html)}</div>')


def _rating_badge_html(progress_record: dict[str, Any] | None, ui_lang: str = "tr") -> str:
    norm = normalize_card_progress(progress_record)
    st_name = norm["status"]
    interval = float(norm["interval"])
    lbl = html.escape(status_label(st_name, ui_lang=ui_lang))

    pills: list[str] = []
    if st_name == "new":
        pills.append(f'<span class="sh-pill">{lbl.upper()}</span>')
    elif st_name == "learning":
        pills.append(f'<span class="sh-pill sh-pill-again">{lbl} · &lt;10 dk</span>')
    elif st_name == "mastered":
        iv_txt = html.escape(format_interval_short(interval))
        pills.append(f'<span class="sh-pill sh-pill-good">{lbl} · {iv_txt}</span>')
    else:
        iv_txt = html.escape(format_interval_short(interval))
        pill_cls = "sh-pill-hard" if norm["rating"] == "hard" else ("sh-pill-easy" if norm["rating"] == "easy" else "sh-pill-accent")
        pills.append(f'<span class="sh-pill {pill_cls}">{lbl} · {iv_txt}</span>')

    if norm["is_leech"]:
        leech_txt = "⚠ Zorlanılan" if ui_lang == "tr" else "⚠ Leech"
        pills.append(f'<span class="sh-pill sh-pill-leech">{leech_txt}</span>')
    return "".join(pills)


def render_due_counter_strip(buckets: dict[str, int], ui_lang: str = "tr") -> None:
    """Render the 3 daily study counters (Yeni, Öğrenilecek, Bugün Tekrar Edilecek) + optional Leech."""
    leech_n = int(buckets.get("leech", 0))
    cls_extra = " has-leech" if leech_n > 0 else ""
    new_lbl = "Yeni" if ui_lang == "tr" else "New"
    learn_lbl = "Öğrenilecek" if ui_lang == "tr" else "Learning"
    due_lbl = "Bugün Tekrar Edilecek" if ui_lang == "tr" else "Due Today"
    leech_lbl = "⚠ Zorlanılan" if ui_lang == "tr" else "⚠ Leech"

    leech_html = (
        f'<div class="sh-due-card sh-due-leech">'
        f'<span class="sh-due-label">{leech_lbl}</span>'
        f'<span class="sh-due-num">{leech_n}</span>'
        f"</div>"
        if leech_n > 0
        else ""
    )
    st.html(
        f'<div class="sh-due-strip{cls_extra}">'
        f'<div class="sh-due-card sh-due-new"><span class="sh-due-label">{new_lbl}</span><span class="sh-due-num">{int(buckets.get("new", 0))}</span></div>'
        f'<div class="sh-due-card sh-due-learn"><span class="sh-due-label">{learn_lbl}</span><span class="sh-due-num">{int(buckets.get("learning", 0))}</span></div>'
        f'<div class="sh-due-card sh-due-today"><span class="sh-due-label">{due_lbl}</span><span class="sh-due-num">{int(buckets.get("due", 0))}</span></div>'
        f"{leech_html}"
        f"</div>"
    )


def render_session_progress_bar(
    completed: int,
    total: int,
    today_count: int = 0,
    daily_goal: int = 30,
    streak_days: int = 0,
    ui_lang: str = "tr",
) -> None:
    """Render a thin session completion bar with today's goal & streak indicator."""
    safe_total = max(1, int(total))
    safe_done = max(0, min(safe_total, int(completed)))
    pct = round((safe_done / safe_total) * 100.0, 1)
    left_txt = (
        f"<strong>{safe_done} / {int(total)}</strong> kart tamamlandı"
        if ui_lang == "tr"
        else f"<strong>{safe_done} / {int(total)}</strong> cards completed"
    )
    streak_txt = f"🔥 {int(streak_days)} gün" if ui_lang == "tr" else f"🔥 {int(streak_days)}d"
    goal_txt = f"Hedef: {int(today_count)}/{int(daily_goal)}" if ui_lang == "tr" else f"Goal: {int(today_count)}/{int(daily_goal)}"
    st.html(
        '<div class="sh-progress-wrap">'
        '<div class="sh-progress-meta">'
        f"<span>{left_txt}</span>"
        f"<span>{streak_txt} · {goal_txt}</span>"
        "</div>"
        '<div class="sh-progress-track">'
        f'<div class="sh-progress-fill" style="width:{pct}%;"></div>'
        "</div>"
        "</div>"
    )


def render_analytics_panel(analytics: dict[str, Any], ui_lang: str = "tr") -> None:
    """Render the Motivation & Progress Analytics panel (Streak, Goal, Mastery %, 7-day chart)."""
    streak = int(analytics.get("streak_days", 0))
    today_c = int(analytics.get("today_count", 0))
    goal = max(1, int(analytics.get("daily_goal", 30)))
    mastery_pct = float(analytics.get("mastery_pct", 0.0))
    buckets = analytics.get("buckets") or {}
    total = max(1, int(buckets.get("total", 0)))
    mastered_w = round((int(buckets.get("mastered", 0)) / total) * 100.0, 1)
    review_w = round((int(buckets.get("reviewing", 0)) / total) * 100.0, 1)
    learn_w = round((int(buckets.get("learning", 0)) / total) * 100.0, 1)
    days = analytics.get("last_7_days") or []
    max_day = max([int(d.get("count", 0)) for d in days] + [1])

    goal_pct = min(100, round((today_c / goal) * 100))
    bars_html = []
    for d in days:
        cnt = int(d.get("count", 0))
        h_pct = max(8, round((cnt / max_day) * 100)) if cnt > 0 else 6
        cls = "is-today" if d.get("is_today") else ("is-zero" if cnt == 0 else "")
        lbl_cls = "is-today" if d.get("is_today") else ""
        bars_html.append(
            '<div class="sh-bar-col">'
            f'<div class="sh-bar-val">{cnt}</div>'
            f'<div class="sh-bar-rect {cls}" style="height:{h_pct}%;"></div>'
            f'<div class="sh-bar-lbl {lbl_cls}">{html.escape(str(d.get("label", "")))}</div>'
            "</div>"
        )

    dist_sub = (
        f"Yeni {buckets.get('new', 0)} · Öğren. {buckets.get('learning', 0)} · Tekrar {buckets.get('reviewing', 0)} · Usta {buckets.get('mastered', 0)}"
        if ui_lang == "tr"
        else f"New {buckets.get('new', 0)} · Learn {buckets.get('learning', 0)} · Rev {buckets.get('reviewing', 0)} · Mast {buckets.get('mastered', 0)}"
    )
    k_streak = "Günlük Seri" if ui_lang == "tr" else "Daily Streak"
    s_streak = "üst üste gün" if ui_lang == "tr" else "consecutive days"
    k_goal = "Bugünkü Hedef" if ui_lang == "tr" else "Today's Goal"
    s_goal = f"%{goal_pct} tamamlandı" if ui_lang == "tr" else f"{goal_pct}% complete"
    k_mastery = "Genel Ustalık" if ui_lang == "tr" else "Overall Mastery"
    k_chart = "Son 7 Gün Çalışma Yoğunluğu" if ui_lang == "tr" else "Last 7 Days Activity"

    st.html(
        '<div class="sh-analytics-grid">'
        '<div class="sh-stat-tile">'
        f'<div class="sh-stat-k">{k_streak}</div>'
        f'<div class="sh-stat-v">🔥 {streak}</div>'
        f'<div class="sh-stat-s">{s_streak}</div>'
        "</div>"
        '<div class="sh-stat-tile">'
        f'<div class="sh-stat-k">{k_goal}</div>'
        f'<div class="sh-stat-v">{today_c} / {goal}</div>'
        f'<div class="sh-stat-s">{s_goal}</div>'
        "</div>"
        '<div class="sh-stat-tile">'
        f'<div class="sh-stat-k">{k_mastery}</div>'
        f'<div class="sh-stat-v">%{mastery_pct:.1f}</div>'
        '<div class="sh-mastery-bar">'
        f'<div class="sh-seg-mastered" style="width:{mastered_w}%;"></div>'
        f'<div class="sh-seg-reviewing" style="width:{review_w}%;"></div>'
        f'<div class="sh-seg-learning" style="width:{learn_w}%;"></div>'
        "</div>"
        f'<div class="sh-stat-s" style="margin-top:0.22rem;">{dist_sub}</div>'
        "</div>"
        '<div class="sh-stat-tile sh-stat-chart">'
        f'<div class="sh-stat-k">{k_chart}</div>'
        f'<div class="sh-chart-7d">{"".join(bars_html)}</div>'
        "</div>"
        "</div>"
    )


def render_vocab_flashcard(
    card: dict[str, Any],
    flipped: bool,
    position: int,
    total: int,
    progress_record: dict[str, Any] | None,
    deck_names: list[str],
    ui_lang: str = "tr",
    speech_locale: str = "en-US",
    speech_rate: float = 1.0,
    direction: str = "en_to_tr",
    example_seed: int | None = None,
) -> None:
    """Render a focused 3D-flippable vocabulary flashcard supporting EN→TR & TR→EN plus personal mnemonics."""
    raw_term = str(card.get("term") or "")
    term = html.escape(raw_term)
    level = html.escape(str(card.get("level") or "B1"))
    group_key = str(card.get("group") or "daily_spoken")
    g_label = html.escape(i18n_group_label(ui_lang, group_key))
    pos = html.escape(str(card.get("pos") or "unspecified"))
    meaning_en = html.escape(str(card.get("meaning") or card.get("meaning_en") or ""))
    raw_meaning_tr = str(card.get("meaning_tr") or "").strip()
    meaning_tr = html.escape(raw_meaning_tr)
    safe_locale = html.escape(str(speech_locale or "en-US"))
    rate_str = f"{max(0.5, min(1.8, float(speech_rate or 1.0))):.2f}"
    norm_prog = normalize_card_progress(progress_record)
    mnemonic_text = html.escape(str(norm_prog.get("mnemonic") or "").strip())

    details = extract_card_details(card, seed=example_seed)
    ipa_html = f'<span class="sh-ipa-badge">{html.escape(details["ipa"])}</span>' if details["ipa"] else ""
    speak_word_lbl = "🔊 Dinle" if ui_lang == "tr" else "🔊 Listen"
    word_tts_btn = (
        f'<button type="button" class="sh-tts-btn" data-sh-speak="{term}" '
        f'data-sh-locale="{safe_locale}" data-sh-rate="{rate_str}" data-sh-no-flip="true" '
        f'title="Sesli oku (A)">{speak_word_lbl}</button>'
    )

    deck_pills = "".join(
        f'<span class="sh-pill">{html.escape(name)}</span>' for name in deck_names[:3]
    )
    if len(deck_names) > 3:
        deck_pills += f'<span class="sh-pill">+{len(deck_names) - 3}</span>'

    dir_badge = "TR → EN" if direction == "tr_to_en" else "EN → TR"

    if not flipped:
        flip_hint = (
            'Çevirmek için karta tıkla veya <span class="sh-kbd">Space</span> / <span class="sh-kbd">Enter</span> tuşuna bas'
            if ui_lang == "tr"
            else 'Click this card or press <span class="sh-kbd">Space</span> / <span class="sh-kbd">Enter</span> to flip'
        )
        if direction == "tr_to_en":
            prompt_html = meaning_tr if meaning_tr else (meaning_en or term)
            first_letter = (raw_term[0] + " " + " ".join("_" for _ in raw_term[1:])) if raw_term else ""
            hint_lines = []
            if meaning_en:
                hint_lines.append(f"<div>{meaning_en}</div>")
            if first_letter:
                hint_lines.append(f'<div style="margin-top:0.25rem;"><strong>İlk Harf:</strong> <code>{html.escape(first_letter)}</code></div>')
            hint_block = (
                '<details class="sh-hint-box" data-sh-no-flip="true">'
                '<summary data-sh-no-flip="true">💡 İpucu / İngilizce Tanımı Göster</summary>'
                f'<div class="sh-hint-body" data-sh-no-flip="true">{"".join(hint_lines)}</div>'
                "</details>"
                if hint_lines
                else ""
            )
            body_html = (
                '<div class="sh-card-center">'
                f'<div class="sh-term" style="font-size:1.7rem;">{prompt_html}</div>'
                f"{hint_block}"
                f'<div class="sh-flip-hint">{flip_hint}</div>'
                "</div>"
            )
        else:
            hint_block = (
                '<details class="sh-hint-box" data-sh-no-flip="true">'
                f'<summary data-sh-no-flip="true">💡 {"İpucu / İngilizce Tanımı Göster" if ui_lang == "tr" else "Show Hint / English Definition"}</summary>'
                f'<div class="sh-hint-body" data-sh-no-flip="true">{meaning_en}</div>'
                "</details>"
                if meaning_en
                else ""
            )
            body_html = (
                '<div class="sh-card-center">'
                f'<div class="sh-term">{term}</div>'
                f'<div class="sh-front-inline-row">{ipa_html}{word_tts_btn}</div>'
                f"{hint_block}"
                f'<div class="sh-flip-hint">{flip_hint}</div>'
                "</div>"
            )
        face_cls = "sh-face-front"
    else:
        tr_heading = (
            f'<div class="sh-tr-meaning">{meaning_tr}</div>'
            if meaning_tr
            else (
                '<div class="sh-tr-meaning" style="font-size:1rem;opacity:0.75;">'
                + ("Türkçe karşılık henüz eklenmedi" if ui_lang == "tr" else "Turkish translation not added yet")
                + "</div>"
            )
        )
        expl_text = html.escape(details["clean_explanation_tr"])
        tr_expl_block = (
            f'<div class="sh-notes-text" style="margin-bottom:0.42rem;">{expl_text}</div>'
            if expl_text
            else ""
        )
        en_def_block = (
            f'<div class="sh-section-label">{"İNGİLİZCE AÇIKLAMA / TANIM" if ui_lang == "tr" else "ENGLISH DEFINITION"}</div>'
            f'<div class="sh-en-def-box">{meaning_en}</div>'
            if meaning_en
            else ""
        )

        examples_html_parts: list[str] = []
        for ex_sent in details["examples"]:
            safe_ex_attr = html.escape(ex_sent)
            highlighted = highlight_term_html(ex_sent, raw_term)
            examples_html_parts.append(
                '<div class="sh-example-box">'
                '<div class="sh-example-row">'
                f'<div class="sh-example-text">{highlighted}</div>'
                f'<button type="button" class="sh-tts-btn sh-tts-mini" data-sh-speak="{safe_ex_attr}" '
                f'data-sh-locale="{safe_locale}" data-sh-rate="{rate_str}" data-sh-no-flip="true" '
                'title="Örneği sesli oku">🔊</button>'
                "</div>"
                "</div>"
            )
        example_block = (
            f'<div class="sh-section-label">{"ÖRNEK CÜMLELER" if len(examples_html_parts) > 1 else "ÖRNEK CÜMLE"}</div>'
            + "".join(examples_html_parts)
            if examples_html_parts
            else ""
        )

        rel_blocks: list[str] = []
        if details["synonyms"]:
            chips = "".join(f'<span class="sh-rel-chip">{html.escape(s)}</span>' for s in details["synonyms"])
            rel_blocks.append(f'<div class="sh-section-label">EŞ ANLAMLILAR</div><div class="sh-rel-group">{chips}</div>')
        if details["antonyms"]:
            chips = "".join(f'<span class="sh-rel-chip">{html.escape(a)}</span>' for a in details["antonyms"])
            rel_blocks.append(f'<div class="sh-section-label">ZIT ANLAMLILAR</div><div class="sh-rel-group">{chips}</div>')
        if details["collocations"]:
            chips = "".join(f'<span class="sh-rel-chip">{html.escape(c)}</span>' for c in details["collocations"])
            rel_blocks.append(f'<div class="sh-section-label">YAYGIN KULLANIMLAR</div><div class="sh-rel-group">{chips}</div>')

        mnemonic_block = (
            '<div class="sh-mnemonic-box">'
            '<div class="sh-section-label" style="margin-top:0;color:var(--sh-easy);">🧠 KİŞİSEL NOT / HAFIZA İPUCU</div>'
            f'<div>{mnemonic_text}</div>'
            "</div>"
            if mnemonic_text
            else ""
        )

        rem_notes = html.escape(details["remaining_notes"])
        notes_block = (
            f'<div class="sh-section-label">{html.escape(tr(ui_lang, "fc_notes"))}</div>'
            f'<div class="sh-notes-text">{rem_notes}</div>'
            if rem_notes
            else ""
        )
        body_html = (
            '<div class="sh-back-scroll">'
            '<div class="sh-back-head">'
            f'<div class="sh-back-term" style="margin:0;">{term}</div>'
            f"{ipa_html}{word_tts_btn}"
            "</div>"
            f"{tr_heading}"
            f"{tr_expl_block}"
            f"{mnemonic_block}"
            f"{en_def_block}"
            f"{example_block}"
            f'{"".join(rel_blocks)}'
            f"{notes_block}"
            "</div>"
        )
        face_cls = "sh-face-back"

    footer_left = (
        f'<span>{html.escape(tr(ui_lang, "fc_decks"))}: {deck_pills}</span>'
        if deck_pills
        else f'<span>{html.escape(tr(ui_lang, "fc_no_deck"))}</span>'
    )
    pos_prefix = html.escape(tr(ui_lang, "pos_prefix"))
    card_html = (
        '<div class="sh-card-scene">'
        f'<div class="sh-flashcard sh-flashcard-3d {face_cls}" data-sh-flippable="true" title="Çevirmek için tıkla veya Space/Enter">'
        '<div class="sh-card-top">'
        '<div class="sh-pill-row">'
        f'<span class="sh-pill sh-pill-accent">{level}</span>'
        f'<span class="sh-pill">{g_label}</span>'
        f'<span class="sh-pill">{pos_prefix}: {pos}</span>'
        f'<span class="sh-pill">{dir_badge}</span>'
        f"{_rating_badge_html(progress_record, ui_lang=ui_lang)}"
        "</div>"
        f'<div class="sh-counter">{position} / {total}</div>'
        "</div>"
        f"{body_html}"
        '<div class="sh-card-footer">'
        f"<div>{footer_left}</div>"
        "<div>"
        '<span class="sh-kbd">Space</span> Çevir &nbsp;'
        '<span class="sh-kbd">1-4</span> Puanla &nbsp;'
        '<span class="sh-kbd">A</span> Ses &nbsp;'
        '<span class="sh-kbd">Z</span> Geri Al'
        "</div>"
        "</div>"
        "</div>"
        "</div>"
    )
    st.html(card_html)


def render_course_flashcard(
    card: dict[str, Any],
    flipped: bool,
    position: int,
    total: int,
    progress_record: dict[str, Any] | None,
    course_title: str,
    ui_lang: str = "en",
) -> None:
    """Render an isolated university course flashcard."""
    topic = html.escape(str(card.get("topic") or "General"))
    difficulty = html.escape(str(card.get("difficulty") or "core").upper())
    prompt = html.escape(str(card.get("prompt") or ""))
    answer = html.escape(str(card.get("answer") or ""))
    explanation = html.escape(str(card.get("explanation") or ""))

    if not flipped:
        body_html = (
            '<div class="sh-card-center">'
            f'<div class="sh-term-course">{prompt}</div>'
            '<div class="sh-flip-hint">'
            f'{html.escape(tr(ui_lang, "fc_flip_hint"))} <span class="sh-kbd">Space</span> '
            f'{html.escape(tr(ui_lang, "fc_flip_hint_end"))}'
            "</div>"
            "</div>"
        )
    else:
        expl_block = (
            f'<div class="sh-section-label">{html.escape(tr(ui_lang, "fc_notes"))}</div>'
            f'<div class="sh-example-box">{explanation}</div>'
            if explanation
            else ""
        )
        body_html = (
            '<div class="sh-back-body">'
            '<div class="sh-section-label">Prompt</div>'
            f'<div class="sh-notes-text">{prompt}</div>'
            f'<div class="sh-section-label">{html.escape(tr(ui_lang, "fc_meaning"))}</div>'
            f'<div class="sh-meaning">{answer}</div>'
            f"{expl_block}"
            "</div>"
        )

    course_card_html = (
        '<div class="sh-flashcard" data-sh-flippable="true" title="Click or press Space to flip">'
        '<div class="sh-card-top">'
        '<div class="sh-pill-row">'
        f'<span class="sh-pill sh-pill-accent">{html.escape(course_title)}</span>'
        f'<span class="sh-pill">{topic}</span>'
        f'<span class="sh-pill">{difficulty}</span>'
        f"{_rating_badge_html(progress_record, ui_lang=ui_lang)}"
        "</div>"
        f'<div class="sh-counter">{position} / {total}</div>'
        "</div>"
        f"{body_html}"
        '<div class="sh-card-footer">'
        "<span>Isolated course namespace</span>"
        "<div>"
        f'<span class="sh-kbd">Space</span> {html.escape(tr(ui_lang, "fc_kbd_flip"))} &nbsp;'
        f'<span class="sh-kbd">1</span> {html.escape(tr(ui_lang, "fc_kbd_again"))} &nbsp;'
        f'<span class="sh-kbd">2</span> {html.escape(tr(ui_lang, "fc_kbd_hard"))} &nbsp;'
        f'<span class="sh-kbd">3</span> {html.escape(tr(ui_lang, "fc_kbd_good"))}'
        "</div>"
        "</div>"
        "</div>"
    )
    st.html(course_card_html)


def mount_flashcard_interactions(
    term: str = "",
    speech_locale: str = "en-US",
    speech_rate: float = 1.0,
    enable_shortcuts: bool = True,
    autoplay: bool = False,
    autoplay_key: str = "",
) -> None:
    """Attach deduplicated 3D flip click, inline TTS, autoplay, and keyboard shortcuts."""
    safe_term = json.dumps(term or "").replace("</", "<\\/")
    safe_locale = json.dumps(speech_locale or "en-US").replace("</", "<\\/")
    safe_ap_key = json.dumps(autoplay_key or "").replace("</", "<\\/")
    rate_val = max(0.5, min(1.8, float(speech_rate or 1.0)))
    sc_flag = "true" if enable_shortcuts else "false"
    ap_flag = "true" if autoplay else "false"
    _embed_html(
        f"""
        <script>
        (function() {{
          const parentWin = window.parent;
          const doc = parentWin.document;
          const CURRENT_TERM = {safe_term};
          const CURRENT_LOCALE = {safe_locale};
          const CURRENT_RATE = {rate_val};
          const ENABLE_SC = {sc_flag};
          const AUTOPLAY = {ap_flag};
          const AUTOPLAY_KEY = {safe_ap_key};

          parentWin.__shSpeak = function(text, locale, rate) {{
            if (!text) return;
            const synth = parentWin.speechSynthesis || window.speechSynthesis;
            if (!synth) return;
            try {{
              synth.cancel();
              const utter = new SpeechSynthesisUtterance(text);
              const loc = locale || CURRENT_LOCALE || 'en-US';
              utter.lang = loc;
              utter.rate = Math.max(0.5, Math.min(1.8, parseFloat(rate || CURRENT_RATE || 1.0)));
              const voices = synth.getVoices() || [];
              const prefix = loc.split('-')[0].toLowerCase();
              const match = voices.find((v) => (v.lang || '').toLowerCase() === loc.toLowerCase())
                || voices.find((v) => (v.lang || '').toLowerCase().startsWith(prefix));
              if (match) utter.voice = match;
              synth.speak(utter);
            }} catch (err) {{}}
          }};

          if (AUTOPLAY && CURRENT_TERM && AUTOPLAY_KEY && parentWin.__shLastAutoplayKey !== AUTOPLAY_KEY) {{
            parentWin.__shLastAutoplayKey = AUTOPLAY_KEY;
            setTimeout(() => parentWin.__shSpeak(CURRENT_TERM, CURRENT_LOCALE, CURRENT_RATE), 180);
          }}

          function findByKey(keyCls) {{
            return doc.querySelector('.' + keyCls + ' button');
          }}
          function findButton(matchFn) {{
            const buttons = Array.from(doc.querySelectorAll('button'));
            return buttons.find((btn) => matchFn((btn.innerText || '').trim()));
          }}
          function triggerFlip() {{
            const flipBtn = findByKey('st-key-btn_flip_card') || findButton((t) =>
              t.includes('Flip Card') || t.includes('Show Front') || t.includes('Kartı Çevir') || t.includes('Ön Yüze Dön')
            );
            if (!flipBtn) return;
            const cardEl = doc.querySelector('.sh-flashcard-3d');
            if (cardEl) {{
              cardEl.classList.add('sh-flipping-out');
              setTimeout(() => flipBtn.click(), 110);
            }} else {{
              flipBtn.click();
            }}
          }}

          if (parentWin.__shKeyHandler) {{
            doc.removeEventListener('keydown', parentWin.__shKeyHandler);
          }}
          parentWin.__shKeyHandler = function(e) {{
            const active = doc.activeElement;
            const tag = active && active.tagName ? active.tagName.toLowerCase() : '';
            if (tag === 'input' || tag === 'textarea' || tag === 'select' || (active && active.isContentEditable)) {{
              return;
            }}
            if (e.metaKey || e.ctrlKey || e.altKey) return;
            if (!ENABLE_SC) return;

            if (e.code === 'Space' || e.key === ' ') {{
              e.preventDefault();
              triggerFlip();
            }} else if (e.key === 'Enter' && tag !== 'button' && tag !== 'a' && tag !== 'summary') {{
              const flipBtn = findByKey('st-key-btn_flip_card');
              if (flipBtn) {{
                e.preventDefault();
                triggerFlip();
              }}
            }} else if (e.key === '1') {{
              const btn = findByKey('st-key-btn_rate_again') || findButton((t) => t.startsWith('1 · '));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === '2') {{
              const btn = findByKey('st-key-btn_rate_hard') || findButton((t) => t.startsWith('2 · '));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === '3') {{
              const btn = findByKey('st-key-btn_rate_good') || findButton((t) => t.startsWith('3 · '));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === '4') {{
              const btn = findByKey('st-key-btn_rate_easy') || findButton((t) => t.startsWith('4 · '));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === 'a' || e.key === 'A') {{
              e.preventDefault();
              parentWin.__shSpeak(CURRENT_TERM, CURRENT_LOCALE, CURRENT_RATE);
            }} else if (e.key === 'z' || e.key === 'Z') {{
              const btn = findByKey('st-key-btn_undo_rating');
              if (btn && !btn.disabled) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === 'ArrowLeft') {{
              const btn = findByKey('st-key-btn_prev_card') || findButton((t) => t.includes('Prev') || t.includes('Önceki'));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }} else if (e.key === 'ArrowRight') {{
              const btn = findByKey('st-key-btn_next_card') || findButton((t) => t.includes('Next') || t.includes('Sonraki'));
              if (btn) {{ e.preventDefault(); btn.click(); }}
            }}
          }};
          doc.addEventListener('keydown', parentWin.__shKeyHandler);

          if (parentWin.__shCardClickHandler) {{
            doc.removeEventListener('click', parentWin.__shCardClickHandler);
          }}
          parentWin.__shCardClickHandler = function(e) {{
            const ttsBtn = e.target && e.target.closest ? e.target.closest('[data-sh-speak]') : null;
            if (ttsBtn) {{
              e.preventDefault();
              e.stopPropagation();
              parentWin.__shSpeak(
                ttsBtn.getAttribute('data-sh-speak') || '',
                ttsBtn.getAttribute('data-sh-locale') || CURRENT_LOCALE,
                ttsBtn.getAttribute('data-sh-rate') || CURRENT_RATE
              );
              return;
            }}
            if (!ENABLE_SC) return;
            if (e.target && e.target.closest && e.target.closest('[data-sh-no-flip="true"], details, summary')) {{
              return;
            }}
            const cardEl = e.target && e.target.closest ? e.target.closest('[data-sh-flippable="true"]') : null;
            if (!cardEl) return;
            const sel = parentWin.getSelection ? parentWin.getSelection().toString() : '';
            if (sel && sel.trim().length > 0) return;
            triggerFlip();
          }};
          doc.addEventListener('click', parentWin.__shCardClickHandler);
        }})();
        </script>
        """,
        height=1,
    )


def render_speech_bar(
    term: str,
    example: str,
    locale: str,
    speech_rate: float,
    theme_name: str,
    ui_lang: str = "en",
) -> None:
    """Render an offline browser SpeechSynthesis audio bar for words and examples."""
    p = get_palette(theme_name)
    safe_term = json.dumps(term or "").replace("</", "<\\/")
    safe_example = json.dumps(example or "").replace("</", "<\\/")
    safe_locale = json.dumps(locale or "en-US").replace("</", "<\\/")
    rate_val = max(0.5, min(1.8, float(speech_rate or 1.0)))
    has_example = bool((example or "").strip())
    disabled_attr = "" if has_example else "disabled"

    lbl_word = html.escape(tr(ui_lang, "speech_word"))
    lbl_example = html.escape(tr(ui_lang, "speech_example"))
    lbl_stop = html.escape(tr(ui_lang, "speech_stop"))

    _embed_html(
        f"""
        <!DOCTYPE html>
        <html>
        <head>
        <style>
          * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: Inter, system-ui, sans-serif; }}
          body {{ background: transparent; color: {p['text']}; }}
          .bar {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            background: {p['surface']};
            border: 1px solid {p['border']};
            border-radius: 10px;
            padding: 7px 12px;
          }}
          .controls {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
          }}
          button {{
            background: {p['input_bg']};
            color: {p['input_text']};
            border: 1px solid {p['border_strong']};
            border-radius: 7px;
            padding: 5px 11px;
            font-size: 12.5px;
            font-weight: 600;
            cursor: pointer;
            transition: border-color 120ms ease;
          }}
          button:hover:not(:disabled) {{
            border-color: {p['accent']};
          }}
          button:disabled {{
            opacity: 0.42;
            cursor: not-allowed;
          }}
          .meta {{
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 11.5px;
            color: {p['text_muted']};
          }}
        </style>
        </head>
        <body>
          <div class="bar">
            <div class="controls">
              <button id="btnWord" type="button">{lbl_word}</button>
              <button id="btnExample" type="button" {disabled_attr}>{lbl_example}</button>
              <button id="btnStop" type="button">{lbl_stop}</button>
            </div>
            <div class="meta" id="status">{html.escape(locale)} · {rate_val:.2f}×</div>
          </div>
          <script>
            const TERM = {safe_term};
            const EXAMPLE = {safe_example};
            const LOCALE = {safe_locale};
            const RATE = {rate_val};
            const statusEl = document.getElementById('status');

            function speakText(text) {{
              if (!text) return;
              if (!('speechSynthesis' in window)) {{
                statusEl.textContent = 'SpeechSynthesis unavailable';
                return;
              }}
              window.speechSynthesis.cancel();
              const utter = new SpeechSynthesisUtterance(text);
              utter.lang = LOCALE;
              utter.rate = RATE;
              const voices = window.speechSynthesis.getVoices() || [];
              const prefix = LOCALE.split('-')[0].toLowerCase();
              const match = voices.find(v => (v.lang || '').toLowerCase() === LOCALE.toLowerCase())
                || voices.find(v => (v.lang || '').toLowerCase().startsWith(prefix));
              if (match) utter.voice = match;
              utter.onstart = () => {{ statusEl.textContent = 'Speaking · ' + RATE.toFixed(2) + '×'; }};
              utter.onend = () => {{ statusEl.textContent = LOCALE + ' · ' + RATE.toFixed(2) + '×'; }};
              utter.onerror = () => {{ statusEl.textContent = LOCALE + ' · ' + RATE.toFixed(2) + '×'; }};
              window.speechSynthesis.speak(utter);
            }}

            document.getElementById('btnWord').addEventListener('click', () => speakText(TERM));
            document.getElementById('btnExample').addEventListener('click', () => speakText(EXAMPLE));
            document.getElementById('btnStop').addEventListener('click', () => {{
              if ('speechSynthesis' in window) window.speechSynthesis.cancel();
              statusEl.textContent = LOCALE + ' · ' + RATE.toFixed(2) + '×';
            }});
          </script>
        </body>
        </html>
        """,
        height=52,
    )


def render_activity_heatmap(heatmap_data: dict[str, Any]) -> None:
    """Render a GitHub-style 90-day study intensity heatmap with Turkish tooltips."""
    days = heatmap_data.get("days") or []
    total_reviews = int(heatmap_data.get("total_reviews", 0))
    active_days = int(heatmap_data.get("active_days", 0))
    cells_html: list[str] = []
    for d in days:
        lv = max(0, min(4, int(d.get("level", 0))))
        today_cls = " is-today" if d.get("is_today") else ""
        cnt = int(d.get("count", 0))
        lbl = html.escape(str(d.get("date_label") or d.get("iso") or ""))
        title = f"{lbl}: {cnt} kart çalışıldı"
        cells_html.append(f'<div class="sh-hm-cell sh-hm-lv{lv}{today_cls}" title="{title}"></div>')

    st.html(
        '<div class="sh-hm-wrap">'
        '<div class="sh-hm-head">'
        '<span><strong>Son 90 Günlük Çalışma Isı Haritası</strong></span>'
        f'<span><strong>{total_reviews}</strong> toplam kart · <strong>{active_days}</strong> aktif gün</span>'
        "</div>"
        f'<div class="sh-hm-grid">{"".join(cells_html)}</div>'
        '<div class="sh-hm-legend">'
        '<span>Az</span>'
        '<span class="sh-hm-cell sh-hm-lv0"></span>'
        '<span class="sh-hm-cell sh-hm-lv1"></span>'
        '<span class="sh-hm-cell sh-hm-lv2"></span>'
        '<span class="sh-hm-cell sh-hm-lv3"></span>'
        '<span class="sh-hm-cell sh-hm-lv4"></span>'
        '<span>Çok</span>'
        "</div>"
        "</div>"
    )


def render_hands_free_player(
    cards: list[dict[str, Any]],
    speech_locale: str = "en-US",
    speech_rate: float = 1.0,
    pause_seconds: int = 3,
    include_example: bool = False,
    theme_name: str = "dark",
) -> None:
    """Render an offline Hands-Free (Yürüyüş) Audio Loop player via SpeechSynthesis."""
    p = get_palette(theme_name)
    payload_cards = [
        {
            "term": str(c.get("term") or "").strip(),
            "tr": str(c.get("meaning_tr") or c.get("meaning") or "").strip(),
            "example": str(c.get("example") or "").strip(),
        }
        for c in cards
        if str(c.get("term") or "").strip()
    ]
    safe_cards = json.dumps(payload_cards, ensure_ascii=False).replace("</", "<\\/")
    safe_locale = json.dumps(speech_locale or "en-US").replace("</", "<\\/")
    rate_val = max(0.5, min(1.8, float(speech_rate or 1.0)))
    pause_ms = max(1, min(15, int(pause_seconds or 3))) * 1000
    inc_ex_js = "true" if include_example else "false"

    _embed_html(
        f"""
        <!DOCTYPE html>
        <html>
        <head>
        <style>
          * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: Inter, system-ui, sans-serif; }}
          body {{ background: transparent; color: {p['text']}; }}
          .wrap {{
            background: {p['surface']};
            border: 1px solid {p['border_strong']};
            border-radius: 12px;
            padding: 12px 14px;
            display: flex;
            flex-direction: column;
            gap: 9px;
          }}
          .top {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 12px;
            color: {p['text_muted']};
          }}
          .stage {{
            background: {p['surface_alt']};
            border: 1px solid {p['border']};
            border-radius: 10px;
            padding: 12px 14px;
            text-align: center;
            min-height: 82px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            gap: 4px;
          }}
          .term {{ font-size: 20px; font-weight: 700; color: {p['text']}; }}
          .tr {{ font-size: 14px; font-weight: 600; color: {p['accent_text']}; min-height: 18px; }}
          .bar-track {{
            width: 100%; height: 5px; border-radius: 999px;
            background: {p['surface_alt']}; overflow: hidden;
            border: 1px solid {p['border']};
          }}
          .bar-fill {{
            height: 100%; width: 0%;
            background: {p['accent']};
            transition: width 150ms linear;
          }}
          .controls {{
            display: flex; align-items: center; gap: 7px; flex-wrap: wrap;
          }}
          button {{
            background: {p['input_bg']};
            color: {p['input_text']};
            border: 1px solid {p['border_strong']};
            border-radius: 8px;
            padding: 6px 12px;
            font-size: 12.5px;
            font-weight: 600;
            cursor: pointer;
          }}
          button.primary {{
            background: {p['accent']};
            color: #111827;
            border-color: {p['accent']};
          }}
          label.loop {{
            margin-left: auto;
            font-size: 12px;
            color: {p['text_muted']};
            display: flex;
            align-items: center;
            gap: 4px;
            cursor: pointer;
          }}
        </style>
        </head>
        <body>
          <div class="wrap">
            <div class="top">
              <span id="status">Hazır — Başlat'a dokunarak eller serbest dinleyin</span>
              <span id="counter">0 / {len(payload_cards)}</span>
            </div>
            <div class="stage">
              <div class="term" id="termTxt">—</div>
              <div class="tr" id="trTxt">İngilizce → bekleme ({int(pause_seconds)} sn) → Türkçe</div>
            </div>
            <div class="bar-track"><div class="bar-fill" id="barFill"></div></div>
            <div class="controls">
              <button type="button" class="primary" id="btnStart">▶ Başlat</button>
              <button type="button" id="btnPause">⏸ Duraklat</button>
              <button type="button" id="btnNext">⏭ Sonraki</button>
              <button type="button" id="btnStop">⏹ Durdur</button>
              <label class="loop"><input type="checkbox" id="chkLoop" checked /> Döngü</label>
            </div>
          </div>
          <script>
            const CARDS = {safe_cards};
            const LOCALE = {safe_locale};
            const RATE = {rate_val};
            const PAUSE_MS = {pause_ms};
            const INC_EX = {inc_ex_js};

            let idx = 0;
            let running = false;
            let paused = false;
            let timer = null;
            let tickTimer = null;

            const statusEl = document.getElementById('status');
            const counterEl = document.getElementById('counter');
            const termEl = document.getElementById('termTxt');
            const trEl = document.getElementById('trTxt');
            const barEl = document.getElementById('barFill');
            const chkLoop = document.getElementById('chkLoop');

            function clearTimers() {{
              if (timer) {{ clearTimeout(timer); timer = null; }}
              if (tickTimer) {{ clearInterval(tickTimer); tickTimer = null; }}
            }}

            function speakPromise(text, lang) {{
              return new Promise((resolve) => {{
                if (!text || !('speechSynthesis' in window) || !running || paused) {{
                  resolve(); return;
                }}
                try {{
                  window.speechSynthesis.cancel();
                  const u = new SpeechSynthesisUtterance(text);
                  u.lang = lang;
                  u.rate = RATE;
                  const voices = window.speechSynthesis.getVoices() || [];
                  const pref = lang.split('-')[0].toLowerCase();
                  const match = voices.find((v) => (v.lang || '').toLowerCase() === lang.toLowerCase())
                    || voices.find((v) => (v.lang || '').toLowerCase().startsWith(pref));
                  if (match) u.voice = match;
                  let done = false;
                  const finish = () => {{ if (!done) {{ done = true; resolve(); }} }};
                  u.onend = finish;
                  u.onerror = finish;
                  setTimeout(finish, Math.max(3500, text.length * 140));
                  window.speechSynthesis.speak(u);
                }} catch (e) {{
                  resolve();
                }}
              }});
            }}

            function waitCountdown(ms) {{
              return new Promise((resolve) => {{
                const started = Date.now();
                barEl.style.width = '0%';
                tickTimer = setInterval(() => {{
                  if (!running || paused) {{ clearTimers(); resolve(); return; }}
                  const p = Math.min(100, ((Date.now() - started) / ms) * 100);
                  barEl.style.width = p + '%';
                  const rem = Math.max(0, Math.ceil((ms - (Date.now() - started)) / 1000));
                  statusEl.textContent = 'Düşünme süresi: ' + rem + ' sn...';
                }}, 120);
                timer = setTimeout(() => {{ clearTimers(); barEl.style.width = '100%'; resolve(); }}, ms);
              }});
            }}

            async function playLoop() {{
              while (running && !paused) {{
                if (!CARDS.length) {{
                  statusEl.textContent = 'Çalınacak kart yok.';
                  running = false;
                  return;
                }}
                const card = CARDS[idx];
                counterEl.textContent = (idx + 1) + ' / ' + CARDS.length;
                termEl.textContent = card.term;
                trEl.textContent = '···';
                barEl.style.width = '0%';
                statusEl.textContent = 'İngilizce okunuyor...';
                await speakPromise(card.term, LOCALE);
                if (!running || paused) return;

                await waitCountdown(PAUSE_MS);
                if (!running || paused) return;

                trEl.textContent = card.tr || '—';
                statusEl.textContent = 'Türkçe anlamı okunuyor...';
                await speakPromise(card.tr, 'tr-TR');
                if (!running || paused) return;

                if (INC_EX && card.example) {{
                  statusEl.textContent = 'Örnek cümle okunuyor...';
                  await speakPromise(card.example, LOCALE);
                  if (!running || paused) return;
                }}

                await new Promise((r) => {{ timer = setTimeout(r, 900); }});
                if (!running || paused) return;

                if (idx + 1 < CARDS.length) {{
                  idx += 1;
                }} else if (chkLoop.checked) {{
                  idx = 0;
                }} else {{
                  statusEl.textContent = 'Döngü tamamlandı.';
                  running = false;
                  return;
                }}
              }}
            }}

            document.getElementById('btnStart').addEventListener('click', () => {{
              if (paused) {{ paused = false; running = true; playLoop(); return; }}
              if (running) return;
              running = true; paused = false; playLoop();
            }});
            document.getElementById('btnPause').addEventListener('click', () => {{
              paused = true; clearTimers();
              if ('speechSynthesis' in window) window.speechSynthesis.cancel();
              statusEl.textContent = 'Duraklatıldı';
            }});
            document.getElementById('btnNext').addEventListener('click', () => {{
              clearTimers();
              if ('speechSynthesis' in window) window.speechSynthesis.cancel();
              if (!CARDS.length) return;
              idx = (idx + 1) % CARDS.length;
              if (running && !paused) playLoop();
              else {{
                counterEl.textContent = (idx + 1) + ' / ' + CARDS.length;
                termEl.textContent = CARDS[idx].term;
                trEl.textContent = CARDS[idx].tr || '';
              }}
            }});
            document.getElementById('btnStop').addEventListener('click', () => {{
              running = false; paused = false; idx = 0; clearTimers();
              if ('speechSynthesis' in window) window.speechSynthesis.cancel();
              barEl.style.width = '0%';
              counterEl.textContent = '0 / ' + CARDS.length;
              termEl.textContent = '—';
              trEl.textContent = 'Durduruldu';
              statusEl.textContent = 'Hazır';
            }});
          </script>
        </body>
        </html>
        """,
        height=230,
    )
