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
    parse_deck_upload,
    parse_vocab_csv,
    parse_vocab_json,
    parse_vocab_lines,
    parse_vocab_tsv,
)
from src.scaffold import scaffold_course, scaffold_language
from src.storage import StudyHubStorage
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from src.srs import (
    DEFAULT_EASE_FACTOR,
    MIN_EASE_FACTOR,
    apply_daily_limits,
    build_activity_heatmap,
    build_cloze_prompt,
    build_quiz_question,
    check_cloze_answer,
    compute_sm2,
    compute_study_analytics,
    compute_target_date_plan,
    count_study_buckets,
    diff_typed_answer,
    extract_card_details,
    highlight_term_html,
    preview_sm2_intervals,
)
from src.supabase_sync import (
    DEFAULT_RESET_REDIRECT_URL,
    SupabaseConfig,
    SupabaseSession,
    SupabaseSyncClient,
    is_valid_email,
    localize_auth_error,
    merge_card_progress_rows_into_state,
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

    def test_sm2_algorithm_leech_undo_and_previews(self) -> None:
        t0 = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
        # New card preview labels
        pv = preview_sm2_intervals(None, now=t0)
        self.assertEqual(pv["again"], "<10 dk")
        self.assertEqual(pv["hard"], "1 gün")
        self.assertEqual(pv["good"], "1 gün")
        self.assertEqual(pv["easy"], "4 gün")

        # Good progression: 1d -> 6d -> ~15d -> ~38d (mastered)
        r1 = compute_sm2(None, "good", now=t0)
        self.assertEqual(r1["ease_factor"], DEFAULT_EASE_FACTOR)
        self.assertEqual(r1["interval"], 1.0)
        self.assertEqual(r1["repetitions"], 1)
        self.assertEqual(r1["status"], "reviewing")

        r2 = compute_sm2(r1, "good", now=t0)
        self.assertEqual(r2["interval"], 6.0)
        self.assertEqual(r2["repetitions"], 2)

        r3 = compute_sm2(r2, "good", now=t0)
        self.assertEqual(r3["interval"], 15.0)
        self.assertEqual(r3["status"], "reviewing")

        r4 = compute_sm2(r3, "good", now=t0)
        self.assertGreaterEqual(r4["interval"], 21.0)
        self.assertEqual(r4["status"], "mastered")

        # Hard increases ~1.2x and decreases ease factor
        rh = compute_sm2(r3, "hard", now=t0)
        self.assertEqual(rh["interval"], 18.0)
        self.assertLess(rh["ease_factor"], r3["ease_factor"])

        # Easy boosts ease factor and gives longer interval
        re_ = compute_sm2(r3, "easy", now=t0)
        self.assertGreater(re_["ease_factor"], r3["ease_factor"])
        self.assertGreater(re_["interval"], r4["interval"])

        # Leech after 4 consecutive 'again' ratings & ease floor at 1.3
        cur = None
        for i in range(4):
            cur = compute_sm2(cur, "again", now=t0)
            self.assertEqual(cur["consecutive_again"], i + 1)
            self.assertEqual(cur["lapses"], i + 1)
            self.assertEqual(cur["status"], "learning")
            self.assertGreaterEqual(cur["ease_factor"], MIN_EASE_FACTOR)
        assert cur is not None
        self.assertTrue(cur["is_leech"])

        # Ease floor after many 'again' presses
        for _ in range(10):
            cur = compute_sm2(cur, "again", now=t0)
        self.assertEqual(cur["ease_factor"], MIN_EASE_FACTOR)

        # Easy clears leech flag immediately
        cleared = compute_sm2(cur, "easy", now=t0)
        self.assertFalse(cleared["is_leech"])

        # Storage Undo restores prior record, queue & daily log
        state = self.storage.load_state("en")
        today_iso = datetime.now(timezone.utc).date().isoformat()
        snap = {
            "card_id": "en:allocate:verb",
            "prev_record": None,
            "prev_queue": [],
            "day_iso": today_iso,
            "prev_daily_count": 0,
        }
        self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "again")
        self.assertIn("en:allocate:verb", state["namespaces"]["vocab"]["en"]["progress"])
        self.assertEqual(state["study_stats"]["daily_log"][today_iso], 1)

        self.storage.restore_card_snapshot(state, "vocab", "en", snap)
        self.assertNotIn("en:allocate:verb", state["namespaces"]["vocab"]["en"]["progress"])
        self.assertEqual(state["namespaces"]["vocab"]["en"]["review_queue"], [])
        self.assertEqual(state["study_stats"]["daily_log"][today_iso], 0)

    def test_card_details_typing_diff_quiz_and_analytics(self) -> None:
        sample = {
            "id": "en:above:adverb",
            "term": "above",
            "level": "A1",
            "pos": "adverb",
            "meaning": "at or to a higher place",
            "meaning_tr": "üzerinde, yukarısında",
            "example": "Put it on the shelf above.",
            "notes": "UK /əˈbʌv/",
            "explanation_tr": "(A1 · zarf) Diğer Türkçe karşılıkları: yukarıda. Sık kullanılan kalıplar: above average, above all. Eş anlamlılar: over, higher than. Zıt anlamlılar: below, under.",
        }
        det = extract_card_details(sample)
        self.assertEqual(det["ipa"], "/əˈbʌv/")
        self.assertIn("above average", det["collocations"])
        self.assertIn("over", det["synonyms"])
        self.assertIn("below", det["antonyms"])
        self.assertIn('<strong class="sh-hl-term">above</strong>', highlight_term_html(det["examples"][0], "above"))

        # Typing diff
        ok_diff = diff_typed_answer("  ABOVE ", "above")
        self.assertTrue(ok_diff["is_correct"])
        bad_diff = diff_typed_answer("abvoe", "above")
        self.assertFalse(bad_diff["is_correct"])
        self.assertIn("sh-diff-", bad_diff["typed_html"])
        self.assertIn("sh-diff-", bad_diff["expected_html"])

        # Quiz builder with 4 unique options
        pool = [
            sample,
            {"id": "en:below:adv", "term": "below", "level": "A1", "pos": "adverb", "meaning": "lower", "meaning_tr": "aşağıda"},
            {"id": "en:near:adv", "term": "near", "level": "A1", "pos": "adverb", "meaning": "close", "meaning_tr": "yakında"},
            {"id": "en:far:adv", "term": "far", "level": "A1", "pos": "adverb", "meaning": "distant", "meaning_tr": "uzakta"},
        ]
        q = build_quiz_question(sample, primary_pool=pool, fallback_pool=pool, direction="en_to_tr", seed=7)
        self.assertEqual(len(q["options"]), 4)
        self.assertEqual(len(set(q["options"])), 4)
        self.assertEqual(q["options"][q["correct_index"]], q["correct_text"])

        # Analytics streak & 7-day chart
        now = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
        d0 = now.date().isoformat()
        d1 = (now.date() - timedelta(days=1)).isoformat()
        d2 = (now.date() - timedelta(days=2)).isoformat()
        analytics = compute_study_analytics(
            entries=pool,
            progress_map={
                "en:above:adverb": compute_sm2(
                    compute_sm2(compute_sm2(compute_sm2(None, "good", now), "good", now), "good", now), "good", now
                )
            },
            study_stats={"daily_goal": 20, "daily_log": {d0: 5, d1: 12, d2: 8}},
            now=now,
        )
        self.assertEqual(analytics["streak_days"], 3)
        self.assertEqual(analytics["today_count"], 5)
        self.assertEqual(analytics["daily_goal"], 20)
        self.assertEqual(analytics["mastery_pct"], 25.0)
        self.assertEqual(len(analytics["last_7_days"]), 7)
        self.assertEqual(count_study_buckets(pool, {}, now=now)["new"], 4)

    def test_supabase_card_progress_upsert_delete_and_merge(self) -> None:
        client = SupabaseSyncClient(SupabaseConfig(url="https://example.supabase.co", anon_key="anon"))
        sess = SupabaseSession("uid-1", "a@b.com", "tok-1")
        rec = compute_sm2(None, "good")

        ok_post = MagicMock(ok=True, status_code=201)
        with patch("src.supabase_sync.requests.post", return_value=ok_post) as mock_post:
            res = client.upsert_card_progress(sess, "vocab.en", "en:allocate:verb", rec)
            self.assertTrue(res.ok)
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["params"]["on_conflict"], "user_id,namespace,card_id")
            self.assertEqual(kwargs["json"]["card_id"], "en:allocate:verb")
            self.assertEqual(kwargs["json"]["namespace"], "vocab.en")

        ok_del = MagicMock(ok=True, status_code=204)
        with patch("src.supabase_sync.requests.delete", return_value=ok_del):
            self.assertTrue(client.delete_card_progress(sess, "vocab.en", "en:allocate:verb").ok)

        state = self.storage.load_state("en")
        merged = merge_card_progress_rows_into_state(
            state,
            [
                {
                    "namespace": "vocab.en",
                    "card_id": "en:allocate:verb",
                    "ease_factor": 2.65,
                    "interval_days": 10,
                    "repetitions": 2,
                    "next_review_date": "2026-12-29T10:00:00Z",
                    "lapses": 0,
                    "consecutive_again": 0,
                    "is_leech": False,
                    "status": "reviewing",
                    "last_rating": "easy",
                    "last_reviewed_at": "2026-12-19T10:00:00Z",
                }
            ],
        )
        self.assertEqual(merged, 1)
        stored = state["namespaces"]["vocab"]["en"]["progress"]["en:allocate:verb"]
        self.assertEqual(stored["ease_factor"], 2.65)
        self.assertEqual(stored["status"], "reviewing")
        self.assertEqual(stored["rating"], "easy")

    def test_advanced_seven_features_cloze_limits_mnemonic_resume_and_tsv(self) -> None:
        # 1. Cloze prompt masking & inflected surface word check
        card = {
            "id": "en:allocate:verb",
            "term": "allocate",
            "level": "B2",
            "pos": "verb",
            "meaning": "to distribute resources",
            "meaning_tr": "tahsis etmek",
            "example": "They allocated more funds to education.",
        }
        cloze = build_cloze_prompt(card)
        self.assertIn("_____", cloze["masked_sentence"])
        self.assertEqual(cloze["expected_surface"], "allocated")
        self.assertTrue(check_cloze_answer("allocate", cloze)["is_correct"])
        self.assertTrue(check_cloze_answer("ALLOCATED", cloze)["is_correct"])
        wrong_c = check_cloze_answer("allocat", cloze)
        self.assertFalse(wrong_c["is_correct"])
        self.assertIn("sh-diff-", wrong_c["expected_html"])

        # Fallback cloze when example doesn't include term
        fb = build_cloze_prompt({"id": "x", "term": "resilient", "meaning": "able to recover"})
        self.assertIn("_____", fb["masked_sentence"])

        # 2. Personal mnemonic preserved across SM-2 ratings & synced
        state = self.storage.load_state("en")
        m_rec = self.storage.save_card_mnemonic(state, "vocab", "en", "en:allocate:verb", "al-loka-te = yer ayırmak")
        self.assertEqual(m_rec["mnemonic"], "al-loka-te = yer ayırmak")
        after_rate = self.storage.record_rating(state, "vocab", "en", "en:allocate:verb", "good")
        self.assertEqual(after_rate["mnemonic"], "al-loka-te = yer ayırmak")

        # Merge remote row with mnemonic
        merge_card_progress_rows_into_state(
            state,
            [
                {
                    "namespace": "vocab.en",
                    "card_id": "en:figure-out:phrasal-verb",
                    "ease_factor": 2.5,
                    "interval_days": 1,
                    "repetitions": 1,
                    "status": "reviewing",
                    "mnemonic": "şekli çözmek",
                    "last_rating": "good",
                    "last_reviewed_at": "2026-12-19T12:00:00Z",
                }
            ],
        )
        self.assertEqual(
            state["namespaces"]["vocab"]["en"]["progress"]["en:figure-out:phrasal-verb"]["mnemonic"],
            "şekli çözmek",
        )

        # 3. Daily card limits (new vs review cap & priority)
        now = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
        today_iso = now.date().isoformat()
        pool = [
            {"id": "new1"},
            {"id": "new2"},
            {"id": "rev1"},
            {"id": "rev2"},
        ]
        pmap = {
            "rev1": compute_sm2(None, "hard", now),
            "rev2": compute_sm2(None, "good", now),
        }
        stats = {"daily_breakdown": {today_iso: {"new": 1, "review": 1}}}
        lim = apply_daily_limits(pool, pmap, stats, daily_new_limit=2, daily_review_limit=2, enforce=True, now=now)
        self.assertEqual(lim["new_remaining"], 1)
        self.assertEqual(lim["review_remaining"], 1)
        self.assertEqual([c["id"] for c in lim["cards"]], ["rev1", "new1"])
        self.assertEqual(lim["capped_new"], 1)
        self.assertEqual(lim["capped_review"], 1)

        # 4. Active session checkpoint persistence
        self.storage.save_active_session(
            state,
            {"date": today_iso, "study_mode": "all_vocab", "activity_mode": "cloze", "card_index": 3, "completed_count": 7, "total_count": 20},
        )
        reloaded = self.storage.load_state("en")
        self.assertEqual(reloaded["active_session"]["completed_count"], 7)
        self.assertEqual(reloaded["active_session"]["activity_mode"], "cloze")

        # 5. Quizlet/Anki TSV & auto-detect deck upload parser
        tsv_raw = "allocate\ttahsis etmek — to distribute — Ex: Allocate budget.\nresilient\tdayanıklı"
        tsv_res = parse_vocab_tsv(tsv_raw)
        self.assertEqual(len(tsv_res.rows), 2)
        self.assertEqual(tsv_res.rows[0]["meaning_tr"], "tahsis etmek")
        self.assertEqual(tsv_res.rows[0]["example"], "Allocate budget.")
        self.assertEqual(tsv_res.rows[1]["meaning_tr"], "dayanıklı")

        auto_csv = parse_deck_upload("my_deck.csv", "term,meaning\npragmatic,practical")
        self.assertEqual(len(auto_csv.rows), 1)
        auto_tsv = parse_deck_upload("quizlet.tsv", "coherent\ttutarlı")
        self.assertEqual(len(auto_tsv.rows), 1)

    def test_heatmap_target_planner_multi_example_and_set_session(self) -> None:
        # 1. 90-day GitHub-style activity heatmap
        now = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
        d0 = now.date().isoformat()
        d1 = (now.date() - timedelta(days=1)).isoformat()
        d2 = (now.date() - timedelta(days=10)).isoformat()
        d3 = (now.date() - timedelta(days=20)).isoformat()
        hm = build_activity_heatmap(
            {"daily_log": {d0: 35, d1: 18, d2: 7, d3: 2}},
            days=90,
            now=now,
        )
        self.assertEqual(len(hm["days"]), 90)
        self.assertEqual(hm["active_days"], 4)
        self.assertEqual(hm["total_reviews"], 62)
        levels_by_iso = {c["iso"]: c["level"] for c in hm["days"]}
        self.assertEqual(levels_by_iso[d0], 4)
        self.assertEqual(levels_by_iso[d1], 3)
        self.assertEqual(levels_by_iso[d2], 2)
        self.assertEqual(levels_by_iso[d3], 1)

        # 2. Target Date Planner
        today = date(2026, 12, 19)
        target = today + timedelta(days=10)
        cards = [{"id": f"c{i}"} for i in range(25)]
        pmap = {"c0": compute_sm2(None, "good", now)}
        plan = compute_target_date_plan(target, cards, pmap, today=today)
        self.assertEqual(plan["days_left"], 10)
        self.assertEqual(plan["unlearned_new"], 24)
        self.assertEqual(plan["recommended_daily_new"], 3)
        self.assertFalse(plan["is_past"])

        past_plan = compute_target_date_plan(today - timedelta(days=2), cards, pmap, today=today)
        self.assertTrue(past_plan["is_past"])
        self.assertEqual(past_plan["recommended_daily_new"], 24)

        # 3. Anti-memorization multi-example rotation & inline Cloze before/after split
        multi_card = {
            "id": "en:run:verb",
            "term": "run",
            "example": "She runs every morning. | They ran a huge campaign. | He will run the team.",
        }
        seen_first = {extract_card_details(multi_card, seed=s)["examples"][0] for s in range(1, 25)}
        self.assertGreaterEqual(len(seen_first), 2)

        # Slash phrase must stay intact (not split into 3 broken examples)
        a_card = {"id": "en:a:art", "term": "a", "example": "a man/horse/unit"}
        clz_a = build_cloze_prompt(a_card)
        self.assertEqual(clz_a["before_blank"], "")
        self.assertEqual(clz_a["after_blank"], "man/horse/unit")

        mid_card = {"id": "en:about:adv", "term": "about", "example": "It costs about $10."}
        clz_mid = build_cloze_prompt(mid_card)
        self.assertEqual(clz_mid["before_blank"], "It costs")
        self.assertEqual(clz_mid["after_blank"], "$10.")

        # 4. Supabase `set_session` (valid token, expired -> refresh rotation, fully invalid)
        client = SupabaseSyncClient(SupabaseConfig(url="https://example.supabase.co", anon_key="anon"))
        ok_user = MagicMock(ok=True, status_code=200, content=b'{"id":"u1"}')
        ok_user.json.return_value = {"id": "u1", "email": "u1@example.com"}
        with patch("src.supabase_sync.requests.get", return_value=ok_user):
            s_ok = client.set_session("valid-at", "rt-1")
            self.assertTrue(s_ok.ok)
            assert s_ok.session is not None
            self.assertEqual(s_ok.session.user_id, "u1")
            self.assertFalse((s_ok.data or {}).get("refreshed"))

        expired_user = MagicMock(ok=False, status_code=401, content=b"")
        ok_refresh = MagicMock(ok=True, status_code=200, content=b'{"access_token":"new-at"}')
        ok_refresh.json.return_value = {
            "access_token": "new-at",
            "refresh_token": "new-rt",
            "user": {"id": "u1", "email": "u1@example.com"},
        }
        with patch("src.supabase_sync.requests.get", return_value=expired_user), patch(
            "src.supabase_sync.requests.post", return_value=ok_refresh
        ):
            s_ref = client.set_session("expired-at", "rt-1")
            self.assertTrue(s_ref.ok)
            assert s_ref.session is not None
            self.assertEqual(s_ref.session.access_token, "new-at")
            self.assertEqual(s_ref.session.refresh_token, "new-rt")
            self.assertTrue((s_ref.data or {}).get("refreshed"))

        bad_refresh = MagicMock(ok=False, status_code=400, content=b"")
        with patch("src.supabase_sync.requests.get", return_value=expired_user), patch(
            "src.supabase_sync.requests.post", return_value=bad_refresh
        ):
            self.assertFalse(client.set_session("bad-at", "bad-rt").ok)


if __name__ == "__main__":
    unittest.main()
