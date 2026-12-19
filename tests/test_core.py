"""Unit tests covering schema migration, namespace isolation, safe merges, import/export, and offline AI fallback."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.ai_assistant import (
    AIConfig,
    draft_vocab_candidates,
    explain_vocab_card,
    generate_vocab_practice,
    probe_ollama,
    send_chat_message,
)
from src.importer import (
    export_vocab_to_quizlet_tsv,
    parse_vocab_csv,
    parse_vocab_json,
    parse_vocab_lines,
)
from src.scaffold import scaffold_course, scaffold_language
from src.storage import StudyHubStorage
from unittest.mock import MagicMock, patch

from src.supabase_sync import (
    DEFAULT_RESET_REDIRECT_URL,
    SupabaseConfig,
    SupabaseSession,
    SupabaseSyncClient,
    is_valid_email,
    localize_auth_error,
    state_to_supabase_payload,
    supabase_row_to_state,
)


class TestStudyHubCore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "data" / "vocab").mkdir(parents=True)
        (self.root / "data" / "progress").mkdir(parents=True)
        (self.root / "data" / "courses").mkdir(parents=True)

        seed_payload = {
            "schema_version": 1,
            "language": "en",
            "source": "Oxford 5000 Test Seed",
            "entries": [
                {
                    "id": "en:allocate:verb",
                    "term": "allocate",
                    "language": "en",
                    "level": "B2",
                    "group": "business_economics",
                    "pos": "verb",
                    "meaning": "to distribute resources for a specific purpose",
                    "example": "Teams allocate budget quarterly.",
                    "notes": "Noun: allocation",
                    "source_list": "oxford_5000",
                    "tags": ["finance"],
                },
                {
                    "id": "en:figure-out:phrasal-verb",
                    "term": "figure out",
                    "language": "en",
                    "level": "B1",
                    "group": "phrasal_verbs",
                    "pos": "phrasal verb",
                    "meaning": "to understand or solve something",
                    "example": "We figured out the bottleneck.",
                    "notes": "Separable phrasal verb",
                    "source_list": "phrasal_verbs_supplement",
                    "tags": ["problem-solving"],
                },
            ],
        }
        (self.root / "data" / "vocab" / "en_oxford_seed.json").write_text(
            json.dumps(seed_payload, indent=2), encoding="utf-8"
        )
        self.storage = StudyHubStorage(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_state_migration_preserves_legacy_progress_and_strips_api_key(self) -> None:
        legacy_state = {
            "schema_version": 0,
            "preferences": {
                "theme": "light",
                "ai": {"enabled": True, "external_api_key": "sk-should-be-stripped"},
            },
            "progress": {
                "en:allocate:verb": {"rating": "again", "again_count": 2, "streak": 0}
            },
            "decks": {
                "my-deck": {
                    "id": "my-deck",
                    "name": "My Legacy Deck",
                    "card_ids": ["en:allocate:verb"],
                }
            },
            "review_queue": ["en:allocate:verb"],
        }
        (self.root / "data" / "progress" / "state.json").write_text(
            json.dumps(legacy_state), encoding="utf-8"
        )

        migrated = self.storage.load_state("en")
        self.assertEqual(migrated["schema_version"], 1)
        self.assertNotIn("external_api_key", migrated["preferences"]["ai"])
        en_bucket = migrated["namespaces"]["vocab"]["en"]
        self.assertIn("en:allocate:verb", en_bucket["progress"])
        self.assertIn("my-deck", en_bucket["decks"])
        self.assertIn("en:allocate:verb", en_bucket["review_queue"])
        backups = list((self.root / "data" / "progress").glob("state.backup.*.json"))
        self.assertEqual(len(backups), 1)

    def test_bulk_merge_never_wipes_progress_and_skips_duplicates(self) -> None:
        state = self.storage.load_state("en")
        self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "hard")

        csv_text = (
            "term,level,group,pos,meaning,example\n"
            "allocate,B2,business_economics,verb,duplicate meaning,duplicate example\n"
            "mitigate,C1,formal_written,verb,to make less severe,Diversification helps mitigate risk.\n"
        )
        parsed = parse_vocab_csv(csv_text, default_language="en")
        self.assertEqual(len(parsed.rows), 2)
        report = self.storage.merge_vocab_entries("en", parsed.rows, state=state)
        self.assertEqual(report.added, 1)
        self.assertEqual(report.skipped_duplicates, 1)
        self.assertEqual(report.total_after, 3)

        reloaded_state = self.storage.load_state("en")
        self.assertEqual(
            reloaded_state["namespaces"]["vocab"]["en"]["progress"]["en:allocate:verb"]["rating"],
            "hard",
        )
        self.assertIn("en:allocate:verb", reloaded_state["namespaces"]["vocab"]["en"]["review_queue"])

    def test_multi_deck_pos_independent_membership_and_review_queue(self) -> None:
        state = self.storage.load_state("en")
        deck_a = self.storage.create_deck(state, "vocab", "en", "Exam Core")
        deck_b = self.storage.create_deck(state, "vocab", "en", "Speaking Drill")

        # Same card belongs to multiple decks regardless of POS/level/group
        self.storage.set_card_decks(
            state, "vocab", "en", "en:figure-out:phrasal-verb", [deck_a["id"], deck_b["id"]]
        )
        decks_for_card = self.storage.get_card_decks(state, "vocab", "en", "en:figure-out:phrasal-verb")
        self.assertEqual({d["id"] for d in decks_for_card}, {deck_a["id"], deck_b["id"]})

        # Again & Hard enter queue; Good removes from queue
        self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "again")
        self.storage.record_rating(state, "vocab", "en", "en:figure-out:phrasal-verb", "hard")
        queue = self.storage.get_review_queue_ids(state, "vocab", "en")
        self.assertEqual(set(queue), {"en:allocate:verb", "en:figure-out:phrasal-verb"})

        self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "good")
        queue_after = self.storage.get_review_queue_ids(state, "vocab", "en")
        self.assertEqual(queue_after, ["en:figure-out:phrasal-verb"])

    def test_strict_namespace_isolation_between_vocab_languages_and_courses(self) -> None:
        scaffold_language(self.root, "de", name="German", native_name="Deutsch", speech_locale="de-DE")
        scaffold_course(self.root, "genel_isletme", title="Genel İşletme", language="tr", term="2026-Fall")

        self.storage.merge_course_cards(
            "genel_isletme",
            [{"topic": "Unit 1", "prompt": "İşletme nedir?", "answer": "İhtiyaçları karşılayan ekonomik birim."}],
        )
        course = self.storage.load_course("genel_isletme")
        self.assertIsNotNone(course)
        assert course is not None
        course_card_id = course["cards"][0]["id"]

        state = self.storage.load_state("en")
        self.storage.record_rating(state, "courses", "genel_isletme", course_card_id, "again")

        en_queue = self.storage.get_review_queue_ids(state, "vocab", "en")
        de_queue = self.storage.get_review_queue_ids(state, "vocab", "de")
        course_queue = self.storage.get_review_queue_ids(state, "courses", "genel_isletme")

        self.assertEqual(en_queue, [])
        self.assertEqual(de_queue, [])
        self.assertEqual(course_queue, [course_card_id])
        self.assertEqual(len(self.storage.load_vocab_entries("en")), 2)
        self.assertEqual(len(self.storage.load_vocab_entries("de")), 0)

    def test_importers_and_quizlet_tsv_export(self) -> None:
        line_res = parse_vocab_lines(
            "cut back on | to reduce spending | Cut back on fees. | B2 | phrasal_verbs | phrasal verb\n"
            "resilient - able to recover quickly"
        )
        self.assertEqual(len(line_res.rows), 2)
        self.assertEqual(line_res.errors, [])

        json_res = parse_vocab_json('[{"term": "coherent", "meaning": "logical and clear", "level": "C1"}]')
        self.assertEqual(len(json_res.rows), 1)

        tsv = export_vocab_to_quizlet_tsv(line_res.rows, include_example=True)
        tsv_lines = tsv.splitlines()
        self.assertEqual(len(tsv_lines), 2)
        self.assertIn("\t", tsv_lines[0])
        self.assertTrue(tsv_lines[0].startswith("cut back on\t"))

    def test_ai_silent_offline_fallback_never_crashes(self) -> None:
        offline_cfg = AIConfig(enabled=False)
        sample_card = self.storage.load_vocab_entries("en")[0]

        exp = explain_vocab_card(offline_cfg, sample_card)
        self.assertTrue(exp.offline_fallback)
        self.assertEqual(exp.mode, "offline")
        self.assertIn("allocate", exp.content)

        prac = generate_vocab_practice(offline_cfg, [sample_card])
        self.assertTrue(prac.offline_fallback)
        self.assertIn("________", prac.content)

        # Unreachable local Ollama port must also fall back silently
        unreachable_cfg = AIConfig(enabled=True, ollama_base_url="http://127.0.0.1:19999", timeout_seconds=2)
        health = probe_ollama(unreachable_cfg.ollama_base_url, timeout_seconds=1)
        self.assertFalse(health.reachable)

        draft = draft_vocab_candidates(unreachable_cfg, topic_prompt="inflation terms", language="en")
        self.assertTrue(draft.offline_fallback)
        self.assertEqual(draft.staged_rows, [])

    def test_chat_missing_api_keys_are_polite_and_non_crashing(self) -> None:
        gemini_cfg = AIConfig(provider="gemini", gemini_model="gemini-2.5-flash", gemini_api_key="")
        res_gem = send_chat_message(gemini_cfg, history=[], user_message="Explain 'mitigate'")
        self.assertFalse(res_gem.ok)
        self.assertIn("Gemini", res_gem.content)

        gpt_cfg = AIConfig(provider="chatgpt", openai_model="gpt-4o-mini", openai_api_key="")
        res_gpt = send_chat_message(gpt_cfg, history=[], user_message="Explain 'mitigate'")
        self.assertFalse(res_gpt.ok)
        self.assertIn("ChatGPT", res_gpt.content)

        ollama_cfg = AIConfig(provider="ollama", ollama_base_url="http://127.0.0.1:19999", timeout_seconds=2)
        res_ol = send_chat_message(ollama_cfg, history=[], user_message="Hello")
        self.assertFalse(res_ol.ok)
        self.assertIn("Ollama", res_ol.content)

    def test_supabase_payload_roundtrip_and_cloud_isolation(self) -> None:
        state = self.storage.load_state("en")
        state["preferences"]["ai"]["gemini_api_key"] = "secret-must-not-sync"
        deck = self.storage.create_deck(
            state, "vocab", "en", "Cloud Deck", "Synced deck", ["en:allocate:verb"]
        )
        self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "again")

        progress_data, custom_decks = state_to_supabase_payload(state)
        self.assertIsInstance(custom_decks, list)
        self.assertEqual(len(custom_decks), 1)
        self.assertEqual(custom_decks[0]["id"], deck["id"])
        self.assertEqual(custom_decks[0]["namespace_kind"], "vocab")
        self.assertEqual(custom_decks[0]["namespace_key"], "en")
        self.assertNotIn("gemini_api_key", progress_data["preferences"]["ai"])

        rehydrated = supabase_row_to_state(
            {"progress_data": progress_data, "custom_decks": custom_decks},
            fallback_state=self.storage.load_state("en"),
        )
        en_bucket = rehydrated["namespaces"]["vocab"]["en"]
        self.assertIn(deck["id"], en_bucket["decks"])
        self.assertEqual(en_bucket["progress"]["en:allocate:verb"]["rating"], "again")
        self.assertIn("en:allocate:verb", en_bucket["review_queue"])

        # Cloud-only storage must call save_hook without mutating local state.json
        saved_snapshots: list[dict] = []
        cloud_storage = StudyHubStorage(
            self.root, save_hook=lambda s: saved_snapshots.append(s), persist_local=False
        )
        before_local = (self.root / "data" / "progress" / "state.json").read_text(encoding="utf-8")
        cloud_storage.record_rating(rehydrated, "vocab", "en", "en:figure-out:phrasal-verb", "good")
        after_local = (self.root / "data" / "progress" / "state.json").read_text(encoding="utf-8")
        self.assertEqual(before_local, after_local)
        self.assertEqual(len(saved_snapshots), 1)

        # Unconfigured Supabase client fails gracefully without throwing
        unconf_client = SupabaseSyncClient(SupabaseConfig())
        self.assertFalse(unconf_client.sign_in("a@b.com", "pw").ok)
        self.assertFalse(
            unconf_client.load_user_progress(SupabaseSession("uid", "a@b.com", "tok")).ok
        )

        # Turkish localization of Supabase GoTrue auth errors
        self.assertIn("onaylanmamış", localize_auth_error("Email not confirmed", ui_lang="tr"))
        self.assertIn("spam", localize_auth_error("Email not confirmed", ui_lang="tr").lower())
        self.assertIn("hatalı", localize_auth_error("Invalid login credentials", ui_lang="tr"))
        self.assertIn("zaten kayıtlı", localize_auth_error("User already registered", ui_lang="tr"))
        self.assertIn("6 karakter", localize_auth_error("Password should be at least 6 characters", ui_lang="tr"))
        self.assertIn("farklı", localize_auth_error("same_password", ui_lang="tr"))
        self.assertIn("süresi dolmuş", localize_auth_error("otp_expired", ui_lang="tr"))
        self.assertIn("geçerli bir e-posta", localize_auth_error("Unable to validate email address", ui_lang="tr"))
        self.assertIn("Çok fazla deneme", localize_auth_error("over_email_send_rate_limit", ui_lang="tr"))
        self.assertIn("oturum", localize_auth_error("JWT expired", ui_lang="tr").lower())
        # Unknown raw English error must never leak through
        unknown_tr = localize_auth_error("SomeWeirdInternalGoTrueError XYZ_99", ui_lang="tr")
        self.assertNotIn("SomeWeirdInternalGoTrueError", unknown_tr)
        self.assertNotIn("XYZ_99", unknown_tr)

    def test_email_validation_and_password_recovery_flow(self) -> None:
        # Valid emails
        self.assertTrue(is_valid_email("user@example.com"))
        self.assertTrue(is_valid_email("first.last+tag@sub.domain.edu.tr"))
        # Invalid/fake emails
        for bad in ("", "notanemail", "a@b", "a@b.", "a@b.c", "a b@example.com", "a..b@example.com", ".a@example.com", "a@.example.com", "a@example.123"):
            self.assertFalse(is_valid_email(bad), f"Expected invalid email: {bad!r}")

        client = SupabaseSyncClient(SupabaseConfig(url="https://example.supabase.co", anon_key="anon-key"))

        # Validation guards before HTTP call
        self.assertFalse(client.reset_password_for_email("fake-email").ok)
        self.assertFalse(client.sign_up("fake-email", "123456").ok)
        self.assertFalse(client.sign_up("user@example.com", "123").ok)
        self.assertFalse(client.update_user_password("tok", "123").ok)
        self.assertFalse(client.update_user_password("", "123456").ok)

        # Already-registered email returning HTTP 200 with empty identities
        dup_resp = MagicMock(ok=True, status_code=200)
        dup_resp.json.return_value = {"user": {"id": "u1", "email": "user@example.com", "identities": []}}
        with patch("src.supabase_sync.requests.post", return_value=dup_resp):
            dup_res = client.sign_up("user@example.com", "123456", ui_lang="tr")
            self.assertFalse(dup_res.ok)
            self.assertIn("zaten kayıtlı", dup_res.message)

        # Successful sign-up requiring confirmation includes Turkish inbox/spam notice
        ok_signup = MagicMock(ok=True, status_code=200)
        ok_signup.json.return_value = {"user": {"id": "u2", "email": "new@example.com", "identities": [{"id": "i1"}]}}
        with patch("src.supabase_sync.requests.post", return_value=ok_signup):
            reg_res = client.sign_up("new@example.com", "123456", ui_lang="tr")
            self.assertTrue(reg_res.ok)
            self.assertTrue(reg_res.needs_email_confirmation)
            self.assertIn("doğrulama", reg_res.message)
            self.assertIn("spam", reg_res.message.lower())

        # Password reset email sends exact redirect_to
        ok_reset = MagicMock(ok=True, status_code=200)
        with patch("src.supabase_sync.requests.post", return_value=ok_reset) as mock_post:
            rec_res = client.reset_password_for_email("user@example.com", redirect_to=DEFAULT_RESET_REDIRECT_URL)
            self.assertTrue(rec_res.ok)
            self.assertIn("spam", rec_res.message.lower())
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["params"]["redirect_to"], DEFAULT_RESET_REDIRECT_URL)
            self.assertEqual(kwargs["json"], {"email": "user@example.com"})

        # PKCE exchange + update_user_password
        ok_pkce = MagicMock(ok=True, status_code=200)
        ok_pkce.json.return_value = {
            "access_token": "acc-123",
            "refresh_token": "ref-123",
            "user": {"id": "u1", "email": "user@example.com"},
        }
        with patch("src.supabase_sync.requests.post", return_value=ok_pkce):
            ex_res = client.exchange_code_for_session("pkce-code")
            self.assertTrue(ex_res.ok)
            self.assertIsNotNone(ex_res.session)
            assert ex_res.session is not None
            self.assertEqual(ex_res.session.access_token, "acc-123")

        ok_upd = MagicMock(ok=True, status_code=200)
        with patch("src.supabase_sync.requests.put", return_value=ok_upd) as mock_put:
            upd_res = client.update_user_password("acc-123", "newpass123")
            self.assertTrue(upd_res.ok)
            self.assertIn("güncellendi", upd_res.message)
            _, kwargs = mock_put.call_args
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer acc-123")
            self.assertEqual(kwargs["json"], {"password": "newpass123"})


if __name__ == "__main__":
    unittest.main()
