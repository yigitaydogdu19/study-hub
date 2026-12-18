"""Reusable high-contrast flashcard, KPI, keyboard bridge, and SpeechSynthesis components."""

from __future__ import annotations

import html
import json
from typing import Any

import streamlit as st

from src.i18n import group_label as i18n_group_label
from src.i18n import tr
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


def _rating_badge_html(progress_record: dict[str, Any] | None, ui_lang: str = "en") -> str:
    if not progress_record or not progress_record.get("rating"):
        return f'<span class="sh-pill">{html.escape(tr(ui_lang, "fc_new"))}</span>'
    rating = str(progress_record["rating"]).lower()
    interval = int(progress_record.get("interval_days", 0))
    if rating == "again":
        return f'<span class="sh-pill sh-pill-again">{html.escape(tr(ui_lang, "fc_again_queued"))}</span>'
    if rating == "hard":
        return f'<span class="sh-pill sh-pill-hard">{html.escape(tr(ui_lang, "fc_hard_1d"))}</span>'
    return f'<span class="sh-pill sh-pill-good">{html.escape(tr(ui_lang, "fc_good_d", d=interval))}</span>'


def render_vocab_flashcard(
    card: dict[str, Any],
    flipped: bool,
    position: int,
    total: int,
    progress_record: dict[str, Any] | None,
    deck_names: list[str],
    ui_lang: str = "en",
) -> None:
    """Render the main vocabulary flashcard with front metadata and back content."""
    term = html.escape(str(card.get("term") or ""))
    level = html.escape(str(card.get("level") or "B1"))
    group_key = str(card.get("group") or "daily_spoken")
    g_label = html.escape(i18n_group_label(ui_lang, group_key))
    pos = html.escape(str(card.get("pos") or "unspecified"))
    meaning_en = html.escape(str(card.get("meaning") or card.get("meaning_en") or ""))
    meaning_tr = html.escape(str(card.get("meaning_tr") or ""))
    explanation_tr = html.escape(str(card.get("explanation_tr") or ""))
    example = html.escape(str(card.get("example") or ""))
    notes = html.escape(str(card.get("notes") or ""))

    deck_pills = "".join(
        f'<span class="sh-pill">{html.escape(name)}</span>' for name in deck_names[:3]
    )
    if len(deck_names) > 3:
        deck_pills += f'<span class="sh-pill">+{len(deck_names) - 3}</span>'

    if not flipped:
        front_meaning_block = (
            f'<p class="sh-front-meaning">{meaning_en}</p>' if meaning_en else ""
        )
        flip_hint_prefix = (
            "Türkçe çeviri ve açıklama için karta tıkla veya"
            if ui_lang == "tr"
            else "Click this card or press"
        )
        flip_hint_suffix = (
            "tuşuna bas"
            if ui_lang == "tr"
            else "to reveal Turkish translation & example"
        )
        body_html = (
            '<div class="sh-card-center">'
            f'<div class="sh-term">{term}</div>'
            f"{front_meaning_block}"
            '<div class="sh-flip-hint">'
            f'{html.escape(flip_hint_prefix)} <span class="sh-kbd">Space</span> '
            f"{html.escape(flip_hint_suffix)}"
            "</div>"
            "</div>"
        )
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
        tr_expl_label = "TÜRKÇE AÇIKLAMA" if ui_lang == "tr" else "TURKISH EXPLANATION"
        tr_expl_block = (
            f'<div class="sh-section-label">{tr_expl_label}</div>'
            f'<div class="sh-meaning">{explanation_tr}</div>'
            if explanation_tr
            else ""
        )
        example_label = "ÖRNEK CÜMLE" if ui_lang == "tr" else "EXAMPLE SENTENCE"
        example_block = (
            f'<div class="sh-section-label">{example_label}</div>'
            f'<div class="sh-example-box">{example}</div>'
            if example
            else ""
        )
        notes_block = (
            f'<div class="sh-section-label">{html.escape(tr(ui_lang, "fc_notes"))}</div>'
            f'<div class="sh-notes-text">{notes}</div>'
            if notes
            else ""
        )
        body_html = (
            '<div class="sh-back-body">'
            f'<div class="sh-back-term">{term}</div>'
            f"{tr_heading}"
            f"{tr_expl_block}"
            f"{example_block}"
            f"{notes_block}"
            "</div>"
        )

    footer_left = (
        f'<span>{html.escape(tr(ui_lang, "fc_decks"))}: {deck_pills}</span>'
        if deck_pills
        else f'<span>{html.escape(tr(ui_lang, "fc_no_deck"))}</span>'
    )
    pos_prefix = html.escape(tr(ui_lang, "pos_prefix"))
    card_html = (
        '<div class="sh-flashcard" data-sh-flippable="true" title="Click or press Space to flip">'
        '<div class="sh-card-top">'
        '<div class="sh-pill-row">'
        f'<span class="sh-pill sh-pill-accent">{level}</span>'
        f'<span class="sh-pill">{g_label}</span>'
        f'<span class="sh-pill">{pos_prefix}: {pos}</span>'
        f"{_rating_badge_html(progress_record, ui_lang=ui_lang)}"
        "</div>"
        f'<div class="sh-counter">{position} / {total}</div>'
        "</div>"
        f"{body_html}"
        '<div class="sh-card-footer">'
        f"<div>{footer_left}</div>"
        "<div>"
        f'<span class="sh-kbd">Space</span> {html.escape(tr(ui_lang, "fc_kbd_flip"))} &nbsp;'
        f'<span class="sh-kbd">1</span> {html.escape(tr(ui_lang, "fc_kbd_again"))} &nbsp;'
        f'<span class="sh-kbd">2</span> {html.escape(tr(ui_lang, "fc_kbd_hard"))} &nbsp;'
        f'<span class="sh-kbd">3</span> {html.escape(tr(ui_lang, "fc_kbd_good"))}'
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


def mount_flashcard_interactions() -> None:
    """Attach deduplicated click-to-flip and keyboard shortcuts (Space, 1, 2, 3, arrows) for TR & EN."""
    _embed_html(
        """
        <script>
        (function() {
          const parentWin = window.parent;
          const doc = parentWin.document;

          function findButton(matchFn) {
            const buttons = Array.from(doc.querySelectorAll('button'));
            return buttons.find((btn) => matchFn((btn.innerText || '').trim()));
          }

          const isFlipBtn = (t) =>
            t.includes('Flip Card') || t.includes('Show Front') || t.includes('Kartı Çevir') || t.includes('Ön Yüze Dön');
          const isPrevBtn = (t) => t.includes('Prev') || t.includes('Önceki');
          const isNextBtn = (t) => t.includes('Next') || t.includes('Sonraki');

          if (parentWin.__shKeyHandler) {
            doc.removeEventListener('keydown', parentWin.__shKeyHandler);
          }
          parentWin.__shKeyHandler = function(e) {
            const active = doc.activeElement;
            const tag = active && active.tagName ? active.tagName.toLowerCase() : '';
            if (tag === 'input' || tag === 'textarea' || tag === 'select' || (active && active.isContentEditable)) {
              return;
            }
            if (e.metaKey || e.ctrlKey || e.altKey) return;

            if (e.code === 'Space' || e.key === ' ') {
              const flipBtn = findButton(isFlipBtn);
              if (flipBtn) {
                e.preventDefault();
                flipBtn.click();
              }
            } else if (e.key === '1') {
              const btn = findButton((t) => t.startsWith('1 · '));
              if (btn) { e.preventDefault(); btn.click(); }
            } else if (e.key === '2') {
              const btn = findButton((t) => t.startsWith('2 · '));
              if (btn) { e.preventDefault(); btn.click(); }
            } else if (e.key === '3') {
              const btn = findButton((t) => t.startsWith('3 · '));
              if (btn) { e.preventDefault(); btn.click(); }
            } else if (e.key === 'ArrowLeft') {
              const btn = findButton(isPrevBtn);
              if (btn) { e.preventDefault(); btn.click(); }
            } else if (e.key === 'ArrowRight') {
              const btn = findButton(isNextBtn);
              if (btn) { e.preventDefault(); btn.click(); }
            }
          };
          doc.addEventListener('keydown', parentWin.__shKeyHandler);

          if (parentWin.__shCardClickHandler) {
            doc.removeEventListener('click', parentWin.__shCardClickHandler);
          }
          parentWin.__shCardClickHandler = function(e) {
            const cardEl = e.target && e.target.closest ? e.target.closest('[data-sh-flippable="true"]') : null;
            if (!cardEl) return;
            const sel = parentWin.getSelection ? parentWin.getSelection().toString() : '';
            if (sel && sel.trim().length > 0) return;
            const flipBtn = findButton(isFlipBtn);
            if (flipBtn) flipBtn.click();
          };
          doc.addEventListener('click', parentWin.__shCardClickHandler);
        })();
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
