"""Routeur FastAPI V3 : réglages par plateforme (source données, planification, marque blanche, budget Odds)."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, BackgroundTasks, Cookie, File, Header, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.agent.analyst import sync_tenant_player_profiles
from app.core.config import PROJECT_ROOT
from app.db.database import get_connection
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime
from app.services.auth_service import AuthError
from app.services.churn_service import (
    delete_dataset_upload,
    import_tenant_players_csv,
    list_dataset_uploads,
    record_dataset_upload,
    resolve_tenant_dataset_path,
    train_tenant_churn,
    update_dataset_upload_churn_status,
)
from app.services.collector_service import CollectorError
from app.services.email_service import _is_brevo_ready, _is_smtp_ready, list_email_schedules
from app.services.plan_service import (
    _count_feedback_for_plan,
    _serialize_plan_row,
    create_campaign_plan,
    evaluate_due_campaign_plans,
    get_active_plan_summary,
    mark_notification_read,
)


class CampaignPlanCreatePayload(BaseModel):
    general_objective: str = Field(..., min_length=3, max_length=500)
    specific_objectives: str = Field(..., min_length=3, max_length=700)
    goal_target: str = Field(..., min_length=2, max_length=300)
    duration_days: int = Field(default=30, ge=1, le=365)
    schedule_frequency: Literal["daily", "weekly", "monthly"] = "weekly"
    schedule_day: str = Field(default="Vendredi", max_length=24)
    schedule_time: str = Field(default="14:00", max_length=10)
    recipient_emails: list[str] = Field(default_factory=list)

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_UPLOADS_BRAND_DIR = PROJECT_ROOT / "assets" / "brands" / "uploads"
_MAX_LOGO_BYTES = 2 * 1024 * 1024
logger = logging.getLogger(__name__)


def _train_churn_in_background(
    db_url: str,
    tenant_slug: str,
    models_dir: Path | None,
    upload_id: str | None = None,
) -> None:
    try:
        train_tenant_churn(db_url, tenant_slug, models_dir=models_dir)
        if upload_id:
            update_dataset_upload_churn_status(db_url, upload_id, "ready")
        logger.info("Modèle Churn entraîné en arrière-plan pour %s", tenant_slug)
    except Exception:
        if upload_id:
            try:
                update_dataset_upload_churn_status(db_url, upload_id, "failed")
            except Exception:
                pass
        logger.exception("Échec entraînement Churn en arrière-plan pour %s", tenant_slug)


class WebhookPlayerEvent(BaseModel):
    """Événement joueur temps réel poussé par une plateforme partenaire."""

    player_ref: str = Field(..., min_length=1, max_length=80)
    event_type: str = Field(..., min_length=1, max_length=40)
    vertical: str = Field(default="sportsbook", max_length=40)
    amount_usd: float = Field(default=0.0, ge=0.0)
    payment_method: str | None = Field(default=None, max_length=60)
    event_status: str = Field(default="success", max_length=30)
    favourite_sport: str | None = Field(default=None, max_length=60)
    responsible_gambling_flag: int | None = Field(default=None, ge=0, le=1)
    metadata: dict[str, Any] = Field(default_factory=dict)
    event_at_utc: str | None = None


def _validate_safe_external_url(raw_url: str) -> str:
    """Vérifie qu'une URL externe ne cible ni localhost ni une IP privée (anti-SSRF)."""
    cleaned_url = (raw_url or "").strip()
    parsed = urlparse(cleaned_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL API invalide (http:// ou https:// requis).")

    hostname = parsed.hostname.strip().lower()
    if hostname == "localhost" or hostname.endswith((".local", ".internal")):
        raise ValueError("Hôte local ou interne interdit pour des raisons de sécurité.")

    def _assert_public_ip(raw_ip: str) -> None:
        addr = ipaddress.ip_address(raw_ip)
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            raise ValueError("Adresse IP privée ou réservée interdite (protection anti-SSRF).")

    try:
        _assert_public_ip(hostname)
    except ValueError as ip_exc:
        if "interdite" in str(ip_exc):
            raise
        try:
            addr_info = socket.getaddrinfo(hostname, None)
        except socket.gaierror as dns_exc:
            raise ValueError(f"Nom de domaine introuvable : {hostname}") from dns_exc
        if not addr_info:
            raise ValueError(f"Nom de domaine introuvable : {hostname}")
        for entry in addr_info:
            _assert_public_ip(entry[4][0])

    return cleaned_url


class SettingsUpdatePayload(BaseModel):
    """Champs modifiables sur la page Réglages · Plateforme."""

    data_source_type: Literal["api_rest", "sql_readonly", "webhook", "csv"] = "csv"
    data_source_config: dict[str, Any] = Field(default_factory=dict)
    autonomous_enabled: bool = True
    schedule_frequency: Literal["daily", "weekly", "monthly"] = "weekly"
    schedule_day: str = Field(default="Vendredi", max_length=24)
    schedule_time: str = Field(default="14:00", max_length=10)
    default_language: Literal["fr", "en"] = "fr"
    primary_color: str | None = None
    secondary_color: str | None = None
    accent_color: str | None = None
    domain: str | None = Field(default=None, max_length=120)
    payment_methods: list[str] | None = None
    odds_mode: Literal["eco", "full"] = "eco"


def _ensure_settings_row(conn, tenant_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM tenant_settings WHERE tenant_id = ?",
        (tenant_id,),
    ).fetchone()
    if row is not None:
        return dict(row)
    conn.execute(
        "INSERT INTO tenant_settings (tenant_id) VALUES (?) ON CONFLICT (tenant_id) DO NOTHING",
        (tenant_id,),
    )
    conn.commit()
    return dict(
        conn.execute("SELECT * FROM tenant_settings WHERE tenant_id = ?", (tenant_id,)).fetchone()
    )


def _clean_hex(value: str | None, fallback: str) -> str:
    if value and _HEX_RE.match(value.strip()):
        return value.strip().upper()
    return fallback


def _mask_secret(config_dict: dict[str, Any]) -> dict[str, Any]:
    """Renvoie une copie de la configuration sans jamais exposer les secrets en clair."""
    safe = dict(config_dict)
    raw_token = str(safe.get("api_token") or "")
    safe["has_api_token"] = bool(raw_token)
    safe["api_token"] = ""
    raw_sql_url = str(safe.get("sql_url") or "")
    safe["has_sql_url"] = bool(raw_sql_url)
    safe["sql_url"] = ""
    return safe


def _build_settings_payload_with_conn(
    conn,
    runtime: AppRuntime,
    clean_slug: str,
    connected_user: Any,
    tenant_dict: dict[str, Any] | None = None,
    s_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble tout le payload /settings sur une seule connexion SQL ouverte."""
    if tenant_dict is None:
        tenant = conn.execute(
            "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {clean_slug}", status_code=404)
        tenant_dict = dict(tenant)

    tid = tenant_dict["id"]
    if s_row is None:
        s_row = _ensure_settings_row(conn, tid)

    players_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM player_profiles WHERE tenant_id = ?",
        (tid,),
    ).fetchone()["cnt"]
    matches_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM matches WHERE tenant_id = ?",
        (tid,),
    ).fetchone()["cnt"]

    if connected_user.role == "group_admin":
        allowed_tenants = [
            {
                "slug": r["slug"],
                "name": r["name"],
                "primary_color": r["primary_color"],
            }
            for r in conn.execute(
                "SELECT slug, name, primary_color FROM tenants WHERE is_active = 1 ORDER BY slug"
            ).fetchall()
        ]
    else:
        allowed_tenants = [
            {
                "slug": tenant_dict["slug"],
                "name": tenant_dict["name"],
                "primary_color": tenant_dict["primary_color"],
            }
        ]

    sched_rows = conn.execute(
        """
        SELECT id, recipient_email, frequency, include_pdf, include_excel,
               is_active, last_sent_at_utc, created_at_utc
        FROM email_schedules
        WHERE tenant_id = ?
        ORDER BY created_at_utc DESC
        """,
        (tid,),
    ).fetchall()
    recipients = [
        {
            "schedule_id": r["id"],
            "recipient_email": r["recipient_email"],
            "frequency": r["frequency"],
            "include_pdf": bool(r["include_pdf"]),
            "include_excel": bool(r["include_excel"]),
            "is_active": bool(r["is_active"]),
            "last_sent_at_utc": r["last_sent_at_utc"],
            "created_at_utc": r["created_at_utc"],
        }
        for r in sched_rows
    ]
    upload_rows = conn.execute(
        """
        SELECT id, filename, file_size_bytes, rows_imported, profiles_synced,
               source_kind, churn_status, uploaded_by_email, content_hash, uploaded_at_utc
        FROM dataset_uploads
        WHERE tenant_id = ?
        ORDER BY uploaded_at_utc DESC
        LIMIT 30
        """,
        (tid,),
    ).fetchall()
    seen_keys: set[tuple[str, int]] = set()
    seen_hashes: set[str] = set()
    dup_ids: list[str] = []
    deduped_uploads: list[dict[str, Any]] = []
    for r in upload_rows:
        item = dict(r)
        name_key = (str(item.get("filename") or "").strip().lower(), int(item.get("rows_imported") or 0))
        h_val = str(item.get("content_hash") or "").strip()
        if name_key in seen_keys or (h_val and h_val in seen_hashes):
            dup_ids.append(str(item["id"]))
            continue
        seen_keys.add(name_key)
        if h_val:
            seen_hashes.add(h_val)
        item.pop("content_hash", None)
        deduped_uploads.append(item)
    if dup_ids:
        for did in dup_ids:
            conn.execute("DELETE FROM dataset_uploads WHERE id = ? AND tenant_id = ?", (did, tid))
        conn.commit()
    deduped_uploads = deduped_uploads[:10]

    raw_ds_config = json.loads(s_row.get("data_source_config_json") or "{}")
    logo_path = str(tenant_dict.get("logo_path") or "")
    has_custom_logo = bool(
        logo_path
        and "kora" not in logo_path.lower()
        and "placeholder" not in logo_path.lower()
        and (PROJECT_ROOT / logo_path).exists()
    )
    smtp_configured = _is_brevo_ready(runtime.settings) or _is_smtp_ready(runtime.settings)

    return {
        "tenant_slug": clean_slug,
        "tenant_name": tenant_dict["name"],
        "user_role": connected_user.role,
        "allowed_tenants": allowed_tenants,
        "data_source": {
            "type": s_row.get("data_source_type") or "csv",
            "config": _mask_secret(raw_ds_config),
            "players_loaded": int(players_count),
            "upload_history": deduped_uploads,
        },
        "schedule": {
            "autonomous_enabled": bool(s_row.get("autonomous_enabled", 1)),
            "frequency": s_row.get("schedule_frequency") or "weekly",
            "day": s_row.get("schedule_day") or "Vendredi",
            "time": s_row.get("schedule_time") or "14:00",
            "default_language": s_row.get("default_language") or "fr",
            "smtp_configured": smtp_configured,
            "recipients": recipients,
        },
        "brand_kit": {
            "name": tenant_dict["name"],
            "domain": tenant_dict["domain"],
            "primary_color": tenant_dict["primary_color"],
            "secondary_color": tenant_dict["secondary_color"],
            "accent_color": s_row.get("accent_color") or "#DC2626",
            "payment_methods": json.loads(tenant_dict.get("payment_methods_json") or "[]"),
            "has_logo": has_custom_logo,
            "logo_url": f"/api/v1/workspace/{clean_slug}/settings/logo" if has_custom_logo else None,
        },
        "odds_budget": {
            "mode": s_row.get("odds_mode") or "eco",
            "api_key_configured": bool(runtime.settings.odds_api_key),
            "cached_matches": int(matches_count),
            "monthly_quota_total": 500,
        },
    }


def _build_plan_summary_with_conn(conn, tenant_id: str, tenant_slug: str) -> dict[str, Any]:
    plan_rows = conn.execute(
        """
        SELECT * FROM campaign_plans
        WHERE tenant_id = ?
        ORDER BY created_at_utc DESC
        LIMIT 6
        """,
        (tenant_id,),
    ).fetchall()
    active_plan = None
    recent_plans = []
    for r in plan_rows:
        counts = _count_feedback_for_plan(conn, tenant_id, str(r["started_at_utc"]))
        serialized = _serialize_plan_row(r, counts)
        recent_plans.append(serialized)
        if active_plan is None and serialized["status"] in {"active", "due_notified"}:
            active_plan = serialized

    notif_rows = conn.execute(
        """
        SELECT id, kind, title, message, plan_id, is_read, created_at_utc
        FROM tenant_notifications
        WHERE tenant_id = ?
        ORDER BY is_read ASC, created_at_utc DESC
        LIMIT 12
        """,
        (tenant_id,),
    ).fetchall()
    unread_count = sum(1 for r in notif_rows if not bool(r["is_read"]))
    reason_rows = conn.execute(
        """
        SELECT campaign_id, not_launched_reason, updated_at_utc
        FROM campaign_feedback
        WHERE tenant_id = ? AND launch_status = 'not_launched' AND not_launched_reason IS NOT NULL
        ORDER BY updated_at_utc DESC
        LIMIT 5
        """,
        (tenant_id,),
    ).fetchall()
    return {
        "tenant_slug": tenant_slug,
        "active_plan": active_plan,
        "recent_plans": recent_plans,
        "unread_notifications_count": unread_count,
        "notifications": [
            {
                "id": r["id"],
                "kind": r["kind"],
                "title": r["title"],
                "message": r["message"],
                "plan_id": r["plan_id"],
                "is_read": bool(r["is_read"]),
                "created_at_utc": r["created_at_utc"],
            }
            for r in notif_rows
        ],
        "recent_feedback_reasons": [dict(r) for r in reason_rows],
    }


def _build_campaigns_payload_with_conn(conn, tenant_id: str, tenant_slug: str, brand_name: str, limit: int = 50) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT c.id, c.title, c.target_segment, c.brief_json, c.sms_text,
               c.model_used, c.created_at_utc,
               COALESCE(f.launch_status, 'proposed') AS launch_status,
               f.not_launched_reason,
               f.updated_at_utc AS feedback_updated_at_utc
        FROM campaigns c
        LEFT JOIN campaign_feedback f ON f.campaign_id = c.id
        WHERE c.tenant_id = ?
        ORDER BY c.created_at_utc DESC
        LIMIT ?
        """,
        (tenant_id, max(1, min(int(limit), 100))),
    ).fetchall()
    counts = {"proposed": 0, "launched": 0, "not_launched": 0}
    enriched = []
    for r in rows:
        cid = str(r["id"])
        st = str(r["launch_status"] or "proposed")
        if st not in counts:
            st = "proposed"
        counts[st] += 1
        blob = json.loads(r["brief_json"] or "{}")
        base_url = f"/api/v1/workspace/{tenant_slug}/campaigns/{cid}"
        enriched.append(
            {
                "campaign_id": cid,
                "title": r["title"],
                "target_segment": r["target_segment"],
                "sms_text": r["sms_text"] or "",
                "model_used": r["model_used"] or "",
                "exported_targets_count": int(blob.get("exported_targets_count") or 0),
                "created_at_utc": r["created_at_utc"],
                "launch_status": st,
                "not_launched_reason": r["not_launched_reason"],
                "feedback_updated_at_utc": r["feedback_updated_at_utc"],
                "poster_url": f"{base_url}/poster",
                "pdf_url": f"{base_url}/pdf",
                "excel_url": f"{base_url}/excel",
                "pack_zip_url": f"{base_url}/pack.zip",
            }
        )
    return {
        "tenant_slug": tenant_slug,
        "brand_name": brand_name,
        "counts": counts,
        "campaigns": enriched,
    }


def build_settings_router(runtime: AppRuntime) -> APIRouter:
    """Construit les routes `/api/v1/workspace/{slug}/settings*` et `/bootstrap`."""
    router = APIRouter(tags=["Settings V3"])

    @router.get("/api/v1/workspace/{slug}/bootstrap")
    def get_workspace_bootstrap(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        """Charge réglages, plan actif, fils du user et campagnes en 1 seule connexion SQL."""
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        with get_connection(runtime.active_db_url) as conn:
            tenant = conn.execute(
                "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
                (clean_slug,),
            ).fetchone()
            if tenant is None:
                raise CollectorError(f"Plateforme introuvable : {slug}", status_code=404)
            tenant_dict = dict(tenant)
            tid = tenant_dict["id"]
            settings_payload = _build_settings_payload_with_conn(conn, runtime, clean_slug, connected_user, tenant_dict=tenant_dict)
            plan_payload = _build_plan_summary_with_conn(conn, tid, clean_slug)
            thread_rows = conn.execute(
                """
                SELECT id, title, language, last_campaign_id, created_at_utc, updated_at_utc
                FROM chat_threads
                WHERE tenant_id = ? AND user_id = ?
                ORDER BY updated_at_utc DESC
                LIMIT 30
                """,
                (tid, connected_user.id),
            ).fetchall()
            campaigns_payload = _build_campaigns_payload_with_conn(
                conn,
                tid,
                clean_slug,
                tenant_dict["name"],
                limit=50,
            )
        return {
            "settings": settings_payload,
            "plan": plan_payload,
            "threads": [dict(r) for r in thread_rows],
            "campaigns": campaigns_payload,
        }

    @router.get("/api/v1/workspace/{slug}/settings")
    def get_workspace_settings(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        with get_connection(runtime.active_db_url) as conn:
            return _build_settings_payload_with_conn(conn, runtime, clean_slug, connected_user)

    @router.put("/api/v1/workspace/{slug}/settings")
    def update_workspace_settings(
        slug: str,
        payload: SettingsUpdatePayload,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        now_iso = datetime.now(timezone.utc).isoformat()

        with get_connection(runtime.active_db_url) as conn:
            tenant = conn.execute(
                "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
                (clean_slug,),
            ).fetchone()
            if tenant is None:
                raise CollectorError(f"Plateforme introuvable : {slug}", status_code=404)
            tenant_dict = dict(tenant)
            s_row = _ensure_settings_row(conn, tenant_dict["id"])

            # Préserve le token API et la chaîne SQL déjà enregistrés si les champs reviennent vides.
            existing_cfg = json.loads(s_row.get("data_source_config_json") or "{}")
            merged_cfg = {**existing_cfg, **payload.data_source_config}
            if not payload.data_source_config.get("api_token") and existing_cfg.get("api_token"):
                merged_cfg["api_token"] = existing_cfg["api_token"]
            if not payload.data_source_config.get("sql_url") and existing_cfg.get("sql_url"):
                merged_cfg["sql_url"] = existing_cfg["sql_url"]

            accent = _clean_hex(payload.accent_color, s_row.get("accent_color") or "#DC2626")
            conn.execute(
                """
                UPDATE tenant_settings
                SET data_source_type = ?,
                    data_source_config_json = ?,
                    autonomous_enabled = ?,
                    schedule_frequency = ?,
                    schedule_day = ?,
                    schedule_time = ?,
                    default_language = ?,
                    accent_color = ?,
                    odds_mode = ?,
                    updated_at_utc = ?
                WHERE tenant_id = ?
                """,
                (
                    payload.data_source_type,
                    json.dumps(merged_cfg, ensure_ascii=False),
                    1 if payload.autonomous_enabled else 0,
                    payload.schedule_frequency,
                    payload.schedule_day.strip(),
                    payload.schedule_time.strip(),
                    payload.default_language,
                    accent,
                    payload.odds_mode,
                    now_iso,
                    tenant_dict["id"],
                ),
            )

            new_primary = _clean_hex(payload.primary_color, tenant_dict["primary_color"])
            new_secondary = _clean_hex(payload.secondary_color, tenant_dict["secondary_color"])
            new_domain = (payload.domain or tenant_dict["domain"]).strip()
            new_payments = (
                json.dumps([p.strip() for p in payload.payment_methods if p.strip()], ensure_ascii=False)
                if payload.payment_methods is not None
                else tenant_dict["payment_methods_json"]
            )
            conn.execute(
                """
                UPDATE tenants
                SET domain = ?, primary_color = ?, secondary_color = ?, payment_methods_json = ?
                WHERE id = ?
                """,
                (new_domain, new_primary, new_secondary, new_payments, tenant_dict["id"]),
            )
            conn.commit()
            updated_tenant = {
                **tenant_dict,
                "domain": new_domain,
                "primary_color": new_primary,
                "secondary_color": new_secondary,
                "payment_methods_json": new_payments,
            }
            updated_s_row = {
                **s_row,
                "data_source_type": payload.data_source_type,
                "data_source_config_json": json.dumps(merged_cfg, ensure_ascii=False),
                "autonomous_enabled": 1 if payload.autonomous_enabled else 0,
                "schedule_frequency": payload.schedule_frequency,
                "schedule_day": payload.schedule_day.strip(),
                "schedule_time": payload.schedule_time.strip(),
                "default_language": payload.default_language,
                "accent_color": accent,
                "odds_mode": payload.odds_mode,
            }
            return _build_settings_payload_with_conn(
                conn,
                runtime,
                clean_slug,
                connected_user,
                tenant_dict=updated_tenant,
                s_row=updated_s_row,
            )

    @router.post("/api/v1/workspace/{slug}/settings/logo")
    async def upload_workspace_logo(
        slug: str,
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        content_type = (file.content_type or "").lower()
        if content_type not in {"image/png", "image/jpeg", "image/webp"}:
            raise CollectorError("Format non supporté. Utilisez PNG, JPG ou WebP.", status_code=400)
        raw = await file.read()
        if not raw or len(raw) > _MAX_LOGO_BYTES:
            raise CollectorError("Image vide ou supérieure à 2 Mo.", status_code=400)

        ext = ".png" if "png" in content_type else (".webp" if "webp" in content_type else ".jpg")
        _UPLOADS_BRAND_DIR.mkdir(parents=True, exist_ok=True)
        out_path = _UPLOADS_BRAND_DIR / f"{clean_slug}_logo{ext}"
        out_path.write_bytes(raw)
        rel_path = str(out_path.relative_to(PROJECT_ROOT)).replace("\\", "/")

        with get_connection(runtime.active_db_url) as conn:
            conn.execute("UPDATE tenants SET logo_path = ? WHERE slug = ?", (rel_path, clean_slug))
            conn.commit()

        return {
            "status": "uploaded",
            "logo_url": f"/api/v1/workspace/{clean_slug}/settings/logo",
        }

    @router.get("/api/v1/workspace/{slug}/settings/logo")
    def get_workspace_logo(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        with get_connection(runtime.active_db_url) as conn:
            row = conn.execute("SELECT logo_path FROM tenants WHERE slug = ?", (clean_slug,)).fetchone()
        if row is None or not row["logo_path"]:
            raise CollectorError("Aucun logo personnalisé enregistré.", status_code=404)
        logo_file = PROJECT_ROOT / str(row["logo_path"])
        if not logo_file.exists():
            raise CollectorError("Fichier logo introuvable.", status_code=404)
        media_type = "image/png" if logo_file.suffix.lower() == ".png" else ("image/webp" if logo_file.suffix.lower() == ".webp" else "image/jpeg")
        return FileResponse(path=logo_file, media_type=media_type)

    @router.post("/api/v1/workspace/{slug}/settings/test-connection")
    def test_workspace_data_source(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        with get_connection(runtime.active_db_url) as conn:
            tenant = conn.execute("SELECT id FROM tenants WHERE slug = ? AND is_active = 1", (clean_slug,)).fetchone()
            if tenant is None:
                raise CollectorError(f"Plateforme introuvable : {slug}", status_code=404)
            s_row = _ensure_settings_row(conn, tenant["id"])

        source_type = s_row.get("data_source_type") or "csv"
        cfg = json.loads(s_row.get("data_source_config_json") or "{}")

        if source_type == "csv":
            count = sync_tenant_player_profiles(
                runtime.active_db_url,
                clean_slug,
                dataset_path=runtime.dataset_path_override,
            )
            if count > 0:
                return {"connected": True, "source_type": "csv", "message": f"Connecté ({count} joueurs chargés)."}
            try:
                path = runtime.dataset_path_override or resolve_tenant_dataset_path(clean_slug)
                return {"connected": path.exists(), "source_type": "csv", "message": f"Fichier prêt : {path.name}"}
            except CollectorError as exc:
                return {"connected": False, "source_type": "csv", "message": exc.detail}

        if source_type == "api_rest":
            url = str(cfg.get("api_url") or "").strip()
            try:
                safe_url = _validate_safe_external_url(url)
            except ValueError as url_exc:
                return {"connected": False, "source_type": "api_rest", "message": str(url_exc)}
            headers = {}
            token = str(cfg.get("api_token") or "").strip()
            if token:
                headers["Authorization"] = f"Bearer {token}"
            try:
                resp = requests.get(safe_url, headers=headers, timeout=5, allow_redirects=False)
                ok = 200 <= resp.status_code < 400
                return {
                    "connected": ok,
                    "source_type": "api_rest",
                    "status_code": resp.status_code,
                    "message": f"HTTP {resp.status_code}" if ok else f"Réponse inattendue HTTP {resp.status_code}",
                }
            except requests.RequestException as exc:
                return {"connected": False, "source_type": "api_rest", "message": f"Injoignable : {exc}"}

        if source_type == "sql_readonly":
            sql_url = str(cfg.get("sql_url") or "").strip()
            if not sql_url:
                return {"connected": False, "source_type": "sql_readonly", "message": "Chaîne SQL lecture seule manquante."}
            return {"connected": True, "source_type": "sql_readonly", "message": "Format SQL valide (connexion prête)."}

        # Webhook
        return {
            "connected": True,
            "source_type": "webhook",
            "webhook_url": f"/api/v1/workspace/{clean_slug}/events/webhook",
            "message": "Point de réception webhook prêt.",
        }

    @router.post("/api/v1/workspace/{slug}/settings/upload-csv")
    async def upload_workspace_players_csv(
        slug: str,
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        filename = (file.filename or "").lower()
        if not filename.endswith(".csv"):
            raise CollectorError("Seuls les fichiers .csv sont acceptés.", status_code=400)
        raw_bytes = await file.read()
        if not raw_bytes:
            raise CollectorError("Le fichier CSV est vide.", status_code=400)
        if len(raw_bytes) > runtime.max_csv_upload_bytes:
            max_mb = max(1, runtime.max_csv_upload_bytes // (1024 * 1024))
            raise CollectorError(
                f"Fichier CSV trop volumineux (limite maximale : {max_mb} Mo).",
                status_code=413,
            )
        result = await run_in_threadpool(
            import_tenant_players_csv,
            runtime.active_db_url,
            clean_slug,
            raw_bytes,
        )
        players_count = await run_in_threadpool(
            sync_tenant_player_profiles,
            runtime.active_db_url,
            clean_slug,
            None,
            True,
        )
        upload_id = await run_in_threadpool(
            record_dataset_upload,
            runtime.active_db_url,
            clean_slug,
            filename=file.filename or "players.csv",
            file_size_bytes=len(raw_bytes),
            rows_imported=result["rows_imported"],
            profiles_synced=players_count,
            source_kind="manual_csv",
            churn_status="training",
            uploaded_by_email=connected_user.email,
            content_hash=hashlib.sha256(raw_bytes).hexdigest(),
        )
        background_tasks.add_task(
            _train_churn_in_background,
            runtime.active_db_url,
            clean_slug,
            runtime.models_dir_override,
            upload_id,
        )
        return {
            **result,
            "status": "ok",
            "upload_id": upload_id,
            "profiles_synced": players_count,
            "churn_training_started": True,
        }

    @router.delete("/api/v1/workspace/{slug}/settings/dataset-uploads/{upload_id}")
    def delete_workspace_dataset_upload(
        slug: str,
        upload_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        return delete_dataset_upload(runtime.active_db_url, clean_slug, upload_id)

    @router.post("/api/v1/workspace/{slug}/events/webhook")
    async def ingest_workspace_webhook_events(
        slug: str,
        request: Request,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
        x_webhook_token: str | None = Header(default=None, alias="X-Webhook-Token"),
    ):
        """Reçoit un événement joueur unique ou un lot `{"events": [...]}` en temps réel.

        Authentification acceptée :
        - Session JWT / cookie (via `authorize_workspace`), OU
        - En-tête `X-Webhook-Token` égal au `api_token` configuré dans les Réglages de la plateforme.
        """
        clean_slug = slug.strip().lower()
        with get_connection(runtime.active_db_url) as conn:
            tenant_row = conn.execute(
                "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
                (clean_slug,),
            ).fetchone()
            if tenant_row is None:
                raise CollectorError(f"Plateforme introuvable : {slug}", status_code=404)
            tenant_id = str(tenant_row["id"])
            s_row = _ensure_settings_row(conn, tenant_id)

        configured_token = str(
            json.loads(s_row.get("data_source_config_json") or "{}").get("api_token") or ""
        ).strip()
        webhook_token_ok = bool(
            configured_token
            and x_webhook_token
            and hmac.compare_digest(x_webhook_token.strip(), configured_token)
        )
        if not webhook_token_ok:
            if authorization or cookie_token:
                runtime.authorize_workspace(clean_slug, authorization, cookie_token)
            else:
                raise AuthError(
                    "Authentification webhook invalide (JWT ou X-Webhook-Token requis).",
                    status_code=401,
                )

        try:
            raw_body = await request.json()
        except Exception as exc:
            raise CollectorError("Corps JSON invalide.", status_code=400) from exc

        if isinstance(raw_body, dict) and isinstance(raw_body.get("events"), list):
            raw_events = raw_body["events"]
        elif isinstance(raw_body, dict):
            raw_events = [raw_body]
        else:
            raise CollectorError("Format attendu : objet événement ou {'events': [...]}.", status_code=400)

        if not raw_events or len(raw_events) > 500:
            raise CollectorError("Envoyez entre 1 et 500 événements par appel.", status_code=400)

        parsed_events = [WebhookPlayerEvent.model_validate(item) for item in raw_events]
        now_iso = datetime.now(timezone.utc).isoformat()
        ingested_events = 0
        profiles_upserted = 0

        with get_connection(runtime.active_db_url) as conn:
            for ev in parsed_events:
                event_id = f"evt_{uuid.uuid4().hex[:12]}"
                event_ts = (ev.event_at_utc or now_iso).strip()
                conn.execute(
                    """
                    INSERT INTO player_events (
                        id, tenant_id, player_ref, event_type, vertical, amount_usd,
                        payment_method, event_status, metadata_json, event_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event_id,
                        tenant_id,
                        ev.player_ref.strip(),
                        ev.event_type.strip().lower(),
                        ev.vertical.strip().lower(),
                        float(ev.amount_usd),
                        ev.payment_method,
                        ev.event_status.strip().lower(),
                        json.dumps(ev.metadata, ensure_ascii=False),
                        event_ts,
                    ),
                )
                ingested_events += 1

                is_bet = ev.event_type.strip().lower() in {"bet_placed", "bet", "wager"}
                is_failed = ev.event_status.strip().lower() == "failed" or ev.event_type.strip().lower() == "payment_failed"
                stake_inc = float(ev.amount_usd) if is_bet else 0.0
                bet_inc = 1.0 if is_bet else 0.0
                fail_inc = 1 if is_failed else 0

                existing_profile = conn.execute(
                    """
                    SELECT id, bets_placed_total, total_stake_usd, payment_failures,
                           favourite_sport, payment_method, responsible_gambling_flag
                    FROM player_profiles
                    WHERE tenant_id = ? AND player_ref = ?
                    """,
                    (tenant_id, ev.player_ref.strip()),
                ).fetchone()

                if existing_profile is None:
                    profile_id = f"prf_{uuid.uuid4().hex[:12]}"
                    conn.execute(
                        """
                        INSERT INTO player_profiles (
                            id, tenant_id, player_ref, favourite_sport,
                            responsible_gambling_flag, bets_placed_total,
                            avg_bet_usd, total_stake_usd, payment_method,
                            payment_failures, days_since_last_activity, synced_at_utc
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?)
                        """,
                        (
                            profile_id,
                            tenant_id,
                            ev.player_ref.strip(),
                            ev.favourite_sport,
                            int(ev.responsible_gambling_flag or 0),
                            bet_inc,
                            stake_inc if is_bet else 0.0,
                            stake_inc,
                            ev.payment_method,
                            fail_inc,
                            now_iso,
                        ),
                    )
                else:
                    new_bets = float(existing_profile["bets_placed_total"] or 0.0) + bet_inc
                    new_stake = float(existing_profile["total_stake_usd"] or 0.0) + stake_inc
                    new_avg = (new_stake / new_bets) if new_bets > 0 else 0.0
                    new_failures = int(existing_profile["payment_failures"] or 0) + fail_inc
                    new_sport = ev.favourite_sport if ev.favourite_sport is not None else existing_profile["favourite_sport"]
                    new_pay = ev.payment_method if ev.payment_method is not None else existing_profile["payment_method"]
                    new_rg = (
                        int(ev.responsible_gambling_flag)
                        if ev.responsible_gambling_flag is not None
                        else int(existing_profile["responsible_gambling_flag"] or 0)
                    )
                    conn.execute(
                        """
                        UPDATE player_profiles
                        SET favourite_sport = ?,
                            payment_method = ?,
                            responsible_gambling_flag = ?,
                            bets_placed_total = ?,
                            avg_bet_usd = ?,
                            total_stake_usd = ?,
                            payment_failures = ?,
                            days_since_last_activity = 0.0,
                            synced_at_utc = ?
                        WHERE id = ?
                        """,
                        (
                            new_sport,
                            new_pay,
                            new_rg,
                            new_bets,
                            round(new_avg, 2),
                            round(new_stake, 2),
                            new_failures,
                            now_iso,
                            existing_profile["id"],
                        ),
                    )
                profiles_upserted += 1
            conn.commit()

        return {
            "status": "ingested",
            "tenant_slug": clean_slug,
            "ingested_events": ingested_events,
            "profiles_upserted": profiles_upserted,
        }

    @router.get("/api/v1/workspace/{slug}/plan")
    def get_workspace_plan(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        return get_active_plan_summary(runtime.active_db_url, clean_slug)

    @router.post("/api/v1/workspace/{slug}/plan")
    def create_workspace_plan(
        slug: str,
        payload: CampaignPlanCreatePayload,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        return create_campaign_plan(
            runtime.active_db_url,
            clean_slug,
            connected_user.id,
            general_objective=payload.general_objective,
            specific_objectives=payload.specific_objectives,
            goal_target=payload.goal_target,
            duration_days=payload.duration_days,
            schedule_frequency=payload.schedule_frequency,
            schedule_day=payload.schedule_day,
            schedule_time=payload.schedule_time,
            recipient_emails=payload.recipient_emails,
        )

    @router.post("/api/v1/workspace/{slug}/plan/evaluate")
    def evaluate_workspace_plan(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        evaluated = evaluate_due_campaign_plans(
            runtime.active_db_url,
            settings=runtime.settings,
            tenant_slug_filter=clean_slug,
            force=True,
            send_emails=True,
            exports_root=runtime.exports_dir_override,
        )
        plan_summary = get_active_plan_summary(runtime.active_db_url, clean_slug)
        return {"evaluated": evaluated, "summary": plan_summary, "plan_summary": plan_summary}

    @router.post("/api/v1/workspace/{slug}/notifications/{notification_id}/read")
    def read_workspace_notification(
        slug: str,
        notification_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        return mark_notification_read(runtime.active_db_url, clean_slug, notification_id)

    return router
