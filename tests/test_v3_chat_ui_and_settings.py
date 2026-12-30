"""Tests unitaires et d'intégration de la Mini-UI Web Kora V3, du Chat et du Data Analyst SQL."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.agent.analyst import (
    SqlSecurityError,
    answer_open_question,
    execute_readonly_query,
    sync_tenant_player_profiles,
    validate_and_scope_readonly_sql,
)
from app.collector.base import BasePlatformScraper, MatchRecord, ScrapeBatch
from app.core.config import Settings
from app.db.database import get_connection, init_database
from app.main import create_app
from app.services.auth_service import seed_default_users
from tests.test_v3_autonomous_agent import _build_synthetic_players_csv


class _StubSportsScraper(BasePlatformScraper):
    def collect_all(self) -> ScrapeBatch:
        return self.collect_live_fast()

    def collect_live_fast(self) -> ScrapeBatch:
        return ScrapeBatch(
            matches=[
                MatchRecord(
                    external_match_id="m_ars_liv",
                    competition="Premier League",
                    home_team="Arsenal",
                    away_team="Liverpool",
                    kickoff_at_utc="2026-12-23T20:00:00Z",
                    match_status="live",
                    odd_1=2.15,
                    odd_x=3.40,
                    odd_2=3.20,
                    pre_match_stats={"sport_key": "soccer_epl", "sport_group": "Football"},
                )
            ]
        )


def _offline_settings(db_url: str) -> Settings:
    return Settings(
        app_env="test",
        database_url=db_url,
        secret_key="test-secret-key-at-least-32-characters-long",
        gemini_api_key="",
        odds_api_key="",
        enable_scheduler=False,
        enable_autonomous_agent=False,
    )


class TestV3ChatUiAndSettings(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "kora_v3_test.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.csv_path = self.root / "players.csv"
        self.exports_dir = self.root / "exports"
        self.models_dir = self.root / "models"
        self.uploads_dir = self.root / "uploads"
        import app.services.churn_service as _churn_mod

        prev_uploads_dir = _churn_mod.UPLOADS_DIR
        _churn_mod.UPLOADS_DIR = self.uploads_dir
        self.addCleanup(setattr, _churn_mod, "UPLOADS_DIR", prev_uploads_dir)
        _build_synthetic_players_csv(self.csv_path, n_unique=120)

        init_database(self.db_url)
        seed_default_users(self.db_url)

        self.settings = _offline_settings(self.db_url)
        self.app = create_app(
            database_url=self.db_url,
            scraper_override=_StubSportsScraper(tenant_slug="plateforme-bet-1"),
            dataset_path_override=self.csv_path,
            models_dir_override=self.models_dir,
            exports_dir_override=self.exports_dir,
            enable_scheduler=False,
            settings_override=self.settings,
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _login(self, email: str, password: str, tenant_slug: str | None = None, remember_me: bool = False) -> dict:
        payload = {"email": email, "password": password, "remember_me": remember_me}
        if tenant_slug is not None:
            payload["tenant_slug"] = tenant_slug
        resp = self.client.post("/api/v1/auth/login", json=payload)
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_ui_root_served(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Kora V3", resp.text)
        self.assertIn("/ui/styles.css", resp.text)
        self.assertIn("/ui/app.js", resp.text)
        self.assertIn('<textarea id="chat-input"', resp.text)
        for btn_id in ("collapse-left-btn", "expand-left-btn", "toggle-right-btn", "close-right-btn"):
            self.assertIn(f'id="{btn_id}"', resp.text)
        for asset in ("/ui/kora_logo_light_bg.png", "/ui/kora_logo_dark_bg.png", "/ui/kora_favicon.png"):
            ar = self.client.get(asset)
            self.assertEqual(ar.status_code, 200, asset)

    def test_format_rows_human_readable_never_hides_values(self) -> None:
        from app.agent.analyst import _format_rows_human_readable

        txt, cards = _format_rows_human_readable(
            [{"player_ref": "SUB-04821", "total_stake_usd": 4850.5}],
            "Plateforme Bet 1",
            "fr",
        )
        self.assertIn("SUB-04821", txt)
        self.assertNotIn("1 résultat(s)", txt)
        self.assertEqual(cards[0]["value"], "SUB-04821")

    def test_api_football_adapter_parsing_and_lineups(self) -> None:
        from datetime import datetime, timezone
        from app.collector.adapters.api_football_adapter import (
            clear_api_football_cache,
            get_live_football_context,
        )

        clear_api_football_cache()
        calls = []

        def _fake_fetch(url: str, params: dict, headers: dict) -> dict:
            calls.append((url, params, headers))
            if params.get("live") == "all":
                return {
                    "errors": [],
                    "response": [
                        {
                            "fixture": {
                                "id": 9991,
                                "date": "2026-12-24T13:30:00+00:00",
                                "status": {"short": "2H", "elapsed": 67, "long": "Second Half"},
                                "venue": {"name": "Emirates Stadium", "city": "London"},
                            },
                            "league": {"name": "Premier League", "country": "England"},
                            "teams": {"home": {"name": "Arsenal"}, "away": {"name": "Liverpool"}},
                            "goals": {"home": 2, "away": 1},
                        }
                    ],
                }
            if "lineups" in url:
                return {
                    "errors": [],
                    "response": [
                        {
                            "team": {"name": "Arsenal"},
                            "coach": {"name": "Mikel Arteta"},
                            "formation": "4-3-3",
                            "startXI": [{"player": {"name": "Bukayo Saka"}}],
                        }
                    ],
                }
            return {"errors": [], "response": []}

        ctx = get_live_football_context(
            api_key="fake-key",
            question="match de foot en direct et joueurs sur le terrain ?",
            now_utc=datetime(2026, 12, 24, 14, 30, tzinfo=timezone.utc),
            fetcher=_fake_fetch,
        )
        self.assertIsNotNone(ctx)
        self.assertEqual(len(ctx["live_matches"]), 1)
        self.assertEqual(ctx["live_matches"][0]["elapsed_min"], 67)
        self.assertIn("23 min", ctx["live_matches"][0]["remaining_estimate"])
        self.assertEqual(ctx["lineups"][0]["starters"][0], "Bukayo Saka")
        self.assertTrue(all(h.get("x-apisports-key") == "fake-key" for _, _, h in calls))
        clear_api_football_cache()

    def test_chat_general_natural_bilingual_and_not_repetitive(self) -> None:
        login = self._login("manager@bet-platform-1.local", "BetPlat1#2026")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        r_en = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "How are you doing ?", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_en.status_code, 200, r_en.text)
        d_en = r_en.json()
        self.assertEqual(d_en["intent"], "general")
        self.assertEqual(d_en["language"], "en")
        self.assertNotIn("Bonjour !", d_en["message"]["content"])

        # Questions courtes d'identité et d'usage -> réponse précise (jamais de salutation générique)
        r_id = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "Qui es tu ?", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_id.status_code, 200, r_id.text)
        self.assertEqual(r_id.json()["intent"], "general")
        id_text = r_id.json()["message"]["content"]
        self.assertIn("Kora", id_text)
        self.assertNotIn("Salut !", id_text)
        self.assertIn("\n- **", id_text)

        r_role = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "À quoi sert cette plateforme ?", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_role.status_code, 200, r_role.text)
        self.assertEqual(r_role.json()["intent"], "general")
        self.assertIn("affiche", r_role.json()["message"]["content"].lower())

        from app.agent.chat_orchestrator import _format_campaign_reply, _normalize_markdown_reply

        normalized = _normalize_markdown_reply("Intro. - **Rôle** : A. - **Action** : B.")
        self.assertIn("\n- **Rôle**", normalized)
        self.assertIn("\n- **Action**", normalized)

        camp_reply = _format_campaign_reply(
            {
                "title": "Arsenal vs Liverpool",
                "target_segment": "Tous les profils",
                "exported_targets_count": 744,
                "sms_text": "Arsenal vs Liverpool ce soir sur Plateforme Bet 1 ! 18+",
            },
            tenant_name="Plateforme Bet 1",
            is_en=False,
            from_cache=True,
        )
        self.assertIn("Arsenal vs Liverpool", camp_reply)
        self.assertIn("744", camp_reply)
        self.assertIn("Plateforme Bet 1 ! 18+", camp_reply)

        r_auto = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "comment faire pour lancer une campagne automatique sur kora ?", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_auto.status_code, 200, r_auto.text)
        d_auto = r_auto.json()
        self.assertEqual(d_auto["intent"], "general")
        self.assertIn("Réglages", d_auto["message"]["content"])

        r_clear = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "clear", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_clear.status_code, 200, r_clear.text)
        self.assertIn("Nouvelle discussion", r_clear.json()["message"]["content"])

        r_vars = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "il ya combien de variables dans le dataset ? liste les entierement", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_vars.status_code, 200, r_vars.text)
        d_vars = r_vars.json()
        self.assertEqual(d_vars["intent"], "general")
        self.assertIsNone(d_vars["message"]["sql_executed"])
        self.assertIn("38 variables", d_vars["message"]["content"])
        self.assertIn("26", d_vars["message"]["content"])

        r_sum = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "fais moi le resume de cette conversation stp", "thread_id": d_vars["thread_id"], "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r_sum.status_code, 200, r_sum.text)
        self.assertEqual(r_sum.json()["intent"], "general")
        self.assertIsNone(r_sum.json()["message"]["sql_executed"])

    def test_gemini_model_cooldown_orders_healthy_first(self) -> None:
        from app.ai.client import (
            _mark_model_cooldown,
            _order_candidates_by_health,
            reset_model_cooldowns,
        )

        reset_model_cooldowns()
        _mark_model_cooldown("gemini-4-hydrogen", seconds=60.0)
        ordered = _order_candidates_by_health(
            ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
        )
        self.assertEqual(ordered[0], "gemini-3.8-flash")
        self.assertEqual(ordered[-1], "gemini-4-hydrogen")
        reset_model_cooldowns()

    def test_login_without_tenant_slug_auto_resolves(self) -> None:
        mgr_res = self._login("manager@bet-platform-1.local", "BetPlat1#2026", remember_me=True)
        self.assertEqual(mgr_res["user"]["tenant_slug"], "plateforme-bet-1")
        self.assertTrue(mgr_res["remember_me"])

        admin_res = self._login("admin@kora.com", "admin123456789")
        self.assertIn(admin_res["user"]["tenant_slug"], {"plateforme-bet-1", "plateforme-bet-2"})

    def test_sql_guardrails_block_unsafe_queries(self) -> None:
        unsafe_queries = [
            "DROP TABLE players",
            "DELETE FROM players WHERE 1=1",
            "UPDATE players SET total_stake_usd = 0",
            "INSERT INTO players (player_ref) VALUES ('X')",
            "SELECT * FROM users",
            "SELECT * FROM revoked_tokens",
            "SELECT * FROM player_profiles",
            "SELECT COUNT(*) FROM players; DROP TABLE tenants",
            "SELECT COUNT(*) FROM players -- comment",
            "SELECT * FROM sqlite_master",
        ]
        for bad_sql in unsafe_queries:
            with self.assertRaises(SqlSecurityError, msg=f"Devait bloquer : {bad_sql}"):
                validate_and_scope_readonly_sql(bad_sql)

        scoped = validate_and_scope_readonly_sql("SELECT COUNT(*) AS cnt FROM players")
        self.assertIn("LIMIT 50", scoped)

    def test_sql_isolation_between_tenants_and_real_answers(self) -> None:
        loaded_1 = sync_tenant_player_profiles(self.db_url, "plateforme-bet-1", dataset_path=self.csv_path)
        self.assertEqual(loaded_1, 120)

        with get_connection(self.db_url) as conn:
            t1 = conn.execute("SELECT id FROM tenants WHERE slug='plateforme-bet-1'").fetchone()["id"]
            t2 = conn.execute("SELECT id FROM tenants WHERE slug='plateforme-bet-2'").fetchone()["id"]

        _, rows_t1 = execute_readonly_query(self.db_url, t1, "SELECT COUNT(*) AS cnt FROM players")
        _, rows_t2 = execute_readonly_query(self.db_url, t2, "SELECT COUNT(*) AS cnt FROM players")
        self.assertEqual(rows_t1[0]["cnt"], 120)
        self.assertEqual(rows_t2[0]["cnt"], 0)

        ans_active = answer_open_question(
            self.db_url,
            "plateforme-bet-1",
            "Combien de joueurs sont actifs et protégés RG ?",
            language="fr",
            settings=self.settings,
            dataset_path_override=self.csv_path,
        )
        self.assertIn("120", ans_active["answer_text"])
        self.assertEqual(len(ans_active["kpi_cards"]), 3)

        ans_sports = answer_open_question(
            self.db_url,
            "plateforme-bet-1",
            "Which sports did our players bet on the most?",
            language="en",
            settings=self.settings,
            dataset_path_override=self.csv_path,
        )
        self.assertIn("Football", ans_sports["answer_text"])

    def test_chat_analytics_campaign_dry_run_and_pack_zip(self) -> None:
        login = self._login("manager@bet-platform-1.local", "BetPlat1#2026")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # 1. Question analytique libre
        r1 = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "Sur quels sports nos joueurs ont le plus misé ?", "language": "fr"},
            headers=headers,
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        data1 = r1.json()
        thread_id = data1["thread_id"]
        self.assertEqual(data1["intent"], "analytics")
        self.assertIsNone(data1["deliverables"])
        self.assertTrue(data1["message"]["metrics"])

        # 2. Demande de campagne dans le même thread (dry_run=True garanti)
        r2 = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={
                "message": "Prépare une campagne sur un match live",
                "thread_id": thread_id,
                "language": "fr",
            },
            headers=headers,
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        data2 = r2.json()
        self.assertEqual(data2["thread_id"], thread_id)
        deliv = data2["deliverables"]
        self.assertIsNotNone(deliv)
        self.assertIn("pack.zip", deliv["pack_zip_url"])

        # 3. Vérifier le ZIP téléchargeable (3 pièces propres sans PDF)
        zip_resp = self.client.get(deliv["pack_zip_url"], headers=headers)
        self.assertEqual(zip_resp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 3, f"Fichiers ZIP inattendus : {names}")
            self.assertIn("Affiche_Campagne.png", names)
            self.assertIn("Liste_Joueurs_A_Contacter.xlsx", names)
            self.assertIn("SMS_Campagne.txt", names)
            self.assertNotIn(".pdf", " ".join(names).lower())

        # 4. Persistance du thread + isolation croisée vers Bet 2
        detail = self.client.get(
            f"/api/v1/workspace/plateforme-bet-1/chat/threads/{thread_id}",
            headers=headers,
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["messages"]), 4)

        forbidden = self.client.get(
            "/api/v1/workspace/plateforme-bet-2/chat/threads",
            headers=headers,
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_settings_update_logo_and_test_connection(self) -> None:
        login = self._login("admin@kora.com", "admin123456789")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        g1 = self.client.get("/api/v1/workspace/plateforme-bet-1/settings", headers=headers)
        self.assertEqual(g1.status_code, 200)
        self.assertGreaterEqual(len(g1.json()["allowed_tenants"]), 2)

        upd = self.client.put(
            "/api/v1/workspace/plateforme-bet-1/settings",
            json={
                "data_source_type": "csv",
                "data_source_config": {"api_url": "https://api.example.com/players"},
                "autonomous_enabled": True,
                "schedule_frequency": "weekly",
                "schedule_day": "Vendredi",
                "schedule_time": "15:30",
                "default_language": "fr",
                "primary_color": "#1E3A8A",
                "secondary_color": "#10B981",
                "accent_color": "#DC2626",
                "domain": "play.plateforme-c.com",
                "payment_methods": ["EcoCash", "OneMoney"],
                "odds_mode": "eco",
            },
            headers=headers,
        )
        self.assertEqual(upd.status_code, 200, upd.text)
        body = upd.json()
        self.assertEqual(body["brand_kit"]["domain"], "play.plateforme-c.com")
        self.assertEqual(body["schedule"]["time"], "15:30")

        tc = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/test-connection",
            headers=headers,
        )
        self.assertEqual(tc.status_code, 200)
        self.assertTrue(tc.json()["connected"])

        # Upload d'un mini PNG valide (1x1 transparent)
        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
            b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        up_logo = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/logo",
            files={"file": ("logo.png", tiny_png, "image/png")},
            headers=headers,
        )
        self.assertEqual(up_logo.status_code, 200, up_logo.text)

        get_logo = self.client.get("/api/v1/workspace/plateforme-bet-1/settings/logo", headers=headers)
        self.assertEqual(get_logo.status_code, 200)
        self.assertEqual(get_logo.headers["content-type"], "image/png")

        # Nettoyage du logo de test pour ne pas polluer le dépôt
        uploaded_file = Path(__file__).resolve().parents[1] / "assets" / "brands" / "uploads" / "plateforme-bet-1_logo.png"
        if uploaded_file.exists():
            uploaded_file.unlink()

    def test_admin_user_management_crud_and_rbac(self) -> None:
        # 1. Un brand_manager ne peut pas accéder à la gestion des utilisateurs (403)
        mgr_login = self._login("manager@bet-platform-1.local", "BetPlat1#2026")
        mgr_headers = {"Authorization": f"Bearer {mgr_login['access_token']}"}
        self.assertEqual(self.client.get("/api/v1/admin/users", headers=mgr_headers).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/users",
                json={
                    "email": "unauthorized@test.local",
                    "full_name": "Unauthorized User",
                    "password": "Password123!",
                    "role": "brand_manager",
                    "tenant_slug": "plateforme-bet-1",
                },
                headers=mgr_headers,
            ).status_code,
            403,
        )

        # 2. Connexion admin avec les nouveaux identifiants officiels
        admin_login = self._login("admin@kora.com", "admin123456789")
        admin_id = admin_login["user"]["id"]
        admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}

        listed = self.client.get("/api/v1/admin/users", headers=admin_headers)
        self.assertEqual(listed.status_code, 200, listed.text)
        body = listed.json()
        self.assertGreaterEqual(len(body["users"]), 3)
        self.assertGreaterEqual(len(body["tenants"]), 2)
        for usr in body["users"]:
            self.assertNotIn("password_hash", usr)

        # 3. Création d'un nouveau compte brand_manager (201) + refus doublon (409)
        create_payload = {
            "email": "nouveau.marketer@plateforme1.com",
            "full_name": "Marie Nguemo",
            "password": "StrongPassword#2026",
            "role": "brand_manager",
            "tenant_slug": "plateforme-bet-1",
        }
        created_resp = self.client.post("/api/v1/admin/users", json=create_payload, headers=admin_headers)
        self.assertEqual(created_resp.status_code, 201, created_resp.text)
        created_user = created_resp.json()
        new_user_id = created_user["id"]
        self.assertEqual(created_user["tenant_slug"], "plateforme-bet-1")
        self.assertTrue(created_user["is_active"])
        self.assertNotIn("password_hash", created_user)

        dup_resp = self.client.post("/api/v1/admin/users", json=create_payload, headers=admin_headers)
        self.assertEqual(dup_resp.status_code, 409)

        # 4. Le nouveau compte peut se connecter immédiatement sans tenant_slug
        new_login = self._login("nouveau.marketer@plateforme1.com", "StrongPassword#2026")
        self.assertEqual(new_login["user"]["tenant_slug"], "plateforme-bet-1")

        # 5. Désactivation -> login refusé (401) -> réactivation (200)
        off_resp = self.client.patch(
            f"/api/v1/admin/users/{new_user_id}/status",
            json={"is_active": False},
            headers=admin_headers,
        )
        self.assertEqual(off_resp.status_code, 200)
        blocked_login = self.client.post(
            "/api/v1/auth/login",
            json={"email": "nouveau.marketer@plateforme1.com", "password": "StrongPassword#2026"},
        )
        self.assertEqual(blocked_login.status_code, 401)

        on_resp = self.client.patch(
            f"/api/v1/admin/users/{new_user_id}/status",
            json={"is_active": True},
            headers=admin_headers,
        )
        self.assertEqual(on_resp.status_code, 200)

        # 6. Auto-désactivation et auto-suppression interdites (400)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/users/{admin_id}/status",
                json={"is_active": False},
                headers=admin_headers,
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/users/{admin_id}", headers=admin_headers).status_code,
            400,
        )

        # 7. Réinitialisation de mot de passe par l'admin puis connexion avec le nouveau mot de passe
        reset_resp = self.client.patch(
            f"/api/v1/admin/users/{new_user_id}/password",
            json={"new_password": "NewResetPassword#2026"},
            headers=admin_headers,
        )
        self.assertEqual(reset_resp.status_code, 200, reset_resp.text)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                json={"email": "nouveau.marketer@plateforme1.com", "password": "StrongPassword#2026"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self._login("nouveau.marketer@plateforme1.com", "NewResetPassword#2026")["user"]["tenant_slug"],
            "plateforme-bet-1",
        )

        # 8. Suppression du compte de test (200)
        del_resp = self.client.delete(f"/api/v1/admin/users/{new_user_id}", headers=admin_headers)
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(del_resp.json()["status"], "deleted")

    def test_security_ssrf_sql_masking_and_csv_limit(self) -> None:
        login = self._login("admin@kora.com", "admin123456789")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # 1. sql_url doit être masqué dans GET et préservé si vide dans PUT
        upd_sql = self.client.put(
            "/api/v1/workspace/plateforme-bet-1/settings",
            json={
                "data_source_type": "api_rest",
                "data_source_config": {
                    "api_url": "http://127.0.0.1:8000/internal",
                    "api_token": "wh_secret_tok_123",
                    "sql_url": "postgresql://ro:supersecret@db.example.com:5432/kora",
                },
            },
            headers=headers,
        )
        self.assertEqual(upd_sql.status_code, 200, upd_sql.text)
        cfg_out = upd_sql.json()["data_source"]["config"]
        self.assertEqual(cfg_out["sql_url"], "")
        self.assertTrue(cfg_out["has_sql_url"])
        self.assertEqual(cfg_out["api_token"], "")
        self.assertTrue(cfg_out["has_api_token"])

        # Re-PUT avec sql_url vide -> secret conservé
        upd_keep = self.client.put(
            "/api/v1/workspace/plateforme-bet-1/settings",
            json={
                "data_source_type": "api_rest",
                "data_source_config": {"api_url": "http://169.254.169.254/latest/meta-data/", "sql_url": ""},
            },
            headers=headers,
        )
        self.assertEqual(upd_keep.status_code, 200)
        self.assertTrue(upd_keep.json()["data_source"]["config"]["has_sql_url"])

        # 2. Protection SSRF bloque 169.254.169.254 et 127.0.0.1
        tc_meta = self.client.post("/api/v1/workspace/plateforme-bet-1/settings/test-connection", headers=headers)
        self.assertEqual(tc_meta.status_code, 200)
        self.assertFalse(tc_meta.json()["connected"])
        self.assertIn("SSRF", tc_meta.json()["message"])

        self.client.put(
            "/api/v1/workspace/plateforme-bet-1/settings",
            json={"data_source_type": "api_rest", "data_source_config": {"api_url": "http://localhost:8000"}},
            headers=headers,
        )
        tc_local = self.client.post("/api/v1/workspace/plateforme-bet-1/settings/test-connection", headers=headers)
        self.assertFalse(tc_local.json()["connected"])

        # 3. Upload CSV rejette extension invalide (400) et taille excessive (413)
        bad_ext = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/upload-csv",
            files={"file": ("evil.txt", b"a,b\n1,2\n", "text/plain")},
            headers=headers,
        )
        self.assertEqual(bad_ext.status_code, 400)

        oversized = b"col1,col2\n" + (b"1,2\n" * 2_800_000)
        too_big = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/upload-csv",
            files={"file": ("huge.csv", oversized, "text/csv")},
            headers=headers,
        )
        self.assertEqual(too_big.status_code, 413)

    def test_webhook_ingestion_and_sweep_respects_settings(self) -> None:
        from datetime import datetime, timezone
        from app.agent.supervisor import run_autonomous_sweep

        login = self._login("admin@kora.com", "admin123456789")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # Configurer un token webhook dédié sur plateforme-bet-1
        self.client.put(
            "/api/v1/workspace/plateforme-bet-1/settings",
            json={
                "data_source_type": "webhook",
                "data_source_config": {"api_token": "secret-hook-99"},
                "autonomous_enabled": False,
                "schedule_frequency": "weekly",
                "schedule_day": "Vendredi",
                "schedule_time": "14:00",
            },
            headers=headers,
        )

        # Sans cookie ni token valide -> 401
        self.client.cookies.clear()
        self.assertEqual(
            self.client.post(
                "/api/v1/workspace/plateforme-bet-1/events/webhook",
                json={"player_ref": "WH-001", "event_type": "bet_placed", "amount_usd": 25.0},
            ).status_code,
            401,
        )
        # Mauvais X-Webhook-Token -> 401
        self.assertEqual(
            self.client.post(
                "/api/v1/workspace/plateforme-bet-1/events/webhook",
                json={"player_ref": "WH-001", "event_type": "bet_placed", "amount_usd": 25.0},
                headers={"X-Webhook-Token": "wrong-token"},
            ).status_code,
            401,
        )

        # Avec X-Webhook-Token -> 200 et upsert immédiat dans player_events & player_profiles
        wh_resp = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/events/webhook",
            json={
                "events": [
                    {
                        "player_ref": "WH-001",
                        "event_type": "bet_placed",
                        "amount_usd": 45.5,
                        "favourite_sport": "Football",
                        "payment_method": "EcoCash",
                    }
                ]
            },
            headers={"X-Webhook-Token": "secret-hook-99"},
        )
        self.assertEqual(wh_resp.status_code, 200, wh_resp.text)
        self.assertEqual(wh_resp.json()["ingested_events"], 1)

        with get_connection(self.db_url) as conn:
            evt_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM player_events WHERE player_ref='WH-001'").fetchone()["cnt"]
            prf = conn.execute("SELECT total_stake_usd, favourite_sport FROM player_profiles WHERE player_ref='WH-001'").fetchone()
        self.assertEqual(evt_cnt, 1)
        self.assertAlmostEqual(float(prf["total_stake_usd"]), 45.5)
        self.assertEqual(prf["favourite_sport"], "Football")

        # run_autonomous_sweep respecte autonomous_enabled=False -> skipped_paused
        # et le créneau horaire (lundi 10h) -> skipped_not_due pour plateforme-bet-2
        monday_utc = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
        sweep_res = run_autonomous_sweep(self.db_url, self.settings, dry_run=True, now_utc=monday_utc)
        status_by_slug = {item["tenant_slug"]: item["status"] for item in sweep_res}
        self.assertEqual(status_by_slug["plateforme-bet-1"], "skipped_paused")
        self.assertEqual(status_by_slug["plateforme-bet-2"], "skipped_not_due")

    def test_brevo_http_email_delivery(self) -> None:
        import requests as _requests
        from unittest.mock import MagicMock, patch
        from app.services.email_service import _send_via_brevo_api

        brevo_cfg = self.settings.model_copy(
            update={
                "brevo_api_key": "xkeysib-test-123",
                "brevo_sender_email": "noreply@kora.example",
                "brevo_sender_name": "KORA",
            }
        )
        fake_resp = MagicMock()
        fake_resp.status_code = 201
        fake_resp.text = '{"messageId":"msg_1"}'

        with patch("app.services.email_service.time.sleep"), patch(
            "app.services.email_service.requests.post",
            side_effect=[_requests.ConnectionError("transient dns"), fake_resp],
        ) as mock_post:
            _send_via_brevo_api(
                subject="Pack test",
                body_text="Bonjour",
                recipient_email="marketer@example.com",
                attachments=[("Liste_Joueurs_A_Contacter.xlsx", b"PK\x03\x04")],
                cfg=brevo_cfg,
            )
            self.assertEqual(mock_post.call_count, 2)
            sent_json = mock_post.call_args.kwargs["json"]
            self.assertEqual(sent_json["to"][0]["email"], "marketer@example.com")
            self.assertEqual(sent_json["attachment"][0]["name"], "Liste_Joueurs_A_Contacter.xlsx")

    def test_chat_campaign_normalizes_hallucinated_persona(self) -> None:
        from app.agent.chat_orchestrator import ChatTurnPlan, handle_chat_message

        login = self._login("manager@bet-platform-1.local", "BetPlat1#2026")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # Simule Gemini renvoyant "Tous les parieurs" (anciennement cause du crash Segment inconnu).
        def fake_hallucinating_llm(**_kwargs):
            return ChatTurnPlan(intent="campaign", target_persona="Tous les parieurs"), "mock"

        res = handle_chat_message(
            db_target=self.db_url,
            tenant_slug="plateforme-bet-1",
            user_id=login["user"]["id"],
            message="Prépare s'il te plaît une belle opération marketing de reprise",
            language="fr",
            settings=self.settings,
            scraper_override=_StubSportsScraper(tenant_slug="plateforme-bet-1"),
            dataset_path_override=self.csv_path,
            models_dir_override=self.models_dir,
            exports_root=self.exports_dir,
            intent_llm_fn=fake_hallucinating_llm,
        )
        deliv = res["deliverables"]
        self.assertIsNotNone(deliv, res)
        self.assertTrue(res["message"]["campaign_id"])
        for key in ("poster_url", "pdf_url", "excel_url", "pack_zip_url"):
            r = self.client.get(deliv[key], headers=headers)
            self.assertEqual(r.status_code, 200, f"Livrable inaccessible: {key} -> {deliv[key]}")

    def test_ensure_initial_admin_bootstraps_fresh_prod_db(self) -> None:
        from app.services.auth_service import ensure_initial_admin

        with get_connection(self.db_url) as conn:
            conn.execute("DELETE FROM users WHERE role = 'group_admin'")
            conn.commit()

        prod_cfg = self.settings.model_copy(
            update={
                "app_env": "production",
                "secret_key": "a" * 40,
                "admin_email": "boss@kora.com",
                "admin_password": "ProdAdminPassword#2026",
            }
        )
        created_first = ensure_initial_admin(self.db_url, prod_cfg)
        created_second = ensure_initial_admin(self.db_url, prod_cfg)
        self.assertTrue(created_first)
        self.assertFalse(created_second)
        res = self._login("boss@kora.com", "ProdAdminPassword#2026")
        self.assertEqual(res["user"]["role"], "group_admin")

    def test_email_pack_omits_pdf_uses_clean_names_and_guards_brevo_smtp_key(self) -> None:
        import json
        from email import message_from_bytes
        from app.services.collector_service import CollectorError
        from app.services.email_service import _deliver_single_recipient, _send_via_brevo_api

        # 1. Garde-fou Brevo : rejette une clé SMTP (xsmtpsib-) avec un message clair
        bad_cfg = self.settings.model_copy(
            update={
                "brevo_api_key": "xsmtpsib-fake-smtp-key-123",
                "brevo_sender_email": "sender@example.com",
            }
        )
        with self.assertRaises(CollectorError) as ctx:
            _send_via_brevo_api("Sujet", "Corps", "to@example.com", [], bad_cfg)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("xkeysib-", ctx.exception.detail)

        # 2. L'e-mail généré omet le PDF, renomme les 2 pièces jointes et nettoie les crochets du SMS
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp_dir = Path(tmp_name)
            fake_pdf = tmp_dir / "old_brief.pdf"
            fake_xlsx = tmp_dir / "20261228T110236Z_tous_les_profils_cibles.xlsx"
            fake_png = tmp_dir / "20261228T110236Z_tous_les_profils_affiche.png"
            fake_pdf.write_bytes(b"%PDF-1.4")
            fake_xlsx.write_bytes(b"PK\x03\x04")
            fake_png.write_bytes(b"\x89PNG\r\n\x1a\n")

            tenant = {"slug": "plateforme-bet-1", "name": "Plateforme Bet 1", "domain": "bet-platform-1.local"}
            cmp_row = {
                "id": "cmp_test",
                "target_segment": "Tous les profils",
                "pdf_path": str(fake_pdf),
                "banner_image_path": str(fake_png),
                "sms_text": "Plateforme Bet 1 : Arsenal vs Chelsea ! [Ajouter promo/offre dispo si nécessaire] sur [LIEN DE VOTRE PLATEFORME]",
                "brief_json": json.dumps(
                    {
                        "excel_path": str(fake_xlsx),
                        "poster_path": str(fake_png),
                        "brief": {
                            "eligible_critical_players": 420,
                            "responsible_gambling_excluded_count": 95,
                            "sms_draft": {"featured_match": "Arsenal vs Chelsea"},
                        },
                        "kpi_meta": {"top_drivers": ["days_since_last_activity", "satisfaction_score"]},
                    }
                ),
            }
            offline_cfg = self.settings.model_copy(
                update={"brevo_api_key": "", "smtp_host": "", "smtp_user": "", "smtp_password": ""}
            )
            res = _deliver_single_recipient(
                tenant=tenant,
                cmp_row=cmp_row,
                recipient_email="marketer@example.com",
                include_pdf=True,
                include_excel=True,
                cfg=offline_cfg,
                exports_root=tmp_dir,
            )
            self.assertEqual(res["attachments"], ["Liste_Joueurs_A_Contacter.xlsx", "Affiche_Campagne.png"])
            parsed = message_from_bytes(Path(res["eml_path"]).read_bytes())
            body = ""
            for part in parsed.walk():
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True).decode("utf-8")
                    break
            self.assertIn("420", body)
            self.assertIn("95", body)
            self.assertIn("Plateforme Bet 1", body)
            self.assertIn("votre-lien-de-pari.com", body)
            self.assertNotIn("bet-platform-1.local", body)
            self.assertNotIn("[Ajouter promo", body)
            self.assertNotIn("[LIEN DE VOTRE PLATEFORME]", body)
            self.assertNotIn(".pdf", " ".join(res["attachments"]).lower())

    def test_production_https_redirect_behind_proxy(self) -> None:
        from app.main import create_app

        prod_cfg = self.settings.model_copy(
            update={
                "app_env": "production",
                "secret_key": "x" * 40,
                "trusted_proxy": True,
                "admin_password": "",
            }
        )
        prod_app = create_app(
            database_url=self.db_url,
            dataset_path_override=self.csv_path,
            enable_scheduler=False,
            settings_override=prod_cfg,
        )
        with TestClient(prod_app) as prod_client:
            # /health reste accessible sans redirection
            health = prod_client.get(
                "/health",
                headers={"X-Forwarded-Proto": "http"},
                follow_redirects=False,
            )
            self.assertEqual(health.status_code, 200)

            # Toute autre route HTTP derrière proxy est redirigée en 301 HTTPS
            redir = prod_client.get(
                "/api/v1/auth/me",
                headers={"X-Forwarded-Proto": "http"},
                follow_redirects=False,
            )
            self.assertEqual(redir.status_code, 301)
            self.assertTrue(redir.headers["location"].startswith("https://"))

    def test_campaign_plan_wizard_feedback_learning_and_due_report(self) -> None:
        import json
        from datetime import datetime, timedelta, timezone
        from app.services.plan_service import get_active_plan_prompt_context

        login = self._login("admin@kora.com", "admin123456789")
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # 1. Créer un plan via le wizard API
        plan_resp = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/plan",
            json={
                "general_objective": "Faire revenir les joueurs inactifs depuis 30 jours",
                "specific_objectives": "Relancer les amateurs de football avant le week-end",
                "goal_target": "150 joueurs revenus ce mois",
                "duration_days": 30,
                "schedule_frequency": "weekly",
                "schedule_day": "Vendredi",
                "schedule_time": "14:00",
                "recipient_emails": ["resp@bet1.example"],
            },
            headers=headers,
        )
        self.assertEqual(plan_resp.status_code, 200, plan_resp.text)
        plan_data = plan_resp.json()
        self.assertEqual(plan_data["status"], "active")

        # 2. Insérer 2 campagnes proposées APRÈS le démarrage du plan
        after_start = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
        with get_connection(self.db_url) as conn:
            t_id = conn.execute("SELECT id FROM tenants WHERE slug='plateforme-bet-1'").fetchone()["id"]
            for cid, title in [("cmp_plan_1", "Campagne Football 1"), ("cmp_plan_2", "Campagne Football 2")]:
                conn.execute(
                    """
                    INSERT INTO campaigns (id, tenant_id, title, target_segment, brief_json, sms_text, model_used, created_at_utc)
                    VALUES (?, ?, ?, 'Tous les profils', ?, 'Plateforme Bet 1 : Pariez sur votre-lien-de-pari.com 18+', 'test-model', ?)
                    """,
                    (cid, t_id, title, json.dumps({"brief": {}, "kpi_meta": {}}), after_start),
                )
            conn.commit()
        c1 = {"campaign_id": "cmp_plan_1"}
        c2 = {"campaign_id": "cmp_plan_2"}

        # 3. Marquer c1 comme non lancée avec motif et c2 comme lancée
        bad_fb = self.client.patch(
            f"/api/v1/workspace/plateforme-bet-1/campaigns/{c1['campaign_id']}/feedback",
            json={"launch_status": "not_launched", "not_launched_reason": "x"},
            headers=headers,
        )
        self.assertEqual(bad_fb.status_code, 422)

        ok_not = self.client.patch(
            f"/api/v1/workspace/plateforme-bet-1/campaigns/{c1['campaign_id']}/feedback",
            json={
                "launch_status": "not_launched",
                "not_launched_reason": "Match choisi trop faible pour notre public local",
            },
            headers=headers,
        )
        self.assertEqual(ok_not.status_code, 200)

        ok_launched = self.client.patch(
            f"/api/v1/workspace/plateforme-bet-1/campaigns/{c2['campaign_id']}/feedback",
            json={"launch_status": "launched"},
            headers=headers,
        )
        self.assertEqual(ok_launched.status_code, 200)

        # Le motif de non-lancement est bien renvoyé dans GET /campaigns et dans le prompt IA
        list_resp = self.client.get("/api/v1/workspace/plateforme-bet-1/campaigns", headers=headers)
        self.assertEqual(list_resp.status_code, 200)
        counts = list_resp.json()["counts"]
        self.assertEqual(counts["launched"], 1)
        self.assertEqual(counts["not_launched"], 1)

        with get_connection(self.db_url) as conn:
            t_id = conn.execute("SELECT id FROM tenants WHERE slug='plateforme-bet-1'").fetchone()["id"]
        ctx_prompt = get_active_plan_prompt_context(self.db_url, t_id)
        self.assertIn("Faire revenir les joueurs inactifs", ctx_prompt)
        self.assertIn("Match choisi trop faible", ctx_prompt)

        # 4. Évaluer à échéance SANS actualisation des données -> data_not_updated + admin notifié + agent reste actif
        eval_1 = self.client.post("/api/v1/workspace/plateforme-bet-1/plan/evaluate", headers=headers)
        self.assertEqual(eval_1.status_code, 200, eval_1.text)
        ev1 = eval_1.json()["evaluated"][0]
        self.assertEqual(ev1["final_report_status"], "data_not_updated")
        self.assertIn("actualisées", ev1["final_report_text"])
        self.assertTrue(ev1["admin_notified"])

        summary_1 = eval_1.json()["summary"]
        kinds = {n["kind"] for n in summary_1["notifications"]}
        self.assertIn("plan_report", kinds)
        self.assertIn("plan_due_admin", kinds)

        with get_connection(self.db_url) as conn:
            auto_on = conn.execute("SELECT autonomous_enabled FROM tenant_settings WHERE tenant_id=?", (t_id,)).fetchone()["autonomous_enabled"]
        self.assertEqual(int(auto_on), 1)

        # 5. Actualiser un événement joueur puis ré-évaluer -> final_report_status == ready
        self.client.post(
            "/api/v1/workspace/plateforme-bet-1/events/webhook",
            json={"player_ref": "WH-PLAN-1", "event_type": "bet_placed", "amount_usd": 50.0},
            headers=headers,
        )
        eval_2 = self.client.post("/api/v1/workspace/plateforme-bet-1/plan/evaluate", headers=headers)
        self.assertEqual(eval_2.status_code, 200)
        ev2 = eval_2.json()["evaluated"][0]
        self.assertEqual(ev2["final_report_status"], "ready")
        self.assertIn("USD", ev2["final_report_text"])

    def test_default_seed_bootstrap_and_dataset_upload_history(self) -> None:
        from app.services.churn_service import (
            BUNDLED_DEFAULT_DATASET_PATH,
            bootstrap_default_dataset_if_empty,
            list_dataset_uploads,
            resolve_tenant_dataset_path,
        )

        # 1. Le dataset compressé embarqué existe bien et sert de repli pour plateforme-bet-1
        self.assertTrue(BUNDLED_DEFAULT_DATASET_PATH.exists())
        self.assertTrue(resolve_tenant_dataset_path("plateforme-bet-1").exists())

        # 2. Bootstrap automatique sur une base fraîche -> crée l'entrée default_seed et entraîne le modèle
        boot1 = bootstrap_default_dataset_if_empty(self.db_url, "plateforme-bet-1", models_dir=self.models_dir)
        self.assertEqual(boot1["status"], "bootstrapped", boot1)
        self.assertTrue(boot1["churn_trained"])

        history_after_boot = list_dataset_uploads(self.db_url, "plateforme-bet-1")
        self.assertEqual(len(history_after_boot), 1)
        self.assertEqual(history_after_boot[0]["source_kind"], "default_seed")
        self.assertEqual(history_after_boot[0]["churn_status"], "ready")

        # 3. Un second appel ne réécrase jamais les données déjà présentes
        boot2 = bootstrap_default_dataset_if_empty(self.db_url, "plateforme-bet-1", models_dir=self.models_dir)
        self.assertEqual(boot2["status"], "already_ready")

        # 4. Un import CSV différent via l'API ajoute une entrée manual_csv visible dans GET /settings
        login = self._login("admin@kora.com", "admin123456789")
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        distinct_lines = self.csv_path.read_text(encoding="utf-8").splitlines()[:-1]
        distinct_csv = ("\n".join(distinct_lines) + "\n").encode("utf-8")
        up_resp = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/upload-csv",
            files={"file": ("nouveau_lot.csv", distinct_csv, "text/csv")},
            headers=headers,
        )
        self.assertEqual(up_resp.status_code, 200, up_resp.text)
        self.assertTrue(up_resp.json()["upload_id"])

        settings_resp = self.client.get("/api/v1/workspace/plateforme-bet-1/settings", headers=headers)
        self.assertEqual(settings_resp.status_code, 200)
        uploads = settings_resp.json()["data_source"]["upload_history"]
        self.assertGreaterEqual(len(uploads), 2)
        self.assertEqual(uploads[0]["filename"], "nouveau_lot.csv")
        self.assertEqual(uploads[0]["source_kind"], "manual_csv")

        # 5. Réimporter exactement le même CSV déduplique automatiquement (pas de doublon créé)
        up_dup = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/settings/upload-csv",
            files={"file": ("nouveau_lot.csv", distinct_csv, "text/csv")},
            headers=headers,
        )
        self.assertEqual(up_dup.status_code, 200, up_dup.text)
        uploads_after_dup = self.client.get("/api/v1/workspace/plateforme-bet-1/settings", headers=headers).json()["data_source"]["upload_history"]
        self.assertEqual(len(uploads_after_dup), len(uploads))

    def test_v2_categories_instant_and_thread_user_isolation(self) -> None:
        from app.services.churn_service import train_tenant_churn

        train_tenant_churn(
            self.db_url,
            "plateforme-bet-1",
            dataset_path=self.csv_path,
            models_dir=self.models_dir,
        )

        admin_login = self._login("admin@kora.com", "admin123456789")
        mgr_login = self._login("manager@bet-platform-1.local", "BetPlat1#2026")
        admin_h = {"Authorization": f"Bearer {admin_login['access_token']}"}
        mgr_h = {"Authorization": f"Bearer {mgr_login['access_token']}"}

        # 1. Question exacte de la capture utilisateur -> répond immédiatement avec les 4 personas V2
        r_cat = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "classe le joueurs en fonction de leurs categories", "language": "fr"},
            headers=admin_h,
        )
        self.assertEqual(r_cat.status_code, 200, r_cat.text)
        body = r_cat.json()
        self.assertEqual(body["intent"], "analytics")
        self.assertIn("VIP", body["message"]["content"])
        self.assertTrue(body["message"]["metrics"])
        self.assertTrue(body["message"]["rows"])
        self.assertTrue(body["thread"]["id"])
        admin_thread_id = body["thread_id"]

        # 2. Isolation stricte par user_id : le manager ne voit/lit/supprime pas le fil de l'admin
        r_list_mgr = self.client.get(
            "/api/v1/workspace/plateforme-bet-1/chat/threads",
            headers=mgr_h,
        )
        self.assertEqual(r_list_mgr.status_code, 200)
        self.assertNotIn(admin_thread_id, [t["id"] for t in r_list_mgr.json()["threads"]])

        r_detail_mgr = self.client.get(
            f"/api/v1/workspace/plateforme-bet-1/chat/threads/{admin_thread_id}",
            headers=mgr_h,
        )
        self.assertEqual(r_detail_mgr.status_code, 404)

        r_del_mgr = self.client.delete(
            f"/api/v1/workspace/plateforme-bet-1/chat/threads/{admin_thread_id}",
            headers=mgr_h,
        )
        self.assertEqual(r_del_mgr.status_code, 404)

        # 3. Bootstrap unique renvoie settings, plan, threads (filtrés user_id) et campaigns
        r_boot = self.client.get(
            "/api/v1/workspace/plateforme-bet-1/bootstrap",
            headers=admin_h,
        )
        self.assertEqual(r_boot.status_code, 200, r_boot.text)
        boot_json = r_boot.json()
        for key in ("settings", "plan", "threads", "campaigns"):
            self.assertIn(key, boot_json)
        self.assertIn(admin_thread_id, [t["id"] for t in boot_json["threads"]])

        # 4. quick-prepare : génère puis sert en cache au 2e appel (use_cached=True)
        r_fresh = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/campaigns/quick-prepare",
            json={"language": "fr", "use_cached": False},
            headers=admin_h,
        )
        self.assertEqual(r_fresh.status_code, 200, r_fresh.text)
        self.assertFalse(r_fresh.json()["cached"])
        fresh_id = r_fresh.json()["campaign_id"]

        r_cached = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/campaigns/quick-prepare",
            json={"language": "fr", "use_cached": True},
            headers=admin_h,
        )
        self.assertEqual(r_cached.status_code, 200, r_cached.text)
        self.assertTrue(r_cached.json()["cached"])
        self.assertEqual(r_cached.json()["campaign_id"], fresh_id)

    def test_postgres_round_rewrite_poster_restore_csv_dedup_and_thread_history(self) -> None:
        from app.agent.analyst import _rewrite_postgres_round
        from app.db.database import get_connection
        from app.services.churn_service import (
            list_dataset_uploads,
            record_dataset_upload,
            train_tenant_churn,
        )
        from app.services.strategy_service import get_campaign_export_path

        # 1. Réécriture ROUND compatible PostgreSQL (parenthèses imbriquées + littéral entre apostrophes)
        raw = "SELECT ROUND(AVG(COALESCE(churn_risk_pct, 0)), 1) AS r, 'ROUND(x, 2)' AS lit, ROUND(CAST(a AS NUMERIC), 2) AS ok FROM t"
        rewritten = _rewrite_postgres_round(raw)
        self.assertIn("ROUND(CAST(AVG(COALESCE(churn_risk_pct, 0)) AS NUMERIC), 1)", rewritten)
        self.assertIn("'ROUND(x, 2)'", rewritten)
        self.assertIn("ROUND(CAST(a AS NUMERIC), 2)", rewritten)
        self.assertNotIn("CAST(CAST(", rewritten)

        # 2. Restauration poster_b64 + régénération si poster_b64 est NULL (ancienne campagne)
        train_tenant_churn(
            self.db_url,
            "plateforme-bet-1",
            dataset_path=self.csv_path,
            models_dir=self.models_dir,
        )
        admin_login = self._login("admin@kora.com", "admin123456789")
        admin_h = {"Authorization": f"Bearer {admin_login['access_token']}"}
        c1 = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/campaigns/quick-prepare",
            json={"language": "fr", "use_cached": False},
            headers=admin_h,
        )
        self.assertEqual(c1.status_code, 200, c1.text)
        cid = c1.json()["campaign_id"]

        p_path = get_campaign_export_path(self.db_url, "plateforme-bet-1", cid, kind="poster")
        self.assertTrue(p_path.exists())
        original_bytes = p_path.read_bytes()
        p_path.unlink()
        self.assertFalse(p_path.exists())

        restored = get_campaign_export_path(self.db_url, "plateforme-bet-1", cid, kind="poster")
        self.assertTrue(restored.exists())
        self.assertEqual(restored.read_bytes(), original_bytes)

        # Simule une ancienne campagne sans poster_b64 ni fichier sur disque -> régénération propre
        restored.unlink()
        with get_connection(self.db_url) as conn:
            conn.execute("UPDATE campaigns SET poster_b64 = NULL WHERE id = ?", (cid,))
            conn.commit()
        regen = get_campaign_export_path(self.db_url, "plateforme-bet-1", cid, kind="poster")
        self.assertTrue(regen.exists())
        self.assertGreater(regen.stat().st_size, 1000)

        # 3. Déduplication automatique + suppression manuelle dans l'historique CSV
        u1 = record_dataset_upload(
            self.db_url, "plateforme-bet-1",
            filename="same.csv", file_size_bytes=123, rows_imported=100, profiles_synced=100, content_hash="abc123",
        )
        u2 = record_dataset_upload(
            self.db_url, "plateforme-bet-1",
            filename="same.csv", file_size_bytes=123, rows_imported=100, profiles_synced=100, content_hash="abc123",
        )
        hist = list_dataset_uploads(self.db_url, "plateforme-bet-1")
        hist_ids = [h["id"] for h in hist]
        self.assertNotIn(u1, hist_ids)
        self.assertIn(u2, hist_ids)

        del_resp = self.client.delete(
            f"/api/v1/workspace/plateforme-bet-1/settings/dataset-uploads/{u2}",
            headers=admin_h,
        )
        self.assertEqual(del_resp.status_code, 200, del_resp.text)
        self.assertNotIn(u2, [h["id"] for h in list_dataset_uploads(self.db_url, "plateforme-bet-1")])

        # 4. Historique des campagnes générées dans une même discussion (4e onglet)
        m1 = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "Prépare une campagne sur le meilleur match du moment.", "language": "fr"},
            headers=admin_h,
        )
        self.assertEqual(m1.status_code, 200, m1.text)
        tid = m1.json()["thread_id"]
        m2 = self.client.post(
            "/api/v1/workspace/plateforme-bet-1/chat/message",
            json={"message": "Prépare une campagne sur le meilleur match du moment.", "thread_id": tid, "language": "fr"},
            headers=admin_h,
        )
        self.assertEqual(m2.status_code, 200, m2.text)
        detail = self.client.get(
            f"/api/v1/workspace/plateforme-bet-1/chat/threads/{tid}",
            headers=admin_h,
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertGreaterEqual(len(detail.json().get("thread_campaigns") or []), 2)


if __name__ == "__main__":
    unittest.main()
