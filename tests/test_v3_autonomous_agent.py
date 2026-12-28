"""Tests unitaires et d'intégration de l'Agent Autonome Kora V3."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app.agent.contracts import AgentRunRequest, VisionPosterAudit
from app.agent.supervisor import (
    get_agent_run_detail,
    list_agent_runs,
    run_autonomous_agent_cycle,
)
from app.collector.base import BasePlatformScraper, MatchRecord, ScrapeBatch
from app.core.config import Settings
from app.db.database import init_database
from app.main import create_app
from app.services.auth_service import seed_default_users


def _build_synthetic_players_csv(csv_path: Path, n_unique: int = 160) -> None:
    rows = []
    for i in range(n_unique):
        is_churn = 1 if (i % 4 == 0) else 0
        is_rg = "Yes" if (i % 6 == 0) else "No"
        avg_bet = float(25 + (i % 15) * 4)
        bets = int(10 + (i % 20))
        stake = round(avg_bet * bets, 2)
        gain = round(stake * (0.45 if is_churn else 0.92), 2)
        rows.append(
            {
                "user_id": f"P{i+1:04d}",
                "age": 22 + (i % 35),
                "gender": "M" if i % 2 == 0 else "F",
                "region": ["Harare", "Bulawayo", "Mutare"][i % 3],
                "primary_device": ["Mobile", "Desktop"][i % 2],
                "subscription_tenure_months": 1 + (i % 24),
                "favourite_sport": ["Football", "Basketball", "Tennis"][i % 3],
                "preferred_bet_type": ["1X2", "Over/Under"][i % 2],
                "betting_profile": ["Regular", "VIP", "Casual"][i % 3],
                "game_genre_preference": ["Aviator", "Crash", "Roulette"][i % 3],
                "avg_betting_odds": 1.85 + (i % 5) * 0.25,
                "betting_win_rate": 0.25 if is_churn else 0.48,
                "responsible_gambling_flag": is_rg,
                "bets_placed_total": bets,
                "avg_bet_amount_eur": avg_bet,
                "total_stake_eur": stake,
                "total_gain_eur": gain,
                "total_ggr": round(stake - gain, 2),
                "payment_method": ["EcoCash", "OneMoney", "Visa"][i % 3],
                "payment_failures": int(3 if is_churn else (i % 2)),
                "days_since_last_activity": int(28 + (i % 15) if is_churn else (1 + i % 7)),
                "gaming_sessions_per_week": int(1 if is_churn else 5 + (i % 4)),
                "avg_gaming_session_mins": 18 if is_churn else 42,
                "time_on_site_mins": 25 if is_churn else 75,
                "peak_viewing_hour": 20,
                "acquisition_channel": ["Organic", "Referral", "Paid Search"][i % 3],
                "acquisition_campaign_type": "Welcome",
                "ad_spend_eur": 12.0,
                "ctr": 0.05,
                "conversion_rate": 0.12,
                "roas": 2.4,
                "promo_discount_pct": 10.0,
                "promo_discount_applied": "No",
                "loyalty_points": float(100 + i * 15),
                "support_tickets_raised": int(3 if is_churn else 0),
                "satisfaction_score": 2.5 if is_churn else 8.2,
                "churn": is_churn,
                "casino_share_ratio": 0.75 if (i % 5 == 0) else 0.15,
            }
        )
    pd.DataFrame(rows).to_csv(csv_path, index=False)


class _FakeScraper(BasePlatformScraper):
    def collect_all(self) -> ScrapeBatch:
        return ScrapeBatch(
            matches=[
                MatchRecord(
                    external_match_id="v3_m1",
                    competition="Premier League",
                    home_team="Arsenal",
                    away_team="Liverpool",
                    kickoff_at_utc="2026-12-28T18:00:00Z",
                    match_status="live",
                    odd_1=2.10,
                    odd_x=3.35,
                    odd_2=3.20,
                ),
                MatchRecord(
                    external_match_id="v3_m2",
                    competition="Premier League",
                    home_team="Chelsea",
                    away_team="Newcastle",
                    kickoff_at_utc="2026-12-29T19:00:00Z",
                    match_status="upcoming",
                    odd_1=1.95,
                    odd_x=3.40,
                    odd_2=3.60,
                ),
            ]
        )


def _offline_settings() -> Settings:
    return Settings(
        unsplash_access_key="",
        gemini_api_key="",
        thesportsdb_api_key="",
        brevo_api_key="",
        brevo_sender_email="",
        smtp_host="",
        smtp_user="",
        smtp_password="",
        smtp_from="",
        enable_scheduler=False,
        enable_autonomous_agent=False,
    )


class TestV3AutonomousAgent(unittest.TestCase):
    def test_full_pipeline_idempotency_and_step_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_url = f"sqlite:///{(root / 'v3.db').as_posix()}"
            csv_path = root / "players.csv"
            _build_synthetic_players_csv(csv_path)
            init_database(db_url)
            seed_default_users(db_url)

            def _failing_gen(_u, _s, _schema, _p):
                raise RuntimeError("Force deterministic fallback in offline test")

            req = AgentRunRequest(
                trigger_source="cli",
                language="fr",
                recipient_email="marketing@bet1.example",
                idempotency_key="bet1:2026-12-23:daily",
                use_vision_qa=False,
            )
            res = run_autonomous_agent_cycle(
                db_target=db_url,
                tenant_slug="plateforme-bet-1",
                req=req,
                settings=_offline_settings(),
                scraper_override=_FakeScraper("plateforme-bet-1"),
                dataset_path_override=csv_path,
                models_dir_override=root / "models",
                strategy_generator_override=_failing_gen,
                exports_root=root / "exports",
            )
            self.assertEqual(res.status, "completed")
            self.assertIsNotNone(res.qa_verdict)
            self.assertTrue(res.qa_verdict.passed)
            self.assertEqual(res.attempt_count, 1)
            self.assertTrue(Path(res.deliverables["pdf_path"]).exists())
            self.assertTrue(Path(res.deliverables["excel_path"]).exists())
            self.assertTrue(Path(res.deliverables["poster_path"]).exists())
            self.assertEqual(res.email_result["sent_count"], 1)

            detail = get_agent_run_detail(db_url, "plateforme-bet-1", res.run_id)
            step_names = [s["agent_name"] for s in detail["steps"]]
            for expected in ("data_churn_agent", "sports_scout_agent", "creative_pack_agent", "critic_qa_agent", "delivery_agent"):
                self.assertIn(expected, step_names)

            # 2e appel avec la même clé : bloqué par Idempotency Lock (zéro doublon).
            dup = run_autonomous_agent_cycle(
                db_target=db_url,
                tenant_slug="plateforme-bet-1",
                req=req,
                settings=_offline_settings(),
                scraper_override=_FakeScraper("plateforme-bet-1"),
                dataset_path_override=csv_path,
                models_dir_override=root / "models",
                strategy_generator_override=_failing_gen,
                exports_root=root / "exports",
            )
            self.assertEqual(dup.status, "skipped_duplicate")
            self.assertEqual(dup.run_id, res.run_id)

    def test_critic_qa_retry_loop_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_url = f"sqlite:///{(root / 'retry.db').as_posix()}"
            csv_path = root / "players.csv"
            _build_synthetic_players_csv(csv_path)
            init_database(db_url)
            seed_default_users(db_url)

            def _failing_gen(_u, _s, _schema, _p):
                raise RuntimeError("Fallback")

            calls = {"n": 0}

            def _vision_flaky(_img, _u, _s, _schema):
                calls["n"] += 1
                if calls["n"] == 1:
                    return (
                        VisionPosterAudit(
                            readable=False,
                            has_overlap_or_clipping=True,
                            matches_sport_theme=True,
                            has_marketing_cta=True,
                            score=45,
                            issues=["Contraste faible sur le sous-titre"],
                            fix_hint="Basculer en layout éditorial clair",
                        ),
                        "mock-vision",
                    )
                return (
                    VisionPosterAudit(
                        readable=True,
                        has_overlap_or_clipping=False,
                        matches_sport_theme=True,
                        has_marketing_cta=True,
                        score=94,
                        issues=[],
                        fix_hint="",
                    ),
                    "mock-vision",
                )

            res = run_autonomous_agent_cycle(
                db_target=db_url,
                tenant_slug="plateforme-bet-1",
                req=AgentRunRequest(
                    trigger_source="manual",
                    dry_run=True,
                    idempotency_key="bet1:retry-test",
                    max_qa_retries=2,
                    use_vision_qa=True,
                ),
                settings=_offline_settings(),
                scraper_override=_FakeScraper("plateforme-bet-1"),
                dataset_path_override=csv_path,
                models_dir_override=root / "models",
                strategy_generator_override=_failing_gen,
                vision_audit_fn=_vision_flaky,
                exports_root=root / "exports",
            )
            self.assertEqual(res.status, "dry_run_completed")
            self.assertEqual(res.attempt_count, 2)
            self.assertEqual(calls["n"], 2)
            self.assertTrue(res.qa_verdict.vision_used)
            self.assertEqual(res.qa_verdict.score, 94)

    def test_checkpoint_resume_skips_regeneration_after_email_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_url = f"sqlite:///{(root / 'ckpt.db').as_posix()}"
            csv_path = root / "players.csv"
            _build_synthetic_players_csv(csv_path)
            init_database(db_url)
            seed_default_users(db_url)

            def _failing_gen(_u, _s, _schema, _p):
                raise RuntimeError("Fallback")

            req = AgentRunRequest(
                trigger_source="scheduler",
                recipient_email="ops@bet1.example",
                idempotency_key="bet1:ckpt-resume",
                use_vision_qa=False,
            )

            with patch("app.agent.workers.send_tenant_campaign_email", side_effect=RuntimeError("SMTP down")):
                first = run_autonomous_agent_cycle(
                    db_target=db_url,
                    tenant_slug="plateforme-bet-1",
                    req=req,
                    settings=_offline_settings(),
                    scraper_override=_FakeScraper("plateforme-bet-1"),
                    dataset_path_override=csv_path,
                    models_dir_override=root / "models",
                    strategy_generator_override=_failing_gen,
                    exports_root=root / "exports",
                )
            self.assertEqual(first.status, "failed")
            self.assertIsNotNone(first.campaign_id)

            # 2e exécution : doit reprendre directement à la livraison sans rappeler create_pack !
            with patch("app.agent.supervisor.run_creative_pack_agent") as mock_create:
                second = run_autonomous_agent_cycle(
                    db_target=db_url,
                    tenant_slug="plateforme-bet-1",
                    req=req,
                    settings=_offline_settings(),
                    scraper_override=_FakeScraper("plateforme-bet-1"),
                    dataset_path_override=csv_path,
                    models_dir_override=root / "models",
                    strategy_generator_override=_failing_gen,
                    exports_root=root / "exports",
                )
                mock_create.assert_not_called()

            self.assertEqual(second.status, "completed")
            self.assertTrue(second.resumed_from_checkpoint)
            self.assertEqual(second.campaign_id, first.campaign_id)

    def test_agent_api_routes_enforce_tenant_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_url = f"sqlite:///{(root / 'api.db').as_posix()}"
            csv_path = root / "players.csv"
            _build_synthetic_players_csv(csv_path)
            init_database(db_url)
            seed_default_users(db_url)

            def _failing_gen(_u, _s, _schema, _p):
                raise RuntimeError("Fallback")

            app = create_app(
                database_url=db_url,
                scraper_override=_FakeScraper("plateforme-bet-1"),
                dataset_path_override=csv_path,
                models_dir_override=root / "models",
                strategy_generator_override=_failing_gen,
                exports_dir_override=root / "exports",
                enable_scheduler=False,
                settings_override=_offline_settings(),
            )
            with TestClient(app) as client:
                login = client.post(
                    "/api/v1/auth/login",
                    json={
                        "tenant_slug": "plateforme-bet-1",
                        "email": "manager@bet-platform-1.local",
                        "password": "BetPlat1#2026",
                    },
                )
                self.assertEqual(login.status_code, 200)

                run_resp = client.post(
                    "/api/v1/workspace/plateforme-bet-1/agent/run",
                    json={"trigger_source": "api", "dry_run": True, "use_vision_qa": False, "idempotency_key": "api:1"},
                )
                self.assertEqual(run_resp.status_code, 200)
                run_id = run_resp.json()["run_id"]
                self.assertEqual(run_resp.json()["status"], "dry_run_completed")

                hist = client.get("/api/v1/workspace/plateforme-bet-1/agent/runs")
                self.assertEqual(hist.status_code, 200)
                self.assertEqual(len(hist.json()["runs"]), 1)

                detail = client.get(f"/api/v1/workspace/plateforme-bet-1/agent/runs/{run_id}")
                self.assertEqual(detail.status_code, 200)

                # Isolation multi-tenant : un manager de Bet 1 ne peut pas lancer/lire Bet 2.
                forbidden_run = client.post(
                    "/api/v1/workspace/plateforme-bet-2/agent/run",
                    json={"dry_run": True},
                )
                self.assertEqual(forbidden_run.status_code, 403)
                forbidden_list = client.get("/api/v1/workspace/plateforme-bet-2/agent/runs")
                self.assertEqual(forbidden_list.status_code, 403)

            listing = list_agent_runs(db_url, "plateforme-bet-1")
            self.assertEqual(len(listing["runs"]), 1)

    def test_agency_poster_dimensions_and_partner_branding(self) -> None:
        from PIL import Image

        from app.ai.agency_poster import AGENCY_LAYOUT_DIMENSIONS, export_agency_poster
        from app.ai.schemas import CampaignKPIs, MarketingBriefV2, MatchRecommendation, SmsCampaignDraft

        brief = MarketingBriefV2(
            brief_title="Agency Test",
            brand_name="Partner A",
            target_segment="Parieurs",
            eligible_critical_players=50,
            responsible_gambling_excluded_count=2,
            recommended_lever="Match Phare",
            campaign_objective="Engager.",
            mechanics=["Cotes"],
            local_payment_integration=["EcoCash"],
            operational_instructions=["Relire"],
            compliance_guardrails=["RG"],
            featured_matches=[
                MatchRecommendation(
                    match_label="Arsenal vs Liverpool",
                    competition="Premier League",
                    kickoff_time_utc="2026-12-26T20:00:00Z",
                    suggested_odds_angle="1/X/2",
                    campaign_hook="Choc",
                )
            ],
            sms_draft=SmsCampaignDraft(
                sms_text="Arsenal vs Liverpool sur Partner A !",
                target_url="partnera.com",
                featured_match="Arsenal vs Liverpool",
            ),
            kpis=CampaignKPIs(
                primary_metric="Clics",
                target_horizon_days=7,
                success_criteria=["+10%"],
            ),
        )
        cfg = _offline_settings()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for layout, expected_size in AGENCY_LAYOUT_DIMENSIONS.items():
                out = root / f"{layout}.png"
                export_agency_poster(
                    brief=brief,
                    output_path=out,
                    brand_meta={
                        "name": "PremierBet Africa",
                        "domain": "premierbet.africa",
                        "primary_color": "#00A859",
                        "secondary_color": "#071A12",
                        "payment_methods": ["EcoCash"],
                    },
                    competition="Premier League",
                    team_a="Arsenal",
                    team_b="Liverpool",
                    badge_a=None,
                    badge_b=None,
                    league_badge=None,
                    slate_matches=[{"team_a": "Arsenal", "team_b": "Liverpool", "odds": {"1": 1.85, "X": 3.5, "2": 4.2}}],
                    odds_map={"1": 1.85, "X": 3.5, "2": 4.2},
                    kickoff_raw="2026-12-26T20:00:00Z",
                    headline="FAITES VIBRER LE STADE",
                    subline="Placez votre pari avant le coup d'envoi.",
                    cta="PARIER MAINTENANT",
                    payments=["EcoCash"],
                    platform_label="premierbet.africa",
                    theme_name="football",
                    is_live=False,
                    live_score=None,
                    is_en=False,
                    enable_ai_backdrop=False,
                    settings=cfg,
                    layout_override=layout,
                )
                with Image.open(out) as im:
                    self.assertEqual(im.size, expected_size)

            blue_out = root / "blue.png"
            export_agency_poster(
                brief=brief,
                output_path=blue_out,
                brand_meta={
                    "name": "SkyLine Bet",
                    "domain": "skylinebet.com",
                    "primary_color": "#1D4ED8",
                    "secondary_color": "#060D21",
                    "payment_methods": ["Visa"],
                },
                competition="Premier League",
                team_a="Arsenal",
                team_b="Liverpool",
                badge_a=None,
                badge_b=None,
                league_badge=None,
                slate_matches=[{"team_a": "Arsenal", "team_b": "Liverpool", "odds": {"1": 1.85, "X": 3.5, "2": 4.2}}],
                odds_map={"1": 1.85, "X": 3.5, "2": 4.2},
                kickoff_raw="2026-12-26T20:00:00Z",
                headline="FAITES VIBRER LE STADE",
                subline="Placez votre pari avant le coup d'envoi.",
                cta="PARIER MAINTENANT",
                payments=["Visa"],
                platform_label="skylinebet.com",
                theme_name="football",
                is_live=False,
                live_score=None,
                is_en=False,
                enable_ai_backdrop=False,
                settings=cfg,
                layout_override="agency_clash_square",
            )
            self.assertNotEqual((root / "agency_clash_square.png").read_bytes(), blue_out.read_bytes())


if __name__ == "__main__":
    unittest.main()
