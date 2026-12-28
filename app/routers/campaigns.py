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
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.ai.schemas import CampaignGenerateRequest, CampaignSmsUpdateRequest
from app.core.state_backend import DistributedRateLimiter
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime
from app.services.collector_service import CollectorError
from app.services.plan_service import list_campaigns_with_feedback, record_campaign_feedback
from app.services.strategy_service import (
    generate_tenant_campaign,
    get_campaign_export_path,
    list_tenant_campaigns,
    update_campaign_sms,
)


class CampaignFeedbackPayload(BaseModel):
    launch_status: Literal["launched", "not_launched"]
    not_launched_reason: str = Field(default="", max_length=600)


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

        return FileResponse(
            path=export_file_path,
            media_type=media_type,
            filename=export_file_path.name,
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
