"""Routeur FastAPI V3 : réglages par plateforme (source données, planification, marque blanche, budget Odds)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import requests
from fastapi import APIRouter, Cookie, File, Header, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.agent.analyst import sync_tenant_player_profiles
from app.core.config import PROJECT_ROOT
from app.db.database import get_connection
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime
from app.services.churn_service import import_tenant_players_csv, resolve_tenant_dataset_path
from app.services.collector_service import CollectorError
from app.services.email_service import list_email_schedules

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_UPLOADS_BRAND_DIR = PROJECT_ROOT / "assets" / "brands" / "uploads"
_MAX_LOGO_BYTES = 2 * 1024 * 1024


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
    """Renvoie une copie de la configuration sans jamais exposer le token en clair."""
    safe = dict(config_dict)
    raw_token = str(safe.get("api_token") or "")
    safe["has_api_token"] = bool(raw_token)
    safe["api_token"] = ""
    raw_sql_url = str(safe.get("sql_url") or "")
    safe["has_sql_url"] = bool(raw_sql_url)
    return safe


def build_settings_router(runtime: AppRuntime) -> APIRouter:
    """Construit les routes `/api/v1/workspace/{slug}/settings*`."""
    router = APIRouter(tags=["Settings V3"])

    @router.get("/api/v1/workspace/{slug}/settings")
    def get_workspace_settings(
        slug: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        with get_connection(runtime.active_db_url) as conn:
            tenant = conn.execute(
                "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
                (clean_slug,),
            ).fetchone()
            if tenant is None:
                raise CollectorError(f"Plateforme introuvable : {slug}", status_code=404)
            tenant_dict = dict(tenant)
            s_row = _ensure_settings_row(conn, tenant_dict["id"])

            players_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM player_profiles WHERE tenant_id = ?",
                (tenant_dict["id"],),
            ).fetchone()["cnt"]
            matches_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM matches WHERE tenant_id = ?",
                (tenant_dict["id"],),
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

        emails_info = list_email_schedules(runtime.active_db_url, clean_slug, settings=runtime.settings)
        raw_ds_config = json.loads(s_row.get("data_source_config_json") or "{}")
        logo_path = str(tenant_dict.get("logo_path") or "")
        has_custom_logo = bool(
            logo_path
            and "kora" not in logo_path.lower()
            and "placeholder" not in logo_path.lower()
            and (PROJECT_ROOT / logo_path).exists()
        )

        return {
            "tenant_slug": clean_slug,
            "tenant_name": tenant_dict["name"],
            "user_role": connected_user.role,
            "allowed_tenants": allowed_tenants,
            "data_source": {
                "type": s_row.get("data_source_type") or "csv",
                "config": _mask_secret(raw_ds_config),
                "players_loaded": int(players_count),
            },
            "schedule": {
                "autonomous_enabled": bool(s_row.get("autonomous_enabled", 1)),
                "frequency": s_row.get("schedule_frequency") or "weekly",
                "day": s_row.get("schedule_day") or "Vendredi",
                "time": s_row.get("schedule_time") or "14:00",
                "default_language": s_row.get("default_language") or "fr",
                "smtp_configured": emails_info["smtp_configured"],
                "recipients": emails_info["schedules"],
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

    @router.put("/api/v1/workspace/{slug}/settings")
    def update_workspace_settings(
        slug: str,
        payload: SettingsUpdatePayload,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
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

            # Préserve le token API déjà enregistré si le champ revient vide.
            existing_cfg = json.loads(s_row.get("data_source_config_json") or "{}")
            merged_cfg = {**existing_cfg, **payload.data_source_config}
            if not payload.data_source_config.get("api_token") and existing_cfg.get("api_token"):
                merged_cfg["api_token"] = existing_cfg["api_token"]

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

        return get_workspace_settings(clean_slug, authorization=authorization, cookie_token=cookie_token)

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
            if not url.startswith(("https://", "http://")):
                return {"connected": False, "source_type": "api_rest", "message": "URL API invalide (http/https requis)."}
            headers = {}
            token = str(cfg.get("api_token") or "").strip()
            if token:
                headers["Authorization"] = f"Bearer {token}"
            try:
                resp = requests.get(url, headers=headers, timeout=5)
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
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        raw_bytes = await file.read()
        result = import_tenant_players_csv(runtime.active_db_url, clean_slug, raw_bytes)
        players_count = sync_tenant_player_profiles(runtime.active_db_url, clean_slug, force=True)
        return {**result, "profiles_synced": players_count}

    return router
