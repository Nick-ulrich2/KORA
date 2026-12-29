"""Service de gestion des plans d'objectifs, du suivi des campagnes et des bilans de période."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from app.core.config import Settings, get_settings
from app.db.database import get_connection
from app.services.collector_service import CollectorError
from app.services.email_service import send_plain_notification_email
from app.services.strategy_service import list_tenant_campaigns

logger = logging.getLogger(__name__)
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fmt_date_fr(raw: str | None) -> str:
    dt = _parse_iso_dt(raw)
    if dt is None:
        return str(raw or "")
    return dt.strftime("%d/%m/%Y")


def _resolve_tenant(conn, tenant_slug: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
        (tenant_slug.strip().lower(),),
    ).fetchone()
    if row is None:
        raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
    return dict(row)


def _capture_player_snapshot(conn, tenant_id: str) -> dict[str, Any]:
    """Capture un état chiffré des données joueurs pour comparer le début et la fin du plan."""
    p_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total_players,
            SUM(CASE WHEN days_since_last_activity <= 30 THEN 1 ELSE 0 END) AS active_30d,
            SUM(CASE WHEN days_since_last_activity > 60 THEN 1 ELSE 0 END) AS inactive_60d,
            COALESCE(SUM(COALESCE(total_stake_usd, 0)), 0) AS total_stake_usd,
            COALESCE(AVG(COALESCE(avg_bet_usd, 0)), 0) AS avg_bet_usd,
            MAX(synced_at_utc) AS last_profile_sync
        FROM player_profiles
        WHERE tenant_id = ?
        """,
        (tenant_id,),
    ).fetchone()
    e_row = conn.execute(
        """
        SELECT COUNT(*) AS events_count, MAX(event_at_utc) AS last_event_at
        FROM player_events
        WHERE tenant_id = ?
        """,
        (tenant_id,),
    ).fetchone()

    total_players = int((p_row["total_players"] if p_row else 0) or 0)
    active_30d = int((p_row["active_30d"] if p_row else 0) or 0)
    inactive_60d = int((p_row["inactive_60d"] if p_row else 0) or 0)
    total_stake_usd = round(float((p_row["total_stake_usd"] if p_row else 0.0) or 0.0), 2)
    avg_bet_usd = round(float((p_row["avg_bet_usd"] if p_row else 0.0) or 0.0), 2)
    last_profile_sync = str((p_row["last_profile_sync"] if p_row else "") or "")
    events_count = int((e_row["events_count"] if e_row else 0) or 0)
    last_event_at = str((e_row["last_event_at"] if e_row else "") or "")

    return {
        "captured_at_utc": _utc_now_iso(),
        "total_players": total_players,
        "active_30d": active_30d,
        "inactive_60d": inactive_60d,
        "total_stake_usd": total_stake_usd,
        "avg_bet_usd": avg_bet_usd,
        "last_profile_sync": last_profile_sync,
        "events_count": events_count,
        "last_event_at": last_event_at,
    }


def _was_data_refreshed(baseline: dict[str, Any], current: dict[str, Any]) -> bool:
    """Retourne True uniquement si des données joueurs plus récentes sont entrées en base."""
    if not baseline:
        return False
    if int(current.get("events_count") or 0) > int(baseline.get("events_count") or 0):
        return True
    if int(current.get("total_players") or 0) != int(baseline.get("total_players") or 0):
        return True
    base_sync = str(baseline.get("last_profile_sync") or "")
    curr_sync = str(current.get("last_profile_sync") or "")
    if curr_sync and curr_sync != base_sync:
        return True
    base_evt = str(baseline.get("last_event_at") or "")
    curr_evt = str(current.get("last_event_at") or "")
    if curr_evt and curr_evt != base_evt:
        return True
    return False


def _serialize_plan_row(row: Any, counts: dict[str, int] | None = None) -> dict[str, Any]:
    d = dict(row)
    baseline = json.loads(d.get("baseline_snapshot_json") or "{}")
    return {
        "id": d["id"],
        "general_objective": d["general_objective"],
        "specific_objectives": d["specific_objectives"],
        "goal_target": d["goal_target"],
        "duration_days": int(d["duration_days"] or 30),
        "schedule_frequency": d["schedule_frequency"],
        "schedule_day": d["schedule_day"],
        "schedule_time": d["schedule_time"],
        "started_at_utc": d["started_at_utc"],
        "ends_at_utc": d["ends_at_utc"],
        "baseline_snapshot": baseline,
        "status": d["status"],
        "final_report_text": d.get("final_report_text"),
        "final_report_status": d.get("final_report_status"),
        "final_report_generated_at_utc": d.get("final_report_generated_at_utc"),
        "admin_notified_at_utc": d.get("admin_notified_at_utc"),
        "created_at_utc": d["created_at_utc"],
        "campaign_counts": counts or {"proposed": 0, "launched": 0, "not_launched": 0},
    }


def _count_feedback_for_plan(conn, tenant_id: str, started_at_utc: str) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT c.id, COALESCE(f.launch_status, 'proposed') AS launch_status
        FROM campaigns c
        LEFT JOIN campaign_feedback f ON f.campaign_id = c.id
        WHERE c.tenant_id = ? AND c.created_at_utc >= ?
        """,
        (tenant_id, started_at_utc),
    ).fetchall()
    counts = {"proposed": 0, "launched": 0, "not_launched": 0}
    for r in rows:
        st = str(r["launch_status"] or "proposed")
        if st not in counts:
            st = "proposed"
        counts[st] += 1
    return counts


def create_campaign_plan(
    db_target: str | Path,
    tenant_slug: str,
    user_id: str | None,
    *,
    general_objective: str,
    specific_objectives: str,
    goal_target: str,
    duration_days: int = 30,
    schedule_frequency: Literal["daily", "weekly", "monthly"] = "weekly",
    schedule_day: str = "Vendredi",
    schedule_time: str = "14:00",
    recipient_emails: list[str] | None = None,
) -> dict[str, Any]:
    """Crée et active un plan d'objectifs puis synchronise la planification de l'agent."""
    gen_obj = (general_objective or "").strip()
    spec_obj = (specific_objectives or "").strip()
    goal = (goal_target or "").strip()
    clean_time = (schedule_time or "14:00").strip()
    clean_day = (schedule_day or "Vendredi").strip()
    days = int(duration_days)

    if len(gen_obj) < 3:
        raise CollectorError("Veuillez préciser l'objectif général de la campagne.", status_code=422)
    if len(spec_obj) < 3:
        raise CollectorError("Veuillez préciser les objectifs spécifiques.", status_code=422)
    if len(goal) < 2:
        raise CollectorError("Veuillez indiquer le but attendu.", status_code=422)
    if days < 1 or days > 365:
        raise CollectorError("La durée doit être comprise entre 1 et 365 jours.", status_code=422)
    if not _TIME_RE.match(clean_time):
        raise CollectorError("L'heure doit suivre le format HH:MM (ex. 14:00).", status_code=422)

    now_dt = _utc_now()
    started_at = now_dt.isoformat()
    ends_at = (now_dt + timedelta(days=days)).isoformat()
    plan_id = f"plan_{uuid.uuid4().hex[:12]}"

    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        tenant_id = tenant["id"]

        conn.execute(
            """
            UPDATE campaign_plans
            SET status = 'archived', updated_at_utc = ?
            WHERE tenant_id = ? AND status IN ('active', 'due_notified')
            """,
            (started_at, tenant_id),
        )

        baseline = _capture_player_snapshot(conn, tenant_id)
        conn.execute(
            """
            INSERT INTO campaign_plans (
                id, tenant_id, general_objective, specific_objectives, goal_target,
                duration_days, schedule_frequency, schedule_day, schedule_time,
                started_at_utc, ends_at_utc, baseline_snapshot_json,
                status, created_by_user_id, created_at_utc, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
            """,
            (
                plan_id,
                tenant_id,
                gen_obj,
                spec_obj,
                goal,
                days,
                schedule_frequency,
                clean_day,
                clean_time,
                started_at,
                ends_at,
                json.dumps(baseline, ensure_ascii=False),
                user_id,
                started_at,
                started_at,
            ),
        )

        conn.execute(
            """
            INSERT INTO tenant_settings (
                tenant_id, autonomous_enabled, schedule_frequency, schedule_day, schedule_time, updated_at_utc
            ) VALUES (?, 1, ?, ?, ?, ?)
            ON CONFLICT (tenant_id) DO UPDATE SET
                autonomous_enabled = 1,
                schedule_frequency = excluded.schedule_frequency,
                schedule_day = excluded.schedule_day,
                schedule_time = excluded.schedule_time,
                updated_at_utc = excluded.updated_at_utc
            """,
            (tenant_id, schedule_frequency, clean_day, clean_time, started_at),
        )

        if recipient_emails:
            for raw_email in recipient_emails:
                clean_email = (raw_email or "").strip().lower()
                if not _EMAIL_RE.match(clean_email):
                    continue
                dup = conn.execute(
                    """
                    SELECT id FROM email_schedules
                    WHERE tenant_id = ? AND LOWER(recipient_email) = ? AND is_active = 1
                    """,
                    (tenant_id, clean_email),
                ).fetchone()
                if dup is None:
                    conn.execute(
                        """
                        INSERT INTO email_schedules (
                            id, tenant_id, recipient_email, frequency, include_pdf,
                            include_sms, include_excel, is_active, created_at_utc
                        ) VALUES (?, ?, ?, ?, 0, 1, 1, 1, ?)
                        """,
                        (f"eml_{uuid.uuid4().hex[:12]}", tenant_id, clean_email, schedule_frequency, started_at),
                    )
        conn.commit()

        row = conn.execute("SELECT * FROM campaign_plans WHERE id = ?", (plan_id,)).fetchone()
        counts = _count_feedback_for_plan(conn, tenant_id, started_at)
        return _serialize_plan_row(row, counts)


def record_campaign_feedback(
    db_target: str | Path,
    tenant_slug: str,
    campaign_id: str,
    user_id: str | None,
    *,
    launch_status: Literal["launched", "not_launched"],
    not_launched_reason: str = "",
) -> dict[str, Any]:
    """Enregistre si une campagne a été lancée ou pourquoi le marketeur ne l'a pas diffusée."""
    reason = (not_launched_reason or "").strip()
    if launch_status == "not_launched" and len(reason) < 3:
        raise CollectorError(
            "Merci d'expliquer brièvement pourquoi cette campagne n'a pas été lancée (3 caractères minimum).",
            status_code=422,
        )
    now_iso = _utc_now_iso()

    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        cmp_row = conn.execute(
            "SELECT id FROM campaigns WHERE id = ? AND tenant_id = ?",
            (campaign_id, tenant["id"]),
        ).fetchone()
        if cmp_row is None:
            raise CollectorError(f"Campagne introuvable : {campaign_id}", status_code=404)

        active_plan = conn.execute(
            """
            SELECT id FROM campaign_plans
            WHERE tenant_id = ? AND status IN ('active', 'due_notified')
            ORDER BY created_at_utc DESC LIMIT 1
            """,
            (tenant["id"],),
        ).fetchone()
        plan_id = active_plan["id"] if active_plan else None
        stored_reason = reason if launch_status == "not_launched" else None

        conn.execute(
            """
            INSERT INTO campaign_feedback (
                campaign_id, tenant_id, plan_id, launch_status,
                not_launched_reason, updated_by_user_id, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (campaign_id) DO UPDATE SET
                plan_id = excluded.plan_id,
                launch_status = excluded.launch_status,
                not_launched_reason = excluded.not_launched_reason,
                updated_by_user_id = excluded.updated_by_user_id,
                updated_at_utc = excluded.updated_at_utc
            """,
            (campaign_id, tenant["id"], plan_id, launch_status, stored_reason, user_id, now_iso),
        )
        conn.commit()

    return {
        "campaign_id": campaign_id,
        "tenant_slug": tenant["slug"],
        "plan_id": plan_id,
        "launch_status": launch_status,
        "not_launched_reason": stored_reason,
        "updated_at_utc": now_iso,
    }


def list_campaigns_with_feedback(
    db_target: str | Path,
    tenant_slug: str,
    limit: int = 50,
) -> dict[str, Any]:
    """Liste toutes les campagnes proposées avec leur statut de lancement et leurs liens."""
    base_data = list_tenant_campaigns(db_target, tenant_slug, limit=limit)
    clean_slug = base_data["tenant_slug"]
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, clean_slug)
        fb_rows = conn.execute(
            """
            SELECT campaign_id, launch_status, not_launched_reason, updated_at_utc
            FROM campaign_feedback
            WHERE tenant_id = ?
            """,
            (tenant["id"],),
        ).fetchall()
    fb_map = {str(r["campaign_id"]): dict(r) for r in fb_rows}

    counts = {"proposed": 0, "launched": 0, "not_launched": 0}
    enriched = []
    for item in base_data.get("campaigns") or []:
        cid = str(item["campaign_id"])
        fb = fb_map.get(cid)
        launch_status = str(fb["launch_status"]) if fb else "proposed"
        if launch_status not in counts:
            launch_status = "proposed"
        counts[launch_status] += 1
        base_url = f"/api/v1/workspace/{clean_slug}/campaigns/{cid}"
        enriched.append(
            {
                **item,
                "launch_status": launch_status,
                "not_launched_reason": fb["not_launched_reason"] if fb else None,
                "feedback_updated_at_utc": fb["updated_at_utc"] if fb else None,
                "poster_url": f"{base_url}/poster",
                "pdf_url": f"{base_url}/pdf",
                "excel_url": f"{base_url}/excel",
                "pack_zip_url": f"{base_url}/pack.zip",
            }
        )

    return {
        "tenant_slug": clean_slug,
        "brand_name": base_data["brand_name"],
        "counts": counts,
        "campaigns": enriched,
    }


def get_active_plan_summary(db_target: str | Path, tenant_slug: str) -> dict[str, Any]:
    """Renvoie le plan actif, l'historique récent, les notifications et les derniers motifs."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        tenant_id = tenant["id"]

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
        "tenant_slug": tenant["slug"],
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


def mark_notification_read(
    db_target: str | Path,
    tenant_slug: str,
    notification_id: str,
) -> dict[str, Any]:
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        res = conn.execute(
            "UPDATE tenant_notifications SET is_read = 1 WHERE id = ? AND tenant_id = ?",
            (notification_id, tenant["id"]),
        )
        conn.commit()
    if res.rowcount == 0:
        raise CollectorError(f"Notification introuvable : {notification_id}", status_code=404)
    return {"status": "read", "notification_id": notification_id}


def get_active_plan_prompt_context(db_target: str | Path, tenant_id: str) -> str:
    """Construit le contexte injecté dans Gemini (objectifs actifs + motifs de refus récents)."""
    lines: list[str] = []
    try:
        with get_connection(db_target) as conn:
            plan = conn.execute(
                """
                SELECT general_objective, specific_objectives, goal_target, ends_at_utc
                FROM campaign_plans
                WHERE tenant_id = ? AND status IN ('active', 'due_notified')
                ORDER BY created_at_utc DESC LIMIT 1
                """,
                (tenant_id,),
            ).fetchone()
            if plan is not None:
                lines.append("Objectifs marketing fixés pour la période en cours :")
                lines.append(f"- Objectif général : {plan['general_objective']}")
                lines.append(f"- Objectifs spécifiques : {plan['specific_objectives']}")
                lines.append(f"- But attendu : {plan['goal_target']}")
                lines.append(f"- Date d'échéance : {_fmt_date_fr(plan['ends_at_utc'])}")

            reasons = conn.execute(
                """
                SELECT not_launched_reason
                FROM campaign_feedback
                WHERE tenant_id = ? AND launch_status = 'not_launched' AND not_launched_reason IS NOT NULL
                ORDER BY updated_at_utc DESC LIMIT 5
                """,
                (tenant_id,),
            ).fetchall()
            if reasons:
                lines.append("Retours récents du marketeur sur des campagnes non lancées (à corriger) :")
                for r in reasons:
                    lines.append(f"- {r['not_launched_reason']}")
    except Exception:
        logger.debug("Lecture du contexte de plan ignorée", exc_info=True)
    return "\n".join(lines)


def _compose_report(
    plan: dict[str, Any],
    counts: dict[str, int],
    baseline: dict[str, Any],
    current: dict[str, Any],
    data_refreshed: bool,
) -> tuple[str, str]:
    launched = int(counts.get("launched") or 0)
    proposed = launched + int(counts.get("proposed") or 0) + int(counts.get("not_launched") or 0)
    start_fr = _fmt_date_fr(plan.get("started_at_utc"))
    goal_target = str(plan.get("goal_target") or "").strip()

    if launched == 0:
        return (
            "no_launched_campaigns",
            f"Le bilan final ne peut pas encore être rédigé car aucune campagne n'a été marquée comme lancée depuis le {start_fr} "
            f"(sur {proposed} propositions). Dès qu'une campagne est diffusée, cliquez sur « J'ai lancé cette campagne » dans l'onglet Campagnes.",
        )

    if not data_refreshed:
        return (
            "data_not_updated",
            f"Le bilan final ne peut pas être rédigé pour l'instant car les données joueurs n'ont pas été actualisées depuis le {start_fr}. "
            f"Importez un fichier CSV récent ou synchronisez votre API dans Réglages pour que Kora puisse comparer les résultats réels des {launched} campagnes lancées.",
        )

    diff_active = int(current["active_30d"]) - int(baseline.get("active_30d") or 0)
    diff_inactive = int(current["inactive_60d"]) - int(baseline.get("inactive_60d") or 0)
    diff_stake = round(float(current["total_stake_usd"]) - float(baseline.get("total_stake_usd") or 0.0), 2)
    active_sign = f"+{diff_active}" if diff_active >= 0 else str(diff_active)
    inactive_sign = f"+{diff_inactive}" if diff_inactive >= 0 else str(diff_inactive)
    stake_sign = f"+{diff_stake:.2f}" if diff_stake >= 0 else f"{diff_stake:.2f}"

    return (
        "ready",
        f"Sur la période commencée le {start_fr}, vous avez lancé {launched} campagne(s) sur {proposed} proposée(s) "
        f"pour atteindre le but suivant : {goal_target}. "
        f"Entre le début et la fin de la période, les joueurs actifs sur 30 jours ont évolué de {active_sign} "
        f"(total actuel : {current['active_30d']}), les inactifs de {inactive_sign} "
        f"et le volume cumulé des mises de {stake_sign} USD.",
    )


def evaluate_due_campaign_plans(
    db_target: str | Path,
    settings: Settings | None = None,
    *,
    now_utc: datetime | None = None,
    tenant_slug_filter: str | None = None,
    force: bool = False,
    send_emails: bool = True,
    exports_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Évalue les plans arrivés à échéance, crée les notifications et envoie les e-mails."""
    cfg = settings or get_settings()
    current_dt = now_utc or _utc_now()
    if current_dt.tzinfo is None:
        current_dt = current_dt.replace(tzinfo=timezone.utc)
    now_iso = current_dt.isoformat()
    results: list[dict[str, Any]] = []

    with get_connection(db_target) as conn:
        if tenant_slug_filter:
            rows = conn.execute(
                """
                SELECT p.*, t.slug AS tenant_slug, t.name AS tenant_name
                FROM campaign_plans p
                JOIN tenants t ON t.id = p.tenant_id
                WHERE t.slug = ? AND p.status IN ('active', 'due_notified')
                ORDER BY p.created_at_utc DESC
                """,
                (tenant_slug_filter.strip().lower(),),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT p.*, t.slug AS tenant_slug, t.name AS tenant_name
                FROM campaign_plans p
                JOIN tenants t ON t.id = p.tenant_id
                WHERE p.status = 'active'
                ORDER BY p.ends_at_utc ASC
                """
            ).fetchall()

        admin_rows = conn.execute(
            "SELECT DISTINCT email FROM users WHERE role = 'group_admin' AND is_active = 1"
        ).fetchall()
        admin_emails = [str(r["email"]).strip() for r in admin_rows if r["email"]]

        for raw in rows:
            plan = dict(raw)
            ends_dt = _parse_iso_dt(plan.get("ends_at_utc"))
            if not force and (ends_dt is None or ends_dt > current_dt):
                continue

            tenant_id = str(plan["tenant_id"])
            tenant_slug = str(plan["tenant_slug"])
            tenant_name = str(plan["tenant_name"])
            baseline = json.loads(plan.get("baseline_snapshot_json") or "{}")
            current_snap = _capture_player_snapshot(conn, tenant_id)
            data_refreshed = _was_data_refreshed(baseline, current_snap)
            counts = _count_feedback_for_plan(conn, tenant_id, str(plan["started_at_utc"]))

            report_status, report_text = _compose_report(
                plan=plan,
                counts=counts,
                baseline=baseline,
                current=current_snap,
                data_refreshed=data_refreshed,
            )

            was_already_notified = bool(plan.get("admin_notified_at_utc"))
            admin_notified_at = str(plan.get("admin_notified_at_utc") or now_iso)
            conn.execute(
                """
                UPDATE campaign_plans
                SET status = 'due_notified',
                    final_report_text = ?,
                    final_report_status = ?,
                    final_report_generated_at_utc = ?,
                    admin_notified_at_utc = ?,
                    updated_at_utc = ?
                WHERE id = ?
                """,
                (report_text, report_status, now_iso, admin_notified_at, now_iso, plan["id"]),
            )

            conn.execute(
                """
                INSERT INTO tenant_notifications (id, tenant_id, kind, title, message, plan_id, is_read, created_at_utc)
                VALUES (?, ?, 'plan_report', ?, ?, ?, 0, ?)
                """,
                (
                    f"ntf_{uuid.uuid4().hex[:12]}",
                    tenant_id,
                    f"Bilan de la campagne — {tenant_name}",
                    report_text,
                    plan["id"],
                    now_iso,
                ),
            )

            admin_msg = (
                f"La période fixée pour « {plan['general_objective']} » est arrivée à échéance le {_fmt_date_fr(plan['ends_at_utc'])}. "
                "L'envoi automatique continue sur la même cadence, et vous pouvez définir de nouveaux objectifs quand vous le souhaitez."
            )
            if not was_already_notified:
                conn.execute(
                    """
                    INSERT INTO tenant_notifications (id, tenant_id, kind, title, message, plan_id, is_read, created_at_utc)
                    VALUES (?, ?, 'plan_due_admin', ?, ?, ?, 0, ?)
                    """,
                    (
                        f"ntf_{uuid.uuid4().hex[:12]}",
                        tenant_id,
                        f"Échéance atteinte — {tenant_name}",
                        admin_msg,
                        plan["id"],
                        now_iso,
                    ),
                )

            rec_rows = conn.execute(
                "SELECT recipient_email FROM email_schedules WHERE tenant_id = ? AND is_active = 1",
                (tenant_id,),
            ).fetchall()
            recipient_emails = [str(r["recipient_email"]).strip() for r in rec_rows if r["recipient_email"]]
            conn.commit()

            if send_emails:
                for mail in recipient_emails:
                    try:
                        send_plain_notification_email(
                            tenant_slug=tenant_slug,
                            recipient_email=mail,
                            subject=f"Bilan de période — {tenant_name}",
                            body_text=f"Bonjour,\n\n{report_text}\n",
                            cfg=cfg,
                            exports_root=exports_root,
                        )
                    except Exception:
                        logger.warning("Envoi e-mail bilan impossible vers %s", mail, exc_info=True)

                if not was_already_notified:
                    for admin_mail in admin_emails:
                        try:
                            send_plain_notification_email(
                                tenant_slug=tenant_slug,
                                recipient_email=admin_mail,
                                subject=f"Échéance atteinte — {tenant_name}",
                                body_text=f"Bonjour,\n\n{admin_msg}\n\nÉtat du bilan :\n{report_text}\n",
                                cfg=cfg,
                                exports_root=exports_root,
                            )
                        except Exception:
                            logger.warning("Envoi e-mail alerte admin impossible vers %s", admin_mail, exc_info=True)

            results.append(
                {
                    "plan_id": plan["id"],
                    "tenant_slug": tenant_slug,
                    "final_report_status": report_status,
                    "final_report_text": report_text,
                    "data_refreshed": data_refreshed,
                    "counts": counts,
                    "admin_notified": not was_already_notified,
                }
            )

    return results


def get_cached_ready_campaign(
    db_target: str | Path,
    tenant_slug: str,
    exports_root: Path | None = None,
    max_age_hours: int = 24,
) -> dict[str, Any] | None:
    """Retourne la dernière campagne prête en cache si ses fichiers PNG/Excel existent sur disque."""
    from app.services.strategy_service import get_campaign_export_path

    clean_slug = tenant_slug.strip().lower()
    cutoff_dt = _utc_now() - timedelta(hours=max(1, int(max_age_hours)))

    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id, slug FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            return None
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
            LIMIT 5
            """,
            (tenant["id"],),
        ).fetchall()

    for r in rows:
        created_dt = _parse_iso_dt(r["created_at_utc"])
        if created_dt is not None and created_dt < cutoff_dt:
            continue
        cid = str(r["id"])
        try:
            poster_path = get_campaign_export_path(db_target, clean_slug, cid, kind="poster")
            excel_path = get_campaign_export_path(db_target, clean_slug, cid, kind="excel")
        except CollectorError:
            continue
        if not (poster_path.exists() and excel_path.exists()):
            continue

        blob = json.loads(r["brief_json"] or "{}")
        base_url = f"/api/v1/workspace/{clean_slug}/campaigns/{cid}"
        deliverables = {
            "campaign_id": cid,
            "title": r["title"],
            "target_segment": r["target_segment"],
            "sms_text": r["sms_text"] or "",
            "model_used": r["model_used"] or "",
            "exported_targets_count": int(blob.get("exported_targets_count") or 0),
            "poster_url": f"{base_url}/poster",
            "pdf_url": f"{base_url}/pdf",
            "excel_url": f"{base_url}/excel",
            "pack_zip_url": f"{base_url}/pack.zip",
            "created_at_utc": r["created_at_utc"],
        }
        campaign_item = {
            **deliverables,
            "launch_status": str(r["launch_status"] or "proposed"),
            "not_launched_reason": r["not_launched_reason"],
            "feedback_updated_at_utc": r["feedback_updated_at_utc"],
        }
        return {
            "cached": True,
            "campaign_id": cid,
            "deliverables": deliverables,
            "campaign_item": campaign_item,
            "qa_score": None,
        }
    return None


def prewarm_cached_campaign_if_needed(
    db_target: str | Path,
    tenant_slug: str,
    settings: Settings | None = None,
    models_dir: Path | None = None,
    exports_root: Path | None = None,
    scraper_override=None,
    dataset_path_override: Path | None = None,
    strategy_generator_override=None,
) -> dict[str, Any]:
    """Prépare en tâche de fond une campagne en cache sur le match phare si aucune n'est prête."""
    from app.agent.contracts import AgentRunRequest
    from app.agent.supervisor import run_autonomous_agent_cycle

    clean_slug = tenant_slug.strip().lower()
    existing = get_cached_ready_campaign(
        db_target,
        clean_slug,
        exports_root=exports_root,
        max_age_hours=12,
    )
    if existing is not None:
        return {"status": "cache_hit", "campaign_id": existing["campaign_id"]}

    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            return {"status": "tenant_missing"}
        has_model = (
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM model_registry WHERE tenant_id = ? AND is_production = 1",
                (tenant["id"],),
            ).fetchone()["cnt"]
            > 0
        )
    if not has_model:
        return {"status": "no_model_yet"}

    cfg = settings or get_settings()
    req = AgentRunRequest(
        trigger_source="api",
        language="fr",
        risk_scope="at_risk",
        target_persona="ALL",
        dry_run=True,
        idempotency_key=f"prewarm_{clean_slug}_{_utc_now().strftime('%Y%m%d%H')}",
        max_qa_retries=0,
        refresh_sports=False,
        use_vision_qa=False,
    )
    result = run_autonomous_agent_cycle(
        db_target=db_target,
        tenant_slug=clean_slug,
        req=req,
        settings=cfg,
        scraper_override=scraper_override,
        dataset_path_override=dataset_path_override,
        models_dir_override=models_dir,
        strategy_generator_override=strategy_generator_override,
        exports_root=exports_root,
    )
    return {
        "status": "prewarmed" if result.campaign_id else "failed",
        "campaign_id": result.campaign_id,
        "error": result.error_message,
    }
