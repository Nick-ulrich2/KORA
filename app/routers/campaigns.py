"""Routes de l'IA Stratège : génération de campagnes, édition SMS et exports PDF/Excel.

CONTEXTE DANS LE PROJET :
- Qui appelle ces routes ? La page `/campaigns` du frontend :
  - `POST /campaigns/generate` : bouton « Générer la campagne IA ».
  - `GET /campaigns` : menu déroulant de l'historique des campagnes déjà créées.
  - `PATCH /campaigns/{id}/sms` : bouton « Enregistrer » quand le marketeur corrige le SMS.
  - `GET /campaigns/{id}/pdf` et `/excel` : boutons « Télécharger PDF » et « Télécharger Excel ».
- Où se trouve la logique métier ? Dans `app/services/strategy_service.py` (qui appelle
  `app/ai/client.py` pour Gemini, `pdf_exporter.py` et `excel_exporter.py`).
- En cas de bug à la génération, quoi vérifier en premier ? Qu'un modèle churn a déjà
  été entraîné sur la plateforme, qu'il y a des matchs en base, et que `GEMINI_API_KEY`
  est valide dans `.env`.
"""

from __future__ import annotations

import io
import zipfile
from typing import Any, Literal

from fastapi import APIRouter, Cookie, Header, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.agent.contracts import AgentRunRequest
from app.agent.supervisor import run_autonomous_agent_cycle
from app.ai.schemas import CampaignGenerateRequest, CampaignSmsUpdateRequest
from app.core.state_backend import DistributedRateLimiter
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime
from app.services.collector_service import CollectorError
from app.services.plan_service import (
    get_cached_ready_campaign,
    list_campaigns_with_feedback,
    record_campaign_feedback,
)
from app.services.strategy_service import (
    generate_tenant_campaign,
    get_campaign_export_path,
    list_tenant_campaigns,
    update_campaign_sms,
)


class CampaignFeedbackPayload(BaseModel):
    launch_status: Literal["launched", "not_launched"]
    not_launched_reason: str = Field(default="", max_length=600)


class QuickPrepareCampaignPayload(BaseModel):
    language: Literal["fr", "en"] = "fr"
    use_cached: bool = True


def build_campaigns_router(app_runtime: AppRuntime) -> APIRouter:
    """Crée les endpoints des campagnes marketing générées avec Gemini."""
    router = APIRouter(tags=["AI Strategist"])
    # Protège le quota Gemini : max 20 générations par heure et par utilisateur.
    campaign_rate_limiter = DistributedRateLimiter(
        max_failures=20,
        window_seconds=3600,
        redis_url=app_runtime.settings.redis_url,
    )

    @router.post("/api/v1/workspace/{slug}/campaigns/generate")
    def workspace_campaign_generate(
        slug: str,
        campaign_request: CampaignGenerateRequest,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Crée une campagne complète (plan d'action IA + SMS + PDF + Excel) en français ou anglais."""
        platform_slug, _token_data, connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        if app_runtime.strategy_generator_override is None:
            limiter_key = f"cmp:{platform_slug}:{connected_user.id}"
            if campaign_rate_limiter.is_blocked(limiter_key):
                raise CollectorError(
                    "Limite de 20 campagnes générées par heure atteinte. Réessayez plus tard.",
                    status_code=429,
                )
            campaign_rate_limiter.record_failure(limiter_key)
        return generate_tenant_campaign(
            app_runtime.active_db_url,
            platform_slug,
            campaign_request,
            generator_fn=app_runtime.strategy_generator_override,
            exports_root=app_runtime.exports_dir_override,
            scraper=app_runtime.scraper_override,
            settings=app_runtime.settings,
        )

    @router.post("/api/v1/workspace/{slug}/campaigns/quick-prepare")
    async def workspace_campaign_quick_prepare(
        slug: str,
        payload: QuickPrepareCampaignPayload,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Retourne instantanément la campagne en cache (1er clic) ou en génère une nouvelle."""
        import uuid

        platform_slug, _token_data, _connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        if payload.use_cached:
            cached = await run_in_threadpool(
                get_cached_ready_campaign,
                app_runtime.active_db_url,
                platform_slug,
                app_runtime.exports_dir_override,
                24,
            )
            if cached is not None:
                return cached

        def _generate_fresh() -> dict[str, Any]:
            req = AgentRunRequest(
                trigger_source="api",
                language=payload.language,
                risk_scope="at_risk",
                target_persona="ALL",
                dry_run=True,
                idempotency_key=f"quick_{uuid.uuid4().hex[:14]}",
                max_qa_retries=0,
                refresh_sports=False,
                use_vision_qa=False,
            )
            run_result = run_autonomous_agent_cycle(
                db_target=app_runtime.active_db_url,
                tenant_slug=platform_slug,
                req=req,
                settings=app_runtime.settings,
                scraper_override=app_runtime.scraper_override,
                dataset_path_override=app_runtime.dataset_path_override,
                models_dir_override=app_runtime.models_dir_override,
                strategy_generator_override=app_runtime.strategy_generator_override,
                exports_root=app_runtime.exports_dir_override,
            )
            if not run_result.campaign_id:
                raise CollectorError(
                    run_result.error_message or "Échec de génération de la campagne.",
                    status_code=500,
                )
            fresh = list_campaigns_with_feedback(app_runtime.active_db_url, platform_slug, limit=10)
            match_item = next(
                (c for c in fresh.get("campaigns") or [] if c.get("campaign_id") == run_result.campaign_id),
                None,
            )
            base_url = f"/api/v1/workspace/{platform_slug}/campaigns/{run_result.campaign_id}"
            d_obj = run_result.deliverables
            deliverables = {
                "campaign_id": run_result.campaign_id,
                "title": (match_item or {}).get("title") or (d_obj.title if d_obj else ""),
                "target_segment": (match_item or {}).get("target_segment") or "",
                "sms_text": (match_item or {}).get("sms_text") or (d_obj.sms_text if d_obj else ""),
                "model_used": (match_item or {}).get("model_used") or "",
                "exported_targets_count": int(
                    (match_item or {}).get("exported_targets_count")
                    or (d_obj.exported_targets_count if d_obj else 0)
                ),
                "poster_url": f"{base_url}/poster",
                "pdf_url": f"{base_url}/pdf",
                "excel_url": f"{base_url}/excel",
                "pack_zip_url": f"{base_url}/pack.zip",
                "created_at_utc": (match_item or {}).get("created_at_utc") or "",
            }
            qa_score = run_result.qa_verdict.score if run_result.qa_verdict else None
            return {
                "cached": False,
                "campaign_id": run_result.campaign_id,
                "deliverables": deliverables,
                "campaign_item": match_item or {**deliverables, "launch_status": "proposed", "not_launched_reason": None},
                "qa_score": qa_score,
            }

        return await run_in_threadpool(_generate_fresh)

    @router.get("/api/v1/workspace/{slug}/campaigns")
    def workspace_campaigns_list(
        slug: str,
        limit: int = Query(default=50, ge=1, le=100),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Renvoie les campagnes proposées pour cette plateforme avec leur statut de lancement."""
        platform_slug, _token_data, _connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        return list_campaigns_with_feedback(app_runtime.active_db_url, platform_slug, limit=limit)

    @router.patch("/api/v1/workspace/{slug}/campaigns/{campaign_id}/feedback")
    def workspace_campaign_feedback(
        slug: str,
        campaign_id: str,
        payload: CampaignFeedbackPayload,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Enregistre qu'une campagne a été lancée ou le motif pour lequel elle ne l'a pas été."""
        platform_slug, _token_data, connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        return record_campaign_feedback(
            app_runtime.active_db_url,
            platform_slug,
            campaign_id,
            connected_user.id,
            launch_status=payload.launch_status,
            not_launched_reason=payload.not_launched_reason,
        )

    @router.patch("/api/v1/workspace/{slug}/campaigns/{campaign_id}/sms")
    def workspace_campaign_update_sms(
        slug: str,
        campaign_id: str,
        sms_update_request: CampaignSmsUpdateRequest,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> dict[str, Any]:
        """Enregistre le SMS modifié à la main par le marketeur et régénère le PDF correspondant."""
        platform_slug, _token_data, _connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        return update_campaign_sms(
            app_runtime.active_db_url,
            platform_slug,
            campaign_id,
            sms_update_request.sms_text,
        )

    def _download_campaign_file(
        slug: str,
        campaign_id: str,
        file_kind: Literal["pdf", "excel", "poster"],
        authorization: str | None,
        cookie_token: str | None,
    ) -> FileResponse:
        """Fonction commune pour télécharger le PDF, l'Excel ou l'affiche PNG d'une campagne."""
        platform_slug, _token_data, _connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        export_file_path = get_campaign_export_path(
            app_runtime.active_db_url,
            platform_slug,
            campaign_id,
            kind=file_kind,
        )

        if file_kind == "pdf":
            media_type = "application/pdf"
        elif file_kind == "poster":
            media_type = "image/png"
        else:
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        headers = {"Cache-Control": "private, max-age=86400"} if file_kind == "poster" else None
        return FileResponse(
            path=export_file_path,
            media_type=media_type,
            filename=export_file_path.name,
            headers=headers,
        )

    @router.get("/api/v1/workspace/{slug}/campaigns/{campaign_id}/pdf")
    def workspace_campaign_pdf(
        slug: str,
        campaign_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> FileResponse:
        """Télécharge le cahier des charges PDF de la campagne choisie."""
        return _download_campaign_file(slug, campaign_id, "pdf", authorization, cookie_token)

    @router.get("/api/v1/workspace/{slug}/campaigns/{campaign_id}/excel")
    def workspace_campaign_excel(
        slug: str,
        campaign_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> FileResponse:
        """Télécharge la liste Excel des joueurs contactables (hors Jeu Responsable)."""
        return _download_campaign_file(slug, campaign_id, "excel", authorization, cookie_token)

    @router.get("/api/v1/workspace/{slug}/campaigns/{campaign_id}/poster")
    def workspace_campaign_poster(
        slug: str,
        campaign_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> FileResponse:
        """Télécharge ou affiche l'affiche marketing PNG générée pour la campagne."""
        return _download_campaign_file(slug, campaign_id, "poster", authorization, cookie_token)

    @router.get("/api/v1/workspace/{slug}/campaigns/{campaign_id}/pack.zip")
    def workspace_campaign_pack_zip(
        slug: str,
        campaign_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ) -> StreamingResponse:
        """Regroupe l'affiche PNG, la liste Excel et le SMS dans un ZIP téléchargeable."""
        platform_slug, _token_data, _connected_user = app_runtime.authorize_workspace(slug, authorization, cookie_token)
        excel_path = get_campaign_export_path(app_runtime.active_db_url, platform_slug, campaign_id, kind="excel")
        poster_path = get_campaign_export_path(app_runtime.active_db_url, platform_slug, campaign_id, kind="poster")

        # Récupère le dernier SMS sauvegardé pour l'inclure en fichier texte.
        campaigns_data = list_tenant_campaigns(app_runtime.active_db_url, platform_slug, limit=100)
        sms_content = ""
        for item in campaigns_data.get("campaigns") or []:
            if item.get("campaign_id") == campaign_id:
                sms_content = str(item.get("sms_text") or "")
                break

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(poster_path, arcname="Affiche_Campagne.png")
            zf.write(excel_path, arcname="Liste_Joueurs_A_Contacter.xlsx")
            zf.writestr("SMS_Campagne.txt", sms_content.encode("utf-8"))
        zip_buffer.seek(0)

        filename = f"kora_pack_{platform_slug}_{campaign_id}.zip"
        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return router
