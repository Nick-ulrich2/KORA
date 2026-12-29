"""Workers spécialisés V3 réutilisant strictement les services V2 comme Tools fiables.

Chaque worker reçoit `tenant_slug` verrouillé par le Supervisor Python (jamais
choisi par un LLM) et renvoie un contrat Pydantic strict (`Structured Handoff`).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from app.agent.contracts import (
    AgentRunRequest,
    ChurnIntelReport,
    CreativePackReport,
    CriticQAVerdict,
    SportsScoutReport,
    VisionPosterAudit,
)
from app.ai.client import analyze_image_structured
from app.ai.schemas import CampaignGenerateRequest
from app.core.config import Settings, get_settings
from app.services.churn_service import (
    get_churn_summary,
    resolve_tenant_dataset_path,
    train_tenant_churn,
)
from app.services.collector_service import (
    get_tenant_market_snapshot,
    run_tenant_scrape,
)
from app.services.email_service import send_tenant_campaign_email
from app.services.strategy_service import generate_tenant_campaign

logger = logging.getLogger(__name__)

_FORBIDDEN_POSTER_TERMS = (
    "dormant",
    "à risque",
    "a risque",
    "churn",
    "relancer",
    "réactiver",
    "reactiver",
    "segment",
)

VisionAuditFn = Callable[[Path, str, str, type[VisionPosterAudit]], tuple[VisionPosterAudit, str]]


def run_data_churn_agent(
    db_target: str | Path,
    tenant_slug: str,
    dataset_path_override: Path | None = None,
    models_dir_override: Path | None = None,
) -> ChurnIntelReport:
    """Agent Data/Churn : analyse les départs à risque et entraîne le modèle si absent."""
    summary = get_churn_summary(db_target, tenant_slug)
    auto_trained = False

    if not summary.get("has_model"):
        dataset_path = dataset_path_override
        if dataset_path is None:
            try:
                dataset_path = resolve_tenant_dataset_path(tenant_slug)
            except Exception:
                dataset_path = None
        if dataset_path is not None and dataset_path.exists():
            logger.info("Agent Data/Churn : entraînement auto du modèle pour %s", tenant_slug)
            train_tenant_churn(
                db_target=db_target,
                tenant_slug=tenant_slug,
                dataset_path=dataset_path,
                models_dir=models_dir_override,
            )
            auto_trained = True
            summary = get_churn_summary(db_target, tenant_slug)

    totals = summary.get("totals") or {}
    critical = int(totals.get("critical", 0))
    moderate = int(totals.get("moderate", 0))
    total_players = int(totals.get("total_players", 0))
    excluded_rg = int(totals.get("excluded_rg", 0))
    spike = total_players > 0 and (critical / float(total_players)) >= 0.15

    metrics = (summary.get("active_model") or {}).get("metrics") or {}
    top_drivers = list((metrics.get("top_drivers_auc_drop") or {}).keys())[:3]

    # Choisit le persona avec le plus grand volume critique (ou ALL si équilibré).
    by_persona = summary.get("by_persona") or []
    best_persona = "ALL"
    if by_persona:
        sorted_p = sorted(by_persona, key=lambda p: int(p.get("critical_count", 0)), reverse=True)
        if int(sorted_p[0].get("critical_count", 0)) >= 10:
            best_persona = str(sorted_p[0]["persona"])

    return ChurnIntelReport(
        tenant_slug=tenant_slug,
        has_model=bool(summary.get("has_model")),
        auto_trained=auto_trained,
        total_players=total_players,
        critical_count=critical,
        moderate_count=moderate,
        excluded_rg_count=excluded_rg,
        churn_spike_detected=spike,
        recommended_persona=best_persona,
        top_drivers=top_drivers,
    )


def run_sports_scout_agent(
    db_target: str | Path,
    tenant_slug: str,
    refresh_sports: bool = True,
    scraper_override=None,
) -> SportsScoutReport:
    """Agent Veille Sportive : rafraîchit The Odds API si possible puis sélectionne la meilleure affiche."""
    refreshed = False
    refresh_error: str | None = None

    if refresh_sports:
        try:
            run_tenant_scrape(db_target, tenant_slug, scraper=scraper_override, mode="fast")
            refreshed = True
        except Exception as exc:
            refresh_error = str(exc)
            logger.warning("Agent Veille Sportive : rafraîchissement ignoré (%s) — repli cache SQL.", exc)

    snapshot = get_tenant_market_snapshot(db_target, tenant_slug, limit=500, offset=0)
    matches = snapshot.get("matches") or []
    live_matches = [m for m in matches if str(m.get("match_status") or "").lower() == "live"]

    def _has_valid_odds(m: dict[str, Any]) -> bool:
        odds = m.get("odds") or {}
        return isinstance(odds.get("1"), (int, float)) and isinstance(odds.get("2"), (int, float))

    featured = None
    if live_matches:
        featured = next((m for m in live_matches if _has_valid_odds(m)), live_matches[0])
    elif matches:
        featured = next((m for m in matches if _has_valid_odds(m)), matches[0])

    featured_id = str(featured.get("external_match_id")) if featured and featured.get("external_match_id") else None
    featured_label = f"{featured['home_team']} vs {featured['away_team']}" if featured else ""
    competition = str(featured.get("competition") or "") if featured else ""

    return SportsScoutReport(
        tenant_slug=tenant_slug,
        refreshed=refreshed,
        refresh_error=refresh_error,
        total_matches=len(matches),
        live_count=len(live_matches),
        featured_match_id=featured_id,
        featured_match_label=featured_label,
        competition=competition,
        top_matches=matches[:3],
    )


def run_creative_pack_agent(
    db_target: str | Path,
    tenant_slug: str,
    req: AgentRunRequest,
    churn_report: ChurnIntelReport,
    sports_report: SportsScoutReport,
    generator_override=None,
    exports_root: Path | None = None,
    scraper_override=None,
    settings: Settings | None = None,
    poster_layout_override: str | None = None,
    poster_palette_override: str | None = None,
    critic_feedback: str | None = None,
) -> CreativePackReport:
    """Agent Stratège + Directeur Artistique : génère le pack complet PDF + Excel + SMS + Affiche PNG."""
    chosen_persona = req.target_persona
    if chosen_persona == "AUTO":
        chosen_persona = churn_report.recommended_persona

    camp_req = CampaignGenerateRequest(
        target_persona=chosen_persona,
        risk_scope=req.risk_scope,
        featured_match_id=sports_report.featured_match_id,
        lever=req.lever,
        promo_note=req.promo_note,
        language=req.language,
        use_prod_fallback=(req.trigger_source != "api"),
    )

    result = generate_tenant_campaign(
        db_target=db_target,
        tenant_slug=tenant_slug,
        req=camp_req,
        generator_fn=generator_override,
        exports_root=exports_root,
        scraper=scraper_override,
        settings=settings,
        poster_layout_override=poster_layout_override,
        poster_palette_override=poster_palette_override,
        critic_feedback=critic_feedback,
    )
    brief = result.get("brief") or {}
    sms_text = str((brief.get("sms_draft") or {}).get("sms_text") or "")

    return CreativePackReport(
        campaign_id=str(result["campaign_id"]),
        title=str(brief.get("brief_title") or ""),
        model_used=str(result["model_used"]),
        exported_targets_count=int(result["exported_targets_count"]),
        pdf_path=str(result["pdf_path"]),
        excel_path=str(result["excel_path"]),
        poster_path=str(result["poster_path"]),
        sms_text=sms_text,
        poster_layout=poster_layout_override,
        poster_palette=poster_palette_override,
        brief=brief,
    )


def run_critic_qa_agent(
    pack: CreativePackReport,
    churn_report: ChurnIntelReport,
    sports_report: SportsScoutReport,
    use_vision_qa: bool = True,
    settings: Settings | None = None,
    vision_audit_fn: VisionAuditFn | None = None,
) -> CriticQAVerdict:
    """Critic QA Gate : garde-fous déterministes stricts + audit visuel optionnel Gemini Vision."""
    pdf_ok = Path(pack.pdf_path).exists() and Path(pack.pdf_path).stat().st_size > 200
    excel_ok = Path(pack.excel_path).exists() and Path(pack.excel_path).stat().st_size > 200
    poster_path = Path(pack.poster_path)
    poster_exists = poster_path.exists() and poster_path.stat().st_size > 500

    poster_valid_img = False
    if poster_exists:
        try:
            from PIL import Image

            with Image.open(poster_path) as im:
                w, h = im.size
                poster_valid_img = w >= 600 and h >= 600
        except Exception:
            poster_valid_img = False

    sms_clean = (pack.sms_text or "").strip()
    sms_ok = len(sms_clean) >= 10
    if sms_ok and sports_report.featured_match_label:
        home_team = sports_report.featured_match_label.split(" vs ")[0].strip().lower()
        brand_low = str(pack.brief.get("brand_name") or "").lower()
        sms_ok = (home_team in sms_clean.lower()) or (bool(brand_low) and brand_low in sms_clean.lower())

    poster_copy = pack.brief.get("poster_copy") or {}
    combined_copy = " ".join(
        str(poster_copy.get(k) or "") for k in ("headline", "subline", "cta_label")
    ).lower()
    no_crm_jargon = not any(term in combined_copy for term in _FORBIDDEN_POSTER_TERMS)

    rg_recorded = int(pack.brief.get("responsible_gambling_excluded_count", -1)) >= 0
    targets_non_negative = int(pack.brief.get("eligible_critical_players", -1)) >= 0

    checks: dict[str, bool] = {
        "pdf_exists": pdf_ok,
        "excel_exists": excel_ok,
        "poster_exists": poster_exists,
        "poster_dimensions_ok": poster_valid_img,
        "sms_coherent": sms_ok,
        "no_crm_jargon_on_poster": no_crm_jargon,
        "rg_guardrail_recorded": rg_recorded and targets_non_negative,
    }

    issues: list[str] = []
    for name, ok in checks.items():
        if not ok:
            issues.append(f"Contrôle QA échoué : {name}")

    deterministic_passed = all(checks.values())
    score = int(round(100.0 * sum(1 for v in checks.values() if v) / len(checks)))
    vision_used = False
    vision_model: str | None = None
    correction_hint = ""

    cfg = settings or get_settings()
    should_run_vision = use_vision_qa and poster_valid_img and (
        vision_audit_fn is not None or bool(cfg.gemini_api_key)
    )
    if should_run_vision and deterministic_passed:
        system_prompt = (
            "Tu es Directeur Artistique QA strict pour des flyers de paris sportifs. "
            "Inspecte l'image PNG et juge objectivement lisibilité, chevauchements, "
            "cohérence sportive et présence d'un texte marketing incitatif + bouton CTA."
        )
        user_prompt = (
            f"Match annoncé : {sports_report.featured_match_label} ({sports_report.competition}). "
            "Vérifie que l'affiche est nette, sans texte coupé ni chevauché, sans faux logo grossier, "
            "et qu'elle contient bien un message marketing clair avant le bouton d'action."
        )
        try:
            if vision_audit_fn is not None:
                audit, vision_model = vision_audit_fn(poster_path, user_prompt, system_prompt, VisionPosterAudit)
            else:
                audit, vision_model = analyze_image_structured(
                    image_path=poster_path,
                    user_prompt=user_prompt,
                    system_prompt=system_prompt,
                    response_schema=VisionPosterAudit,
                    settings=cfg,
                )
            vision_used = True
            score = min(score, int(audit.score))
            if not (audit.readable and not audit.has_overlap_or_clipping and audit.has_marketing_cta and audit.score >= 70):
                issues.extend(audit.issues or ["L'audit visuel Gemini Vision a rejeté l'affiche."])
                correction_hint = audit.fix_hint or "Changer de format/palette pour améliorer la lisibilité."
        except Exception as exc:
            logger.warning("Gemini Vision QA indisponible (%s) — validation déterministe conservée.", exc)

    passed = deterministic_passed and len(issues) == 0
    if not passed and not correction_hint:
        correction_hint = "; ".join(issues[:3])

    return CriticQAVerdict(
        passed=passed,
        score=max(0, min(100, score)),
        issues=issues,
        correction_instructions=correction_hint,
        vision_used=vision_used,
        vision_model=vision_model,
        deterministic_checks=checks,
    )


def run_delivery_agent(
    db_target: str | Path,
    tenant_slug: str,
    campaign_id: str,
    recipient_email: str | None = None,
    dry_run: bool = False,
    settings: Settings | None = None,
    exports_root: Path | None = None,
) -> dict[str, Any]:
    """Agent Livraison : envoie le pack 4 pièces au marketeur (Human-in-the-Loop)."""
    if dry_run:
        return {
            "status": "dry_run_skipped",
            "sent_count": 0,
            "failed_count": 0,
            "recipient_email": recipient_email,
        }
    return send_tenant_campaign_email(
        db_target=db_target,
        tenant_slug=tenant_slug,
        recipient_email=recipient_email,
        campaign_id=campaign_id,
        settings=settings,
        exports_root=exports_root,
    )
