"""Opt-in, non-blocking AI assistant supporting Gemini, ChatGPT, and Local Ollama with silent offline fallback."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

import requests

from src.schemas import (
    CEFR_LEVELS,
    GROUP_LABELS,
    VOCAB_GROUPS,
    normalize_course_card,
    normalize_vocab_entry,
)

AI_PROVIDERS: tuple[str, ...] = ("gemini", "chatgpt", "ollama")

PROVIDER_LABELS: dict[str, str] = {
    "gemini": "Gemini (Google AI Studio)",
    "chatgpt": "ChatGPT (OpenAI)",
    "ollama": "Local Ollama (Çevrimdışı Yedek)",
}


@dataclass(frozen=True)
class AIConfig:
    """Runtime AI configuration (API keys stay strictly in memory / environment)."""

    enabled: bool = False
    provider: str = "ollama"  # "gemini" | "chatgpt" | "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    timeout_seconds: int = 15
    gemini_model: str = "gemini-2.5-flash"
    gemini_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_api_key: str = ""

    @classmethod
    def from_preferences(
        cls,
        ai_prefs: dict[str, Any],
        gemini_api_key: str = "",
        openai_api_key: str = "",
    ) -> "AIConfig":
        raw_provider = str(ai_prefs.get("provider") or "ollama").strip().lower()
        if raw_provider == "external":
            raw_provider = "chatgpt"
        if raw_provider not in AI_PROVIDERS:
            raw_provider = "ollama"

        env_gemini = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        env_openai = os.environ.get("OPENAI_API_KEY") or os.environ.get("STUDY_HUB_API_KEY") or ""

        return cls(
            enabled=bool(ai_prefs.get("enabled", False)),
            provider=raw_provider,
            ollama_base_url=str(ai_prefs.get("ollama_base_url") or "http://localhost:11434").rstrip("/"),
            ollama_model=str(ai_prefs.get("ollama_model") or "llama3.1:8b").strip(),
            timeout_seconds=max(2, min(60, int(ai_prefs.get("timeout_seconds") or 15))),
            gemini_model=str(ai_prefs.get("gemini_model") or "gemini-2.5-flash").strip(),
            gemini_api_key=(gemini_api_key or env_gemini).strip(),
            openai_base_url=str(
                ai_prefs.get("openai_base_url") or ai_prefs.get("external_base_url") or "https://api.openai.com/v1"
            ).rstrip("/"),
            openai_model=str(
                ai_prefs.get("openai_model") or ai_prefs.get("external_model") or "gpt-4o-mini"
            ).strip(),
            openai_api_key=(openai_api_key or env_openai).strip(),
        )

    def active_model(self) -> str:
        if self.provider == "gemini":
            return self.gemini_model
        if self.provider == "chatgpt":
            return self.openai_model
        return self.ollama_model

    def missing_key_provider(self) -> str | None:
        """Return provider display name if the selected cloud provider lacks an API key."""
        if self.provider == "gemini" and not self.gemini_api_key:
            return PROVIDER_LABELS["gemini"]
        if self.provider == "chatgpt" and not self.openai_api_key:
            return PROVIDER_LABELS["chatgpt"]
        return None


@dataclass(frozen=True)
class OllamaHealth:
    """Result of a non-blocking local Ollama health check."""

    reachable: bool
    models: list[str] = field(default_factory=list)
    message: str = ""


@dataclass(frozen=True)
class AIResponse:
    """Unified non-throwing AI result with explicit offline fallback metadata."""

    ok: bool
    mode: str  # "gemini" | "chatgpt" | "ollama" | "offline"
    content: str = ""
    staged_rows: list[dict[str, Any]] = field(default_factory=list)
    cloze_items: list[dict[str, str]] = field(default_factory=list)
    offline_fallback: bool = False
    notice: str = ""
    model: str = ""


def probe_ollama(base_url: str, timeout_seconds: int = 3) -> OllamaHealth:
    """Non-blocking probe against local Ollama `/api/tags`. Never raises."""
    clean_url = (base_url or "").strip().rstrip("/")
    if not clean_url:
        return OllamaHealth(reachable=False, models=[], message="Ollama URL not configured (offline mode).")
    try:
        resp = requests.get(f"{clean_url}/api/tags", timeout=min(timeout_seconds, 5))
        if resp.status_code != 200:
            return OllamaHealth(
                reachable=False,
                models=[],
                message=f"Ollama HTTP {resp.status_code} döndü; çevrimdışı modda kalınıyor.",
            )
        data = resp.json()
        models = [
            str(m.get("name"))
            for m in (data.get("models") or [])
            if isinstance(m, dict) and m.get("name")
        ]
        if models:
            return OllamaHealth(reachable=True, models=models, message=f"Ollama hazır ({len(models)} yerel model).")
        return OllamaHealth(reachable=True, models=[], message="Ollama erişilebilir ancak yerel model henüz indirilmemiş.")
    except (requests.RequestException, ValueError, OSError):
        return OllamaHealth(reachable=False, models=[], message="Ollama erişilemiyor — çevrimdışı mod aktif.")


def _call_ollama_messages(
    config: AIConfig,
    messages: list[dict[str, str]],
    temperature: float = 0.35,
) -> tuple[bool, str, str]:
    """Send a multi-turn or single-turn chat request to local Ollama."""
    url = f"{config.ollama_base_url}/api/chat"
    payload = {
        "model": config.ollama_model,
        "stream": False,
        "options": {"temperature": temperature},
        "messages": messages,
    }
    try:
        resp = requests.post(url, json=payload, timeout=config.timeout_seconds)
        if resp.status_code != 200:
            return False, "", f"Local Ollama HTTP {resp.status_code}"
        data = resp.json()
        text = str((data.get("message") or {}).get("content") or "").strip()
        if not text:
            return False, "", "Local Ollama boş yanıt döndürdü."
        return True, text, ""
    except (requests.RequestException, ValueError, OSError):
        return False, "", "Local Ollama çalışmıyor veya erişilemiyor."


def _call_openai_messages(
    config: AIConfig,
    messages: list[dict[str, str]],
    temperature: float = 0.35,
) -> tuple[bool, str, str]:
    """Send a chat completion request to OpenAI / OpenAI-compatible ChatGPT endpoint."""
    if not config.openai_api_key:
        return (
            False,
            "",
            "ChatGPT (OpenAI) için API anahtarı girilmemiş. Sidebar'daki AI ayarlarından OpenAI API anahtarını ekleyin.",
        )
    url = f"{config.openai_base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.openai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config.openai_model,
        "temperature": temperature,
        "messages": messages,
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=config.timeout_seconds)
        if resp.status_code == 401:
            return False, "", "ChatGPT (OpenAI) API anahtarı geçersiz veya yetkisiz (HTTP 401)."
        if resp.status_code == 429:
            return False, "", "ChatGPT (OpenAI) kota/hız sınırına ulaşıldı (HTTP 429)."
        if resp.status_code != 200:
            return False, "", f"ChatGPT (OpenAI) HTTP {resp.status_code} hatası döndürdü."
        data = resp.json()
        choices = data.get("choices") or []
        text = str(((choices[0] or {}).get("message") or {}).get("content") or "").strip() if choices else ""
        if not text:
            return False, "", "ChatGPT (OpenAI) boş yanıt döndürdü."
        return True, text, ""
    except (requests.RequestException, ValueError, OSError, IndexError):
        return False, "", "ChatGPT (OpenAI) sunucusuna erişilemiyor."


def _call_gemini_messages(
    config: AIConfig,
    messages: list[dict[str, str]],
    temperature: float = 0.35,
) -> tuple[bool, str, str]:
    """Send a chat request to Google AI Studio Gemini REST API."""
    if not config.gemini_api_key:
        return (
            False,
            "",
            "Gemini (Google AI Studio) için API anahtarı girilmemiş. Sidebar'daki AI ayarlarından Gemini API anahtarını ekleyin.",
        )

    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        else:
            gemini_role = "model" if role == "assistant" else "user"
            contents.append({"role": gemini_role, "parts": [{"text": content}]})

    if not contents:
        return False, "", "Boş mesaj gönderilemez."

    model_name = config.gemini_model.strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature},
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

    try:
        resp = requests.post(
            url,
            params={"key": config.gemini_api_key},
            json=payload,
            timeout=config.timeout_seconds,
        )
        if resp.status_code in (400, 401, 403):
            return False, "", f"Gemini API anahtarı geçersiz veya model erişimi reddedildi (HTTP {resp.status_code})."
        if resp.status_code == 429:
            return False, "", "Gemini API hız/kota sınırına ulaşıldı (HTTP 429)."
        if resp.status_code != 200:
            return False, "", f"Gemini API HTTP {resp.status_code} hatası döndürdü."

        data = resp.json()
        candidates = data.get("candidates") or []
        parts = (((candidates[0] or {}).get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict)).strip()
        if not text:
            return False, "", "Gemini boş yanıt döndürdü."
        return True, text, ""
    except (requests.RequestException, ValueError, OSError, IndexError):
        return False, "", "Gemini (Google AI Studio) sunucusuna erişilemiyor."


def _dispatch_llm(
    config: AIConfig, system_prompt: str, user_prompt: str, temperature: float = 0.35
) -> tuple[bool, str, str, str]:
    """Dispatch single-turn helper tasks to the selected provider with silent offline fallback."""
    if not config.enabled:
        return False, "offline", "", "AI Assistant kapalı (çevrimdışı mod)."

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    if config.provider == "gemini":
        ok, text, err = _call_gemini_messages(config, messages, temperature=temperature)
        if ok:
            return True, "gemini", text, ""
        # Silent local Ollama backup if running
        ok_ol, text_ol, _ = _call_ollama_messages(config, messages, temperature=temperature)
        if ok_ol:
            return True, "ollama", text_ol, f"{err} Yerel Ollama yedeği kullanıldı."
        return False, "offline", "", f"{err} Çevrimdışı yedek gösteriliyor."

    if config.provider == "chatgpt":
        ok, text, err = _call_openai_messages(config, messages, temperature=temperature)
        if ok:
            return True, "chatgpt", text, ""
        ok_ol, text_ol, _ = _call_ollama_messages(config, messages, temperature=temperature)
        if ok_ol:
            return True, "ollama", text_ol, f"{err} Yerel Ollama yedeği kullanıldı."
        return False, "offline", "", f"{err} Çevrimdışı yedek gösteriliyor."

    # Default: Local Ollama first
    ok, text, err = _call_ollama_messages(config, messages, temperature=temperature)
    if ok:
        return True, "ollama", text, ""
    return False, "offline", "", f"{err} Çevrimdışı mod aktif."


def send_chat_message(
    config: AIConfig,
    history: list[dict[str, str]],
    user_message: str,
    system_prompt: str = (
        "You are a concise, helpful study and language tutor inside Study Hub. "
        "Respond clearly in the user's language with practical examples."
    ),
    temperature: float = 0.45,
) -> AIResponse:
    """Multi-turn chat entrypoint for the AI Sohbet tab (Gemini, ChatGPT, or Local Ollama).

    Never crashes; returns a clear, polite guidance message if the selected cloud API key is missing.
    """
    clean_msg = (user_message or "").strip()
    if not clean_msg:
        return AIResponse(ok=False, mode="offline", notice="Boş mesaj gönderilemez.")

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for item in history[-16:]:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": clean_msg})

    if config.provider == "gemini":
        if not config.gemini_api_key:
            return AIResponse(
                ok=False,
                mode="offline",
                offline_fallback=True,
                model=config.gemini_model,
                notice="Gemini API anahtarı gerekli.",
                content=(
                    "**Gemini (Google AI Studio)** ile sohbet etmek için henüz bir **Gemini API Key** girilmemiş.\n\n"
                    "- Sol menüdeki **AI Assistant** ayarlarından (veya yukarıdaki anahtar kutusundan) **Gemini API Key** değerini girebilirsiniz.\n"
                    "- İsterseniz yukarıdan tek tıkla **ChatGPT (OpenAI)** veya **Local Ollama** sağlayıcısına geçebilirsiniz."
                ),
            )
        ok, text, err = _call_gemini_messages(config, messages, temperature=temperature)
        if ok:
            return AIResponse(ok=True, mode="gemini", content=text, model=config.gemini_model)
        return AIResponse(
            ok=False,
            mode="offline",
            offline_fallback=True,
            model=config.gemini_model,
            notice=err,
            content=f"Gemini yanıt veremedi: {err}\n\nAPI anahtarınızı kontrol edebilir veya tek tıkla **ChatGPT** / **Local Ollama**'ya geçebilirsiniz.",
        )

    if config.provider == "chatgpt":
        if not config.openai_api_key:
            return AIResponse(
                ok=False,
                mode="offline",
                offline_fallback=True,
                model=config.openai_model,
                notice="OpenAI API anahtarı gerekli.",
                content=(
                    "**ChatGPT (OpenAI)** ile sohbet etmek için henüz bir **OpenAI API Key** girilmemiş.\n\n"
                    "- Sol menüdeki **AI Assistant** ayarlarından (veya yukarıdaki anahtar kutusundan) **OpenAI API Key** değerini girebilirsiniz.\n"
                    "- İsterseniz yukarıdan tek tıkla **Gemini (Google AI Studio)** veya **Local Ollama** sağlayıcısına geçebilirsiniz."
                ),
            )
        ok, text, err = _call_openai_messages(config, messages, temperature=temperature)
        if ok:
            return AIResponse(ok=True, mode="chatgpt", content=text, model=config.openai_model)
        return AIResponse(
            ok=False,
            mode="offline",
            offline_fallback=True,
            model=config.openai_model,
            notice=err,
            content=f"ChatGPT yanıt veremedi: {err}\n\nAPI anahtarınızı kontrol edebilir veya tek tıkla **Gemini** / **Local Ollama**'ya geçebilirsiniz.",
        )

    # Local Ollama
    ok, text, err = _call_ollama_messages(config, messages, temperature=temperature)
    if ok:
        return AIResponse(ok=True, mode="ollama", content=text, model=config.ollama_model)
    return AIResponse(
        ok=False,
        mode="offline",
        offline_fallback=True,
        model=config.ollama_model,
        notice=err,
        content=(
            f"**Local Ollama** şu anda erişilemiyor (`{config.ollama_base_url}`).\n\n"
            "- Yerel modeli başlatmak için terminalde `ollama serve` komutunu çalıştırabilirsiniz.\n"
            "- Veya yukarıdan tek tıkla **Gemini** ya da **ChatGPT** sağlayıcısına geçebilirsiniz."
        ),
    )


def _extract_json_items(raw_text: str, wrapper_key: str) -> list[dict[str, Any]]:
    """Extract a JSON array of objects even if wrapped in markdown fences or a top-level dict."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    candidates_to_try = [cleaned]
    array_start = cleaned.find("[")
    array_end = cleaned.rfind("]")
    if array_start != -1 and array_end > array_start:
        candidates_to_try.append(cleaned[array_start : array_end + 1])
    obj_start = cleaned.find("{")
    obj_end = cleaned.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        candidates_to_try.append(cleaned[obj_start : obj_end + 1])

    for snippet in candidates_to_try:
        try:
            parsed = json.loads(snippet)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
        if isinstance(parsed, dict):
            for key in (wrapper_key, "entries", "cards", "items", "rows"):
                if isinstance(parsed.get(key), list):
                    return [item for item in parsed[key] if isinstance(item, dict)]
    return []


# ------------------------------------------------------------------
# Deterministic Offline Fallbacks (Zero Network / Zero Crash)
# ------------------------------------------------------------------


def _offline_explain_vocab(card: dict[str, Any], ui_lang: str = "en") -> str:
    group = str(card.get("group") or "daily_spoken")
    if ui_lang == "tr":
        tr_groups = {
            "daily_spoken": "Günlük Konuşma",
            "formal_written": "Resmi / Akademik",
            "business_economics": "İş & Ekonomi",
            "phrasal_verbs": "Phrasal Verbs",
        }
        g_label = tr_groups.get(group, group)
        reg_hint = (
            "Resmi / akademik kullanım — makale, rapor ve sınavlarda tercih edilir."
            if group in ("formal_written", "business_economics")
            else "Günlük konuşma ve doğal iletişimde sık kullanılır."
        )
        tr_meaning = card.get("meaning_tr") or "—"
        tr_expl = card.get("explanation_tr") or card.get("notes") or "Ek not bulunmuyor."
        return (
            f"**Çevrimdışı Kart Özeti — `{card.get('term', '')}`**\n\n"
            f"- **Seviye & Kullanım:** `{card.get('level', 'B1')}` · {g_label} ({reg_hint})\n"
            f"- **Tür:** `{card.get('pos', 'unspecified')}`\n"
            f"- **Türkçe Karşılık:** {tr_meaning}\n"
            f"- **İngilizce Tanım:** {card.get('meaning', '')}\n"
            f"- **Detay & Notlar:** {tr_expl}\n\n"
            "_Daha detaylı nüans, register karşılaştırması ve kalıplar için sol menüden AI Asistanını etkinleştirebilirsiniz._"
        )

    group_label = GROUP_LABELS.get(group, group)
    register_hint = (
        "Formal/academic register — prefer in essays, reports, and exams."
        if group in ("formal_written", "business_economics")
        else "Conversational/everyday register — natural in speech and informal messages."
    )
    notes = card.get("notes") or "No custom notes saved yet."
    return (
        f"**Offline Card Summary — `{card.get('term', '')}`**\n\n"
        f"- **Level & Register:** `{card.get('level', 'B1')}` · {group_label} ({register_hint})\n"
        f"- **POS (metadata):** `{card.get('pos', 'unspecified')}`\n"
        f"- **Core Meaning:** {card.get('meaning', '')}\n"
        f"- **Saved Notes:** {notes}\n\n"
        "_Enable AI Assistant (Gemini, ChatGPT, or Local Ollama) in the sidebar for deeper nuance and collocations._"
    )


def build_offline_cloze_item(card: dict[str, Any], ui_lang: str = "en") -> dict[str, str]:
    """Build a structured offline cloze drill item with the answer kept separate from the prompt."""
    term = str(card.get("term") or "").strip()
    example = str(card.get("example") or "").strip()
    level = str(card.get("level") or "B1")
    pos = str(card.get("pos") or "")
    meaning = str(card.get("meaning_tr") or card.get("meaning") or "") if ui_lang == "tr" else str(card.get("meaning") or "")

    if term and example:
        # Blank out all occurrences (including inflected forms like abandon -> abandoned) so the answer never leaks
        pattern = re.compile(r"\b" + re.escape(term) + r"\w*", flags=re.IGNORECASE)
        cloze = pattern.sub("________", example)
        if cloze == example:
            first_word = term.split()[0]
            cloze = re.sub(r"\b" + re.escape(first_word) + r"\w*", "________", example, flags=re.IGNORECASE)
        if cloze == example:
            cloze = f"________ — ({example})"
    else:
        cloze = (
            f"________ ({meaning})"
            if ui_lang == "tr"
            else f"________ ({meaning})"
        )

    pos_tag = f"Tür: `{pos}`" if ui_lang == "tr" else f"POS: `{pos}`"
    hint_text = f"`{level}` · {pos_tag} — {meaning}"
    return {
        "card_id": str(card.get("id") or term),
        "title": "Boşluk Doldurma Alıştırması" if ui_lang == "tr" else "Cloze Drill",
        "prompt": cloze,
        "hint": hint_text,
        "answer": term,
        "example": example,
    }


def _offline_cloze_practice(card: dict[str, Any], ui_lang: str = "en") -> str:
    item = build_offline_cloze_item(card, ui_lang=ui_lang)
    hint_lbl = "İpucu" if ui_lang == "tr" else "Hint"
    return (
        f"**{item['title']}**\n\n"
        f"> {item['prompt']}\n\n"
        f"- **{hint_lbl}:** {item['hint']}"
    )


# ------------------------------------------------------------------
# Public High-Level Assistant Operations
# ------------------------------------------------------------------


def explain_vocab_card(config: AIConfig, card: dict[str, Any], ui_lang: str = "en") -> AIResponse:
    """Explain nuance, daily_spoken vs formal_written register differences, and collocations."""
    lang_note = "Respond in Turkish with clear English examples." if ui_lang == "tr" else "Respond in English."
    system_prompt = (
        f"You are a concise, precise language tutor. {lang_note} Explain vocabulary nuance clearly in Markdown. "
        "Cover: (1) Nuance & core sense, (2) Register contrast (daily_spoken vs formal_written), "
        "(3) 3-4 high-utility collocations, (4) Common learner pitfall. Keep total output under 180 words."
    )
    user_prompt = (
        f"Language: {card.get('language', 'en')}\n"
        f"Term: {card.get('term', '')}\n"
        f"CEFR Level: {card.get('level', '')}\n"
        f"Group: {card.get('group', '')}\n"
        f"POS: {card.get('pos', '')}\n"
        f"Meaning: {card.get('meaning', '')}\n"
        f"Example: {card.get('example', '')}\n"
        f"Notes: {card.get('notes', '')}"
    )
    ok, mode, text, notice = _dispatch_llm(config, system_prompt, user_prompt, temperature=0.3)
    if not ok:
        return AIResponse(
            ok=False,
            mode="offline",
            content=_offline_explain_vocab(card, ui_lang=ui_lang),
            offline_fallback=True,
            notice=notice,
        )
    return AIResponse(ok=True, mode=mode, content=text, offline_fallback=False, notice=notice)


def generate_vocab_practice(
    config: AIConfig,
    cards: list[dict[str, Any]],
    mode_kind: str = "examples_and_cloze",
    ui_lang: str = "en",
) -> AIResponse:
    """Generate extra example sentences or mini cloze/MCQ practice items from selected cards."""
    if not cards:
        return AIResponse(ok=False, mode="offline", offline_fallback=True, notice="Select at least one card first.")

    compact_cards = [
        {
            "term": c.get("term"),
            "level": c.get("level"),
            "group": c.get("group"),
            "pos": c.get("pos"),
            "meaning": c.get("meaning"),
        }
        for c in cards[:8]
    ]
    system_prompt = (
        "You are a language practice generator. Produce clean, compact Markdown exercises without fluff. "
        "Include an Answer Key at the bottom."
    )
    if mode_kind == "mcq":
        task_instruction = (
            "Create 1 concise 4-option multiple-choice question (A-D) per item testing contextual usage or register."
        )
    elif mode_kind == "examples":
        task_instruction = (
            "For each item, write 2 fresh example sentences: one natural daily_spoken sentence and one formal_written or business sentence."
        )
    else:
        task_instruction = (
            "Create 1 extra contextual example and 1 fill-in-the-blank (cloze) sentence for each item, followed by an Answer Key."
        )

    user_prompt = f"{task_instruction}\n\nItems:\n{json.dumps(compact_cards, ensure_ascii=False, indent=2)}"
    ok, mode, text, notice = _dispatch_llm(config, system_prompt, user_prompt, temperature=0.45)
    if not ok:
        cloze_items = [build_offline_cloze_item(c, ui_lang=ui_lang) for c in cards[:4]]
        fallback_blocks = [_offline_cloze_practice(c, ui_lang=ui_lang) for c in cards[:4]]
        return AIResponse(
            ok=False,
            mode="offline",
            content="\n\n---\n\n".join(fallback_blocks),
            cloze_items=cloze_items,
            offline_fallback=True,
            notice=notice,
        )
    return AIResponse(ok=True, mode=mode, content=text, offline_fallback=False, notice=notice)


def draft_vocab_candidates(
    config: AIConfig,
    topic_prompt: str,
    language: str = "en",
    level: str = "B2",
    group: str = "business_economics",
    count: int = 5,
) -> AIResponse:
    """Draft candidate vocabulary rows for staging preview ONLY (never writes to disk)."""
    clamped_count = max(1, min(15, int(count)))
    system_prompt = (
        "You generate structured vocabulary flashcards as strict JSON ONLY (no prose outside JSON). "
        "Return a JSON array of objects with exact keys: "
        "term, level, group, pos, meaning, example, notes, source_list, tags. "
        f"Valid levels: {list(CEFR_LEVELS)}. Valid groups: {list(VOCAB_GROUPS)}. "
        "tags must be a JSON list of 1-3 short strings."
    )
    user_prompt = (
        f"Generate {clamped_count} vocabulary entries.\n"
        f"Language code: {language}\n"
        f"Target CEFR level: {level}\n"
        f"Target group: {group}\n"
        f"Topic / instruction: {topic_prompt.strip()}"
    )
    ok, mode, text, notice = _dispatch_llm(config, system_prompt, user_prompt, temperature=0.4)
    if not ok:
        return AIResponse(
            ok=False,
            mode="offline",
            staged_rows=[],
            offline_fallback=True,
            notice=f"{notice} Bulk CSV/JSON/Line Import çevrimdışı olarak kullanılabilir.",
        )

    raw_items = _extract_json_items(text, wrapper_key="entries")
    validated: list[dict[str, Any]] = []
    for item in raw_items:
        item.setdefault("language", language)
        item.setdefault("level", level)
        item.setdefault("group", group)
        normalized, err = normalize_vocab_entry(item, default_language=language)
        if not err and normalized:
            validated.append(normalized)

    if not validated:
        return AIResponse(
            ok=False,
            mode=mode,
            content=text,
            staged_rows=[],
            offline_fallback=False,
            notice="AI responded, but no valid JSON vocabulary rows could be parsed. Inspect raw output below.",
        )

    return AIResponse(
        ok=True,
        mode=mode,
        content=text,
        staged_rows=validated,
        offline_fallback=False,
        notice=notice or f"Drafted {len(validated)} candidate entries into staging preview (not yet saved).",
    )


def explain_or_practice_course_card(
    config: AIConfig,
    course_title: str,
    card: dict[str, Any],
    mode_kind: str = "explain",
) -> AIResponse:
    """Opt-in AI explanation or MCQ generation for an isolated course module card."""
    system_prompt = (
        "You are a concise university study assistant. Respond in the same language as the card. "
        "Stay strictly focused on the supplied course concept."
    )
    if mode_kind == "mcq":
        instruction = "Generate 2 exam-style 4-option MCQs based on this course card, with a brief Answer Key."
    else:
        instruction = "Explain this course concept clearly with one concrete real-world example and a 1-sentence exam tip."

    user_prompt = (
        f"Course: {course_title}\n"
        f"Topic: {card.get('topic', '')}\n"
        f"Prompt: {card.get('prompt', '')}\n"
        f"Answer: {card.get('answer', '')}\n"
        f"Explanation: {card.get('explanation', '')}\n\n"
        f"Task: {instruction}"
    )
    ok, mode, text, notice = _dispatch_llm(config, system_prompt, user_prompt, temperature=0.35)
    if not ok:
        offline_text = (
            f"**Offline Course Card Summary ({course_title})**\n\n"
            f"- **Topic:** {card.get('topic', 'General')}\n"
            f"- **Answer:** {card.get('answer', '')}\n"
            f"- **Notes:** {card.get('explanation') or 'No extra explanation recorded.'}"
        )
        return AIResponse(ok=False, mode="offline", content=offline_text, offline_fallback=True, notice=notice)
    return AIResponse(ok=True, mode=mode, content=text, offline_fallback=False, notice=notice)


def draft_course_candidates(
    config: AIConfig,
    course_slug: str,
    course_title: str,
    language: str,
    topic_prompt: str,
    count: int = 5,
) -> AIResponse:
    """Draft candidate course flashcards into staging preview ONLY (never writes to disk)."""
    clamped_count = max(1, min(15, int(count)))
    system_prompt = (
        "You generate university study flashcards as strict JSON ONLY (no extra prose). "
        "Return a JSON array of objects with exact keys: topic, prompt, answer, explanation, difficulty, tags. "
        "difficulty should be one of: core, exam, advanced. tags must be a list of 1-3 short strings."
    )
    user_prompt = (
        f"Course: {course_title} ({course_slug})\n"
        f"Language: {language}\n"
        f"Count: {clamped_count}\n"
        f"Source topic / notes: {topic_prompt.strip()}"
    )
    ok, mode, text, notice = _dispatch_llm(config, system_prompt, user_prompt, temperature=0.35)
    if not ok:
        return AIResponse(
            ok=False,
            mode="offline",
            staged_rows=[],
            offline_fallback=True,
            notice=f"{notice} Ders kartlarını CSV/JSON ile çevrimdışı içe aktarabilirsiniz.",
        )

    raw_items = _extract_json_items(text, wrapper_key="cards")
    validated: list[dict[str, Any]] = []
    for item in raw_items:
        normalized, err = normalize_course_card(item, course_slug=course_slug)
        if not err and normalized:
            validated.append(normalized)

    if not validated:
        return AIResponse(
            ok=False,
            mode=mode,
            content=text,
            staged_rows=[],
            offline_fallback=False,
            notice="AI responded, but no valid course card JSON could be parsed.",
        )

    return AIResponse(
        ok=True,
        mode=mode,
        content=text,
        staged_rows=validated,
        offline_fallback=False,
        notice=notice or f"Drafted {len(validated)} course cards into staging preview (not yet saved).",
    )
