"""Optional Supabase Auth + persistent `public.user_progress` sync with silent offline fallback.

Uses lightweight REST requests (GoTrue Auth + PostgREST) with Row Level Security (`auth.uid() = user_id`),
requiring no extra third-party SDK dependencies beyond `requests`.
"""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass
from typing import Any

import requests

from src.schemas import STATE_SCHEMA_VERSION, default_namespace_bucket, utc_now_iso
from src.srs import normalize_card_progress, parse_iso_dt

DEFAULT_RESET_REDIRECT_URL = (
    "https://study-app-2v7zfdzpmtgjaqwipszfhu.streamlit.app/?mode=reset"
)

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def is_valid_email(email: str) -> bool:
    """Strictly validate email syntax to block fake/malformed addresses before calling Supabase."""
    clean = (email or "").strip()
    if not clean or len(clean) > 254 or " " in clean or ".." in clean:
        return False
    if not _EMAIL_RE.match(clean):
        return False
    local, domain = clean.rsplit("@", 1)
    if not local or len(local) > 64 or local.startswith(".") or local.endswith("."):
        return False
    tld = domain.rsplit(".", 1)[-1]
    return tld.isalpha() and len(tld) >= 2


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


def merge_card_progress_rows_into_state(
    state: dict[str, Any],
    rows: list[dict[str, Any]],
) -> int:
    """Merge rows from `public.user_card_progress` into `state['namespaces']` when newer."""
    if not isinstance(state, dict) or not isinstance(rows, list):
        return 0
    namespaces = state.setdefault("namespaces", {"vocab": {}, "courses": {}})
    merged_count = 0

    for row in rows:
        if not isinstance(row, dict):
            continue
        ns_full = str(row.get("namespace") or "vocab.en").strip()
        if "." in ns_full:
            ns_kind, ns_key = ns_full.split(".", 1)
        else:
            ns_kind, ns_key = "vocab", ns_full
        if ns_kind not in ("vocab", "courses") or not ns_key:
            continue
        card_id = str(row.get("card_id") or "").strip()
        if not card_id:
            continue

        bucket = namespaces.setdefault(ns_kind, {}).setdefault(ns_key, default_namespace_bucket())
        progress_map = bucket.setdefault("progress", {})
        existing = progress_map.get(card_id)
        remote_ts = parse_iso_dt(row.get("last_reviewed_at") or row.get("updated_at"))
        local_ts = parse_iso_dt((existing or {}).get("last_reviewed_at")) if isinstance(existing, dict) else None

        if local_ts is not None and remote_ts is not None and local_ts > remote_ts:
            continue

        base = normalize_card_progress(existing if isinstance(existing, dict) else None)
        base.update(
            {
                "rating": str(row.get("last_rating") or base["rating"] or ""),
                "ease_factor": float(row.get("ease_factor") if row.get("ease_factor") is not None else base["ease_factor"]),
                "interval": float(row.get("interval_days") if row.get("interval_days") is not None else base["interval"]),
                "interval_days": int(round(float(row.get("interval_days") if row.get("interval_days") is not None else base["interval"]))),
                "repetitions": int(row.get("repetitions") if row.get("repetitions") is not None else base["repetitions"]),
                "next_review_date": str(row.get("next_review_date") or base["next_review_date"] or ""),
                "due_at": str(row.get("next_review_date") or base["due_at"] or ""),
                "lapses": int(row.get("lapses") if row.get("lapses") is not None else base["lapses"]),
                "consecutive_again": int(row.get("consecutive_again") if row.get("consecutive_again") is not None else base["consecutive_again"]),
                "is_leech": bool(row.get("is_leech", base["is_leech"])),
                "status": str(row.get("status") or base["status"] or "new"),
                "mnemonic": str(row.get("mnemonic") if row.get("mnemonic") is not None else base.get("mnemonic", "")).strip(),
                "last_reviewed_at": str(row.get("last_reviewed_at") or base["last_reviewed_at"] or ""),
            }
        )
        progress_map[card_id] = base
        review_queue = bucket.setdefault("review_queue", [])
        if base["rating"] in ("again", "hard") and card_id not in review_queue:
            review_queue.append(card_id)
        elif base["rating"] in ("good", "easy") and card_id in review_queue:
            review_queue[:] = [cid for cid in review_queue if cid != card_id]
        merged_count += 1

    return merged_count


# ------------------------------------------------------------------
# Supabase Auth & RLS PostgREST Client
# ------------------------------------------------------------------


def localize_auth_error(raw_message: str, ui_lang: str = "tr") -> str:
    """Translate Supabase GoTrue auth errors into clear Turkish (never leaking raw English codes)."""
    msg = (raw_message or "").strip()
    low = msg.lower()
    if ui_lang == "en":
        if "email not confirmed" in low:
            return "Email not confirmed. Please check your inbox and spam folder and click the verification link."
        if "invalid login credentials" in low or "invalid_credentials" in low:
            return "Invalid email or password."
        if "already registered" in low or "already been registered" in low or "user_already_exists" in low:
            return "This email is already registered. Try signing in instead."
        if "same_password" in low or "different from the old password" in low:
            return "New password must be different from your previous password."
        if "password should be at least" in low or "weak_password" in low:
            return "Password must be at least 6 characters long."
        if "unable to validate email" in low or "invalid email" in low or "invalid format" in low:
            return "Please enter a valid email address."
        if "rate limit" in low or "too many requests" in low or "over_email_send" in low or "429" in low:
            return "Too many attempts. Please try again in a few minutes."
        if "unauthorized" in low or "jwt" in low or "401" in low or "403" in low:
            return "Your session is invalid or expired. Please request a new link and try again."
        if "expired" in low or "otp_expired" in low or "invalid_grant" in low or "code verifier" in low or "flow state" in low:
            return "The reset link is invalid or expired. Please request a new password reset link."
        if "signup is disabled" in low or "signups not allowed" in low:
            return "New registrations are currently disabled."
        if "user not found" in low:
            return "No account found with this email."
        return "The request could not be completed. Please check your information and try again."

    if "email not confirmed" in low:
        return (
            "E-posta adresiniz henüz onaylanmamış. Lütfen gelen kutunuzdaki "
            "(veya spam klasöründeki) doğrulama linkine tıklayın."
        )
    if "invalid login credentials" in low or "invalid_credentials" in low:
        return "E-posta veya şifre hatalı."
    if "already registered" in low or "already been registered" in low or "user_already_exists" in low:
        return "Bu e-posta zaten kayıtlı. 'Giriş Yap' ile devam edebilirsiniz."
    if "same_password" in low or "different from the old password" in low:
        return "Yeni şifreniz eski şifrenizden farklı olmalıdır."
    if "password should be at least" in low or "weak_password" in low:
        return "Şifre en az 6 karakter olmalıdır."
    if "unable to validate email" in low or "invalid email" in low or "invalid format" in low:
        return "Lütfen geçerli bir e-posta adresi girin."
    if "rate limit" in low or "too many requests" in low or "over_email_send" in low or "429" in low:
        return "Çok fazla deneme yapıldı. Lütfen birkaç dakika sonra tekrar deneyin."
    if "unauthorized" in low or "jwt" in low or "401" in low or "403" in low:
        return "Oturum geçersiz veya süresi dolmuş. Lütfen yeni bir sıfırlama bağlantısı isteyip tekrar deneyin."
    if "expired" in low or "otp_expired" in low or "invalid_grant" in low or "code verifier" in low or "flow state" in low:
        return "Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Lütfen yeni bir bağlantı isteyin."
    if "signup is disabled" in low or "signups not allowed" in low:
        return "Yeni kayıtlar şu an devre dışı."
    if "user not found" in low:
        return "Bu e-posta ile kayıtlı hesap bulunamadı."
    return "İşlem tamamlanamadı. Lütfen bilgilerinizi kontrol edip tekrar deneyin."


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
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_email = (email or "").strip()
        if not clean_email or not password:
            return SyncResult(
                ok=False,
                message="E-posta ve şifre gereklidir." if ui_lang == "tr" else "Email and password are required.",
            )
        if not is_valid_email(clean_email):
            return SyncResult(
                ok=False,
                message=(
                    "Lütfen geçerli bir e-posta adresi girin (ör. adiniz@ornek.com)."
                    if ui_lang == "tr"
                    else "Please enter a valid email address."
                ),
            )
        if len(password) < 6:
            return SyncResult(
                ok=False,
                message="Şifre en az 6 karakter olmalıdır." if ui_lang == "tr" else "Password must be at least 6 characters long.",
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

            identities = (user or {}).get("identities")
            if not access_token and isinstance(identities, list) and len(identities) == 0:
                return SyncResult(
                    ok=False,
                    message=localize_auth_error("User already registered", ui_lang=ui_lang),
                )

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
                    "Kayıt başarılı! E-posta adresinize gönderilen doğrulama bağlantısına tıklamadan "
                    "giriş yapamazsınız. Lütfen gelen kutunuzu ve spam klasörünüzü kontrol edin."
                    if ui_lang == "tr"
                    else "Sign up successful! Please click the verification link sent to your email before signing in."
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(
                ok=False,
                message=(
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
                ),
            )

    def sign_in(self, email: str, password: str, ui_lang: str = "tr") -> SyncResult:
        """Authenticate an existing Supabase user with email and password."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_email = (email or "").strip()
        if not clean_email or not password:
            return SyncResult(
                ok=False,
                message="E-posta ve şifre gereklidir." if ui_lang == "tr" else "Email and password are required.",
            )
        if not is_valid_email(clean_email):
            return SyncResult(
                ok=False,
                message=(
                    "Lütfen geçerli bir e-posta adresi girin."
                    if ui_lang == "tr"
                    else "Please enter a valid email address."
                ),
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
                    message="Oturum doğrulanamadı. Lütfen tekrar deneyin." if ui_lang == "tr" else "Could not retrieve session token.",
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
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
                ),
            )

    def reset_password_for_email(
        self,
        email: str,
        redirect_to: str = DEFAULT_RESET_REDIRECT_URL,
        ui_lang: str = "tr",
    ) -> SyncResult:
        """Trigger a Supabase password recovery email pointing to `redirect_to`."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_email = (email or "").strip()
        if not is_valid_email(clean_email):
            return SyncResult(
                ok=False,
                message=(
                    "Lütfen geçerli bir e-posta adresi girin."
                    if ui_lang == "tr"
                    else "Please enter a valid email address."
                ),
            )
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/recover",
                params={"redirect_to": redirect_to} if redirect_to else None,
                headers=self._base_headers(),
                json={"email": clean_email},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            return SyncResult(
                ok=True,
                message=(
                    "Şifre sıfırlama bağlantısı gönderildi! Lütfen gelen kutunuzu ve spam klasörünüzü kontrol edin."
                    if ui_lang == "tr"
                    else "Password reset link sent! Please check your inbox and spam folder."
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(
                ok=False,
                message=(
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
                ),
            )

    def exchange_code_for_session(
        self,
        auth_code: str,
        code_verifier: str = "",
        ui_lang: str = "tr",
    ) -> SyncResult:
        """Exchange a Supabase PKCE `auth_code` from URL query params for a session."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_code = (auth_code or "").strip()
        if not clean_code:
            return SyncResult(
                ok=False,
                message=localize_auth_error("invalid_grant", ui_lang=ui_lang),
            )
        payload: dict[str, str] = {"auth_code": clean_code}
        if code_verifier:
            payload["code_verifier"] = code_verifier
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/token",
                params={"grant_type": "pkce"},
                headers=self._base_headers(),
                json=payload,
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            data = resp.json()
            access_token = str(data.get("access_token") or "")
            refresh_token = str(data.get("refresh_token") or "")
            user = data.get("user") or {}
            user_id = str(user.get("id") or "")
            user_email = str(user.get("email") or "")
            if not access_token:
                return SyncResult(
                    ok=False,
                    message=localize_auth_error("invalid_grant", ui_lang=ui_lang),
                )
            return SyncResult(
                ok=True,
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
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
                ),
            )

    def verify_recovery_token_hash(
        self,
        token_hash: str,
        ui_lang: str = "tr",
    ) -> SyncResult:
        """Verify a Supabase recovery `token_hash` (email template flow) and obtain a session."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        clean_hash = (token_hash or "").strip()
        if not clean_hash:
            return SyncResult(
                ok=False,
                message=localize_auth_error("otp_expired", ui_lang=ui_lang),
            )
        try:
            resp = requests.post(
                f"{self.config.url}/auth/v1/verify",
                headers=self._base_headers(),
                json={"token_hash": clean_hash, "type": "recovery"},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            data = resp.json()
            access_token = str(data.get("access_token") or "")
            refresh_token = str(data.get("refresh_token") or "")
            user = data.get("user") or {}
            user_id = str(user.get("id") or "")
            user_email = str(user.get("email") or "")
            if not access_token:
                return SyncResult(
                    ok=False,
                    message=localize_auth_error("otp_expired", ui_lang=ui_lang),
                )
            return SyncResult(
                ok=True,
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
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
                ),
            )

    def update_user_password(
        self,
        access_token: str,
        new_password: str,
        ui_lang: str = "tr",
    ) -> SyncResult:
        """Update the authenticated user's password via Supabase GoTrue `PUT /auth/v1/user`."""
        if not self.config.configured:
            return SyncResult(
                ok=False,
                message="Sistem bağlantısı henüz yapılandırılmamış." if ui_lang == "tr" else "Supabase is not configured.",
            )
        if not (access_token or "").strip():
            return SyncResult(
                ok=False,
                message=localize_auth_error("invalid_grant", ui_lang=ui_lang),
            )
        if len(new_password or "") < 6:
            return SyncResult(
                ok=False,
                message="Şifre en az 6 karakter olmalıdır." if ui_lang == "tr" else "Password must be at least 6 characters long.",
            )
        try:
            resp = requests.put(
                f"{self.config.url}/auth/v1/user",
                headers=self._base_headers(access_token.strip()),
                json={"password": new_password},
                timeout=self.config.timeout_seconds,
            )
            if not resp.ok:
                return SyncResult(ok=False, message=localize_auth_error(self._extract_error(resp), ui_lang=ui_lang))
            return SyncResult(
                ok=True,
                message=(
                    "Şifreniz başarıyla güncellendi! Yeni şifrenizle giriş yapabilirsiniz."
                    if ui_lang == "tr"
                    else "Your password has been updated! You can now sign in with your new password."
                ),
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(
                ok=False,
                message=(
                    "Sunucuya erişilemiyor. Lütfen internet bağlantınızı kontrol edip tekrar deneyin."
                    if ui_lang == "tr"
                    else "Server is unreachable. Please check your connection and try again."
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

    def set_session(self, access_token: str, refresh_token: str = "") -> SyncResult:
        """Restore a Supabase session from persisted cookies, refreshing if the access token expired."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Sistem bağlantısı henüz yapılandırılmamış.")
        clean_at = str(access_token or "").strip()
        clean_rt = str(refresh_token or "").strip()
        if not clean_at and not clean_rt:
            return SyncResult(ok=False, message="Kayıtlı oturum bulunamadı.")

        # 1) Try validating existing access_token via GET /auth/v1/user
        if clean_at:
            try:
                resp = requests.get(
                    f"{self.config.url}/auth/v1/user",
                    headers=self._base_headers(clean_at),
                    timeout=self.config.timeout_seconds,
                )
                if resp.ok:
                    user = resp.json() if resp.content else {}
                    uid = str(user.get("id") or "")
                    email = str(user.get("email") or "")
                    if uid:
                        return SyncResult(
                            ok=True,
                            session=SupabaseSession(
                                user_id=uid,
                                email=email,
                                access_token=clean_at,
                                refresh_token=clean_rt,
                            ),
                            data={"refreshed": False},
                        )
            except (requests.RequestException, ValueError, OSError):
                pass

        # 2) Fall back to rotating session via refresh_token
        if clean_rt:
            try:
                r_resp = requests.post(
                    f"{self.config.url}/auth/v1/token",
                    params={"grant_type": "refresh_token"},
                    headers=self._base_headers(),
                    json={"refresh_token": clean_rt},
                    timeout=self.config.timeout_seconds,
                )
                if r_resp.ok:
                    body = r_resp.json() if r_resp.content else {}
                    new_at = str(body.get("access_token") or "")
                    new_rt = str(body.get("refresh_token") or clean_rt)
                    user = body.get("user") if isinstance(body.get("user"), dict) else {}
                    uid = str(user.get("id") or "")
                    email = str(user.get("email") or "")
                    if new_at and not uid:
                        u_resp = requests.get(
                            f"{self.config.url}/auth/v1/user",
                            headers=self._base_headers(new_at),
                            timeout=self.config.timeout_seconds,
                        )
                        if u_resp.ok:
                            u_body = u_resp.json() if u_resp.content else {}
                            uid = str(u_body.get("id") or "")
                            email = str(u_body.get("email") or "")
                    if new_at and uid:
                        return SyncResult(
                            ok=True,
                            session=SupabaseSession(
                                user_id=uid,
                                email=email,
                                access_token=new_at,
                                refresh_token=new_rt,
                            ),
                            data={"refreshed": True},
                        )
            except (requests.RequestException, ValueError, OSError):
                pass

        return SyncResult(ok=False, message="Oturum süresi doldu.")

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

    def upsert_card_progress(
        self,
        session: SupabaseSession,
        namespace: str,
        card_id: str,
        record: dict[str, Any],
    ) -> SyncResult:
        """Upsert one SM-2 card record into `public.user_card_progress` under RLS."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Supabase yapılandırılmamış.")
        norm = normalize_card_progress(record)
        row_payload = {
            "user_id": session.user_id,
            "namespace": str(namespace or "vocab.en"),
            "card_id": str(card_id),
            "ease_factor": float(norm["ease_factor"]),
            "interval_days": float(norm["interval"]),
            "repetitions": int(norm["repetitions"]),
            "next_review_date": norm["next_review_date"] or utc_now_iso(),
            "lapses": int(norm["lapses"]),
            "consecutive_again": int(norm["consecutive_again"]),
            "is_leech": bool(norm["is_leech"]),
            "status": str(norm["status"] or "new"),
            "mnemonic": str(norm.get("mnemonic") or "").strip(),
            "last_rating": str(norm["rating"] or "") or None,
            "last_reviewed_at": norm["last_reviewed_at"] or utc_now_iso(),
            "updated_at": utc_now_iso(),
        }

        def _do_upsert(tok: str) -> requests.Response:
            headers = self._base_headers(tok)
            headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
            return requests.post(
                f"{self.config.url}/rest/v1/user_card_progress",
                params={"on_conflict": "user_id,namespace,card_id"},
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
            return SyncResult(ok=True, session=active_session, message="Kart ilerlemesi buluta kaydedildi.")
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Kart ilerlemesi buluta yazılamadı.", session=active_session)

    def delete_card_progress(
        self,
        session: SupabaseSession,
        namespace: str,
        card_id: str,
    ) -> SyncResult:
        """Delete a card progress row from `public.user_card_progress` (used by Undo on new cards)."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Supabase yapılandırılmamış.")

        def _do_delete(tok: str) -> requests.Response:
            return requests.delete(
                f"{self.config.url}/rest/v1/user_card_progress",
                params={
                    "user_id": f"eq.{session.user_id}",
                    "namespace": f"eq.{namespace}",
                    "card_id": f"eq.{card_id}",
                },
                headers=self._base_headers(tok),
                timeout=self.config.timeout_seconds,
            )

        active_session = session
        try:
            resp = _do_delete(active_session.access_token)
            if resp.status_code == 401 and active_session.refresh_token:
                refreshed = self.refresh_session(active_session)
                if refreshed.ok and refreshed.session:
                    active_session = refreshed.session
                    resp = _do_delete(active_session.access_token)
            if not resp.ok:
                return SyncResult(ok=False, message=self._extract_error(resp), session=active_session)
            return SyncResult(ok=True, session=active_session)
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Kart ilerlemesi buluttan silinemedi.", session=active_session)

    def load_card_progress_rows(
        self,
        session: SupabaseSession,
        namespace: str = "",
    ) -> SyncResult:
        """Fetch all SM-2 card progress rows for the signed-in user from `public.user_card_progress`."""
        if not self.config.configured:
            return SyncResult(ok=False, message="Supabase yapılandırılmamış.")

        params: dict[str, str] = {
            "user_id": f"eq.{session.user_id}",
            "select": (
                "namespace,card_id,ease_factor,interval_days,repetitions,"
                "next_review_date,lapses,consecutive_again,is_leech,status,"
                "mnemonic,last_rating,last_reviewed_at,updated_at"
            ),
        }
        if namespace:
            params["namespace"] = f"eq.{namespace}"

        def _do_get(tok: str) -> requests.Response:
            return requests.get(
                f"{self.config.url}/rest/v1/user_card_progress",
                params=params,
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
            return SyncResult(
                ok=True,
                data={"rows": rows if isinstance(rows, list) else []},
                session=active_session,
            )
        except (requests.RequestException, ValueError, OSError):
            return SyncResult(ok=False, message="Kart ilerlemeleri buluttan okunamadı.", session=active_session)
