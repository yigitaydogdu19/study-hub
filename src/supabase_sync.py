"""Optional Supabase Auth + persistent `public.user_progress` sync with silent offline fallback.

Uses lightweight REST requests (GoTrue Auth + PostgREST) with Row Level Security (`auth.uid() = user_id`),
requiring no extra third-party SDK dependencies beyond `requests`.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass
from typing import Any

import requests

from src.schemas import STATE_SCHEMA_VERSION, default_namespace_bucket, utc_now_iso


@dataclass(frozen=True)
class SupabaseConfig:
    """Supabase project connection settings (read from Streamlit secrets or env vars)."""

    url: str = ""
    anon_key: str = ""
    timeout_seconds: int = 12

    @property
    def configured(self) -> bool:
        return bool(self.url.strip() and self.anon_key.strip())

    @classmethod
    def from_env_or_secrets(cls, secret_getter: Any = None) -> "SupabaseConfig":
        def _get(name: str) -> str:
            val = ""
            if callable(secret_getter):
                try:
                    val = str(secret_getter(name) or "").strip()
                except Exception:
                    val = ""
            if not val:
                val = str(os.environ.get(name) or "").strip()
            return val

        url = _get("SUPABASE_URL").rstrip("/")
        key = _get("SUPABASE_KEY") or _get("SUPABASE_ANON_KEY")
        return cls(url=url, anon_key=key)


@dataclass
class SupabaseSession:
    """Authenticated Supabase user session held in memory (`st.session_state`)."""

    user_id: str
    email: str
    access_token: str
    refresh_token: str = ""


@dataclass(frozen=True)
class SyncResult:
    """Non-throwing result for Supabase auth and sync operations."""

    ok: bool
    message: str = ""
    session: SupabaseSession | None = None
    data: dict[str, Any] | None = None
    needs_email_confirmation: bool = False


# ------------------------------------------------------------------
# State <-> `public.user_progress` (`progress_data`, `custom_decks`)
# ------------------------------------------------------------------


def state_to_supabase_payload(state: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Split versioned Study Hub state into `(progress_data, custom_decks)` JSONB payloads.

    - Never includes secret AI API keys.
    - Stores `custom_decks` as a clean JSON array matching `default '[]'::jsonb`.
    - Keeps strict namespace metadata (`vocab.<lang>` vs `courses.<slug>`) intact.
    """
    clean_state = copy.deepcopy(state)
    clean_state["schema_version"] = STATE_SCHEMA_VERSION
    clean_state["updated_at"] = utc_now_iso()

    ai_prefs = clean_state.get("preferences", {}).get("ai")
    if isinstance(ai_prefs, dict):
        for secret_key in ("external_api_key", "gemini_api_key", "openai_api_key"):
            ai_prefs.pop(secret_key, None)

    custom_decks_list: list[dict[str, Any]] = []
    namespaces = clean_state.get("namespaces") or {}
    for ns_kind in ("vocab", "courses"):
        kind_map = namespaces.get(ns_kind) or {}
        if not isinstance(kind_map, dict):
            continue
        for ns_key, bucket in kind_map.items():
            if not isinstance(bucket, dict):
                continue
            decks = bucket.get("decks") or {}
            if isinstance(decks, dict):
                for deck_id, deck in decks.items():
                    if not isinstance(deck, dict):
                        continue
                    deck_row = copy.deepcopy(deck)
                    deck_row["id"] = str(deck_row.get("id") or deck_id)
                    deck_row["namespace_kind"] = ns_kind
                    deck_row["namespace_key"] = ns_key
                    custom_decks_list.append(deck_row)
            # Keep progress_data focused on preferences, progress & review_queue
            bucket["decks"] = {}

    return clean_state, custom_decks_list


def supabase_row_to_state(
    row: dict[str, Any],
    fallback_state: dict[str, Any],
) -> dict[str, Any]:
    """Rehydrate a full Study Hub state dict from a `public.user_progress` row."""
    raw_progress = row.get("progress_data")
    merged = copy.deepcopy(raw_progress) if isinstance(raw_progress, dict) and raw_progress else copy.deepcopy(fallback_state)

    namespaces = merged.setdefault("namespaces", {"vocab": {}, "courses": {}})
    namespaces.setdefault("vocab", {})
    namespaces.setdefault("courses", {})

    raw_decks = row.get("custom_decks")
    if isinstance(raw_decks, list):
        for deck_item in raw_decks:
            if not isinstance(deck_item, dict):
                continue
            ns_kind = str(deck_item.get("namespace_kind") or "vocab")
            if ns_kind not in ("vocab", "courses"):
                ns_kind = "vocab"
            ns_key = str(deck_item.get("namespace_key") or "en")
            deck_id = str(deck_item.get("id") or "").strip()
            if not deck_id:
                continue
            bucket = namespaces[ns_kind].setdefault(ns_key, default_namespace_bucket())
            bucket.setdefault("decks", {})
            clean_deck = {
                k: v for k, v in deck_item.items() if k not in ("namespace_kind", "namespace_key")
            }
            bucket["decks"][deck_id] = clean_deck

    return merged


# ------------------------------------------------------------------
# Supabase Auth & RLS PostgREST Client
# ------------------------------------------------------------------


def localize_auth_error(raw_message: str, ui_lang: str = "tr") -> str:
    """Translate common Supabase GoTrue auth errors into clear Turkish or English messages."""
    msg = (raw_message or "").strip()
    low = msg.lower()
    if ui_lang == "en":
        if "email not confirmed" in low:
            return "Email not confirmed. Please check your inbox and click the verification link."
        if "invalid login credentials" in low or "invalid_credentials" in low:
            return "Invalid email or password."
        if "already registered" in low or "already been registered" in low:
            return "This email is already registered. Try signing in instead."
        if "password should be at least" in low or "weak_password" in low:
            return "Password must be at least 6 characters long."
        if "unable to validate email" in low or "invalid email" in low or "invalid format" in low:
            return "Please enter a valid email address."
        if "rate limit" in low or "too many requests" in low:
            return "Too many attempts. Please try again in a few minutes."
        return msg or "Authentication error."

    if "email not confirmed" in low:
        return "E-posta onaylanmamış, gelen kutunuzu kontrol edin."
    if "invalid login credentials" in low or "invalid_credentials" in low:
        return "E-posta veya şifre hatalı."
    if "already registered" in low or "already been registered" in low:
        return "Bu e-posta zaten kayıtlı. 'Giriş Yap' ile devam edebilirsiniz."
    if "password should be at least" in low or "weak_password" in low:
        return "Şifre en az 6 karakter olmalıdır."
    if "unable to validate email" in low or "invalid email" in low or "invalid format" in low:
        return "Geçerli bir e-posta adresi girin."
    if "rate limit" in low or "too many requests" in low:
        return "Çok fazla deneme yapıldı. Lütfen birkaç dakika sonra tekrar deneyin."
    if "signup is disabled" in low or "signups not allowed" in low:
        return "Yeni kayıtlar şu an devre dışı."
    if "user not found" in low:
        return "Bu e-posta ile kayıtlı hesap bulunamadı."
    return msg or "Kimlik doğrulama hatası."


class SupabaseSyncClient:
    """Non-throwing REST client for Supabase Auth and `public.user_progress`."""

    def __init__(self, config: SupabaseConfig) -> None:
        self.config = config

    def _base_headers(self, access_token: str = "") -> dict[str, str]:
        headers = {
            "apikey": self.config.anon_key,
            "Content-Type": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    def _extract_error(self, resp: requests.Response) -> str:
        try:
            body = resp.json()
            if isinstance(body, dict):
                return str(
                    body.get("error_description")
                    or body.get("msg")
                    or body.get("message")
                    or body.get("error")
                    or f"HTTP {resp.status_code}"
                )
        except ValueError:
            pass
        return f"HTTP {resp.status_code}"

    def sign_up(self, email: str, password: str, ui_lang: str = "tr") -> SyncResult:
        """Create a new Supabase auth user."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Supabase yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_email = (email or "").strip()
        if not clean_email or not password:
            return SyncResult(
                ok=False,
                message="E-posta ve şifre gereklidir." if ui_lang == "tr" else "Email and password are required.",
            )
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/signup",
                headers=self._base_headers(),
                json={"email": clean_email, "password": password},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            data = resp.json()
            access_token = str(data.get("access_token") or "")
            refresh_token = str(data.get("refresh_token") or "")
            user = data.get("user") if isinstance(data.get("user"), dict) else data
            user_id = str((user or {}).get("id") or "")
            user_email = str((user or {}).get("email") or clean_email)

            if access_token and user_id:
                return SyncResult(
                    ok=True,
                    message="Kayıt başarılı ve giriş yapıldı!" if ui_lang == "tr" else "Account created and signed in!",
                    session=SupabaseSession(
                        user_id=user_id,
                        email=user_email,
                        access_token=access_token,
                        refresh_token=refresh_token,
                    ),
                )
            return SyncResult(
                ok=True,
                needs_email_confirmation=True,
                message=(
                    "Kayıt başarılı! Giriş yapmadan önce e-postanıza gelen onay linkine tıklayın."
                    if ui_lang == "tr"
                    else "Sign up successful! Click the confirmation link sent to your email before signing in."
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(
                ok=False,
                message=(
                    "Supabase sunucusuna erişilemiyor (çevrimdışı mod)."
                    if ui_lang == "tr"
                    else "Supabase is unreachable (offline mode)."
                ),
            )

    def sign_in(self, email: str, password: str, ui_lang: str = "tr") -> SyncResult:
        """Authenticate an existing Supabase user with email and password."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Supabase yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_email = (email or "").strip()
        if not clean_email or not password:
            return SyncResult(
                ok=False,
                message="E-posta ve şifre gereklidir." if ui_lang == "tr" else "Email and password are required.",
            )
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/token",
                params={"grant_type": "password"},
                headers=self._base_headers(),
                json={"email": clean_email, "password": password},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            data = resp.json()
            access_token = str(data.get("access_token") or "")
            refresh_token = str(data.get("refresh_token") or "")
            user = data.get("user") or {}
            user_id = str(user.get("id") or "")
            user_email = str(user.get("email") or clean_email)
            if not access_token or not user_id:
                return SyncResult(
                    ok=False,
                    message="Oturum belirteci alınamadı." if ui_lang == "tr" else "Could not retrieve session token.",
                )
            return SyncResult(
                ok=True,
                message="Giriş başarılı." if ui_lang == "tr" else "Signed in.",
                session=SupabaseSession(
                    user_id=user_id,
                    email=user_email,
                    access_token=access_token,
                    refresh_token=refresh_token,
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(
                ok=False,
                message=(
                    "Supabase sunucusuna erişilemiyor (çevrimdışı mod)."
                    if ui_lang == "tr"
                    else "Supabase is unreachable (offline mode)."
                ),
            )

    def refresh_session(self, session: SupabaseSession) -> SyncResult:
        """Refresh an expired JWT access token using the refresh token."""
        if not self.config.configured or not session.refresh_token:
            return SyncResult(ok=False, message="Oturum yenilenemedi.")
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/token",
                params={"grant_type": "refresh_token"},
                headers=self._base_headers(),
                json={"refresh_token": session.refresh_token},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=self._extract_error(resp))
            data = resp.json()
            new_access = str(data.get("access_token") or "")
            new_refresh = str(data.get("refresh_token") or session.refresh_token)
            if not new_access:
                return SyncResult(ok=False, message="Yeni erişim belirteci alınamadı.")
            return SyncResult(
                ok=True,
                session=SupabaseSession(
                    user_id=session.user_id,
                    email=session.email,
                    access_token=new_access,
                    refresh_token=new_refresh,
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Oturum yenilenirken ağ hatası oluştu.")

    def sign_out(self, session: SupabaseSession | None) -> None:
        """Best-effort remote sign-out. Never raises."""
        if not self.config.configured or session is None or not session.access_token:
            return
        try:
            requests.post(
                f"{self.config.url}/auth/v1/logout",
                headers=self._base_headers(session.access_token),
                timeout=min(5, self.config.timeout_seconds),
            )
        except (requests.RequestException, OSError):
            pass

    def load_user_progress(self, session: SupabaseSession) -> SyncResult:
        """Fetch the authenticated user's row from `public.user_progress` under RLS."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Supabase yapılandırılmamış.")

        def _do_get(tok: str) -> requests.Response:
            return requests.get(
                f"{self.config.url}/rest/v1/user_progress",
                params={
                    "user_id": f"eq.{session.user_id}",
                    "select": "user_id,email,progress_data,custom_decks,updated_at",
                },
                headers=self._base_headers(tok),
                timeout=self.config.timeout_seconds,
            )

        active_session = session
        try:
            resp = _do_get(active_session.access_token)
            if resp.status_code == 401 and active_session.refresh_token:
                refreshed = self.refresh_session(active_session)
                if refreshed.ok and refreshed.session:
                    active_session = refreshed.session
                    resp = _do_get(active_session.access_token)
            if not resp.ok:
                return SyncResult(ok=False, message=self._extract_error(resp), session=active_session)
            rows = resp.json()
            if isinstance(rows, list) and rows:
                return SyncResult(ok=True, data=rows[0], session=active_session, message="Bulut verisi yüklendi.")
            return SyncResult(ok=True, data=None, session=active_session, message="Yeni kullanıcı — bulut kaydı oluşturulacak.")
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Bulut verisi okunamadı (çevrimdışı mod).", session=active_session)

    def save_user_progress(self, session: SupabaseSession, state: dict[str, Any]) -> SyncResult:
        """Upsert the authenticated user's progress and custom decks into `public.user_progress`."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Supabase yapılandırılmamış.")

        progress_data, custom_decks = state_to_supabase_payload(state)
        row_payload = {
            "user_id": session.user_id,
            "email": session.email,
            "progress_data": progress_data,
            "custom_decks": custom_decks,
            "updated_at": utc_now_iso(),
        }

        def _do_upsert(tok: str) -> requests.Response:
            headers = self._base_headers(tok)
            headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
            return requests.post(
                f"{self.config.url}/rest/v1/user_progress",
                params={"on_conflict": "user_id"},
                headers=headers,
                json=row_payload,
                timeout=self.config.timeout_seconds,
            )

        active_session = session
        try:
            resp = _do_upsert(active_session.access_token)
            if resp.status_code == 401 and active_session.refresh_token:
                refreshed = self.refresh_session(active_session)
                if refreshed.ok and refreshed.session:
                    active_session = refreshed.session
                    resp = _do_upsert(active_session.access_token)
            if not resp.ok:
                return SyncResult(ok=False, message=self._extract_error(resp), session=active_session)
            return SyncResult(ok=True, session=active_session, message="Buluta kaydedildi.")
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Buluta yazılamadı — yerel oturum korundu.", session=active_session)
