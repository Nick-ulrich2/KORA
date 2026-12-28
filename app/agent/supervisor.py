"""Supervisor V3 : `Idempotency Lock` + `Fan-Out / Fan-In` + `Critic QA Gate` + `Checkpointing`.

Orchestre la transformation de Kora en agent autonome proactif tout en gardant
le marketeur en `Human-in-the-Loop` (il reçoit le pack complet par e-mail et
reste seul décideur de l'envoi final aux joueurs).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.agent.contracts import (
    AgentRunRequest,
    AgentRunResult,
    AgentStepRecord,
    ChurnIntelReport,
    CreativePackReport,
    CriticQAVerdict,
    SportsScoutReport,
)
from app.agent.workers import (
    VisionAuditFn,
    run_creative_pack_agent,
    run_critic_qa_agent,
    run_data_churn_agent,
    run_delivery_agent,
    run_sports_scout_agent,
)
from app.core.config import Settings, get_settings
from app.db.database import get_connection
from app.services.collector_service import CollectorError

logger = logging.getLogger(__name__)

_RETRY_LAYOUT_ROTATION = (
    "agency_broadcast_wide",
    "agency_banner_crest",
    "agency_clash_square",
    "agency_gameweek_slate",
)
_RETRY_PALETTE_ROTATION = (
    "broadcast_dark",
    "brand_signature",
    "editorial_light",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_idempotency_key(tenant_slug: str, trigger_source: str) -> str:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"{tenant_slug}:{day}:{trigger_source}"


def _resolve_tenant_id(db_target: str | Path, tenant_slug: str) -> str:
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        row = conn.execute(
            "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
    if row is None:
        raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
    return str(row["id"])


def _log_step(
    db_target: str | Path,
    run_id: str,
    agent_name: str,
    status: str,
    duration_ms: float,
    summary: dict[str, Any],
) -> AgentStepRecord:
    now_iso = _utc_now_iso()
    step_id = f"stp_{uuid.uuid4().hex[:12]}"
    with get_connection(db_target) as conn:
        conn.execute(
            """
            INSERT INTO agent_step_logs (id, run_id, agent_name, status, duration_ms, summary_json, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                step_id,
                run_id,
                agent_name,
                status,
                round(duration_ms, 1),
                json.dumps(summary, ensure_ascii=False),
                now_iso,
            ),
        )
        conn.commit()
    return AgentStepRecord(
        agent_name=agent_name,
        status=status,  # type: ignore[arg-type]
        duration_ms=round(duration_ms, 1),
        summary=summary,
        created_at_utc=now_iso,
    )


def _update_run(
    db_target: str | Path,
    run_id: str,
    *,
    status: str | None = None,
    current_stage: str | None = None,
    attempt_count: int | None = None,
    qa_verdict: CriticQAVerdict | None = None,
    campaign_id: str | None = None,
    deliverables: dict[str, Any] | None = None,
    email_result: dict[str, Any] | None = None,
    checkpoint: dict[str, Any] | None = None,
    error_message: str | None = None,
    completed_at_utc: str | None = None,
) -> None:
    sets: list[str] = []
    params: list[Any] = []
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if current_stage is not None:
        sets.append("current_stage = ?")
        params.append(current_stage)
    if attempt_count is not None:
        sets.append("attempt_count = ?")
        params.append(attempt_count)
    if qa_verdict is not None:
        sets.append("qa_score = ?")
        params.append(qa_verdict.score)
        sets.append("qa_passed = ?")
        params.append(1 if qa_verdict.passed else 0)
        sets.append("qa_feedback_json = ?")
        params.append(json.dumps(qa_verdict.model_dump(), ensure_ascii=False))
    if campaign_id is not None:
        sets.append("campaign_id = ?")
        params.append(campaign_id)
    if deliverables is not None:
        sets.append("deliverables_json = ?")
        params.append(json.dumps(deliverables, ensure_ascii=False))
    if email_result is not None:
        sets.append("email_result_json = ?")
        params.append(json.dumps(email_result, ensure_ascii=False))
    if checkpoint is not None:
        sets.append("checkpoint_json = ?")
        params.append(json.dumps(checkpoint, ensure_ascii=False))
    if error_message is not None:
        sets.append("error_message = ?")
        params.append(error_message)
    if completed_at_utc is not None:
        sets.append("completed_at_utc = ?")
        params.append(completed_at_utc)
    if not sets:
        return
    params.append(run_id)
    with get_connection(db_target) as conn:
        conn.execute(f"UPDATE agent_runs SET {', '.join(sets)} WHERE run_id = ?", params)
        conn.commit()


def run_autonomous_agent_cycle(
    db_target: str | Path,
    tenant_slug: str,
    req: AgentRunRequest | None = None,
    *,
    settings: Settings | None = None,
    scraper_override=None,
    dataset_path_override: Path | None = None,
    models_dir_override: Path | None = None,
    strategy_generator_override=None,
    vision_audit_fn: VisionAuditFn | None = None,
    exports_root: Path | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> AgentRunResult:
    """Exécute un cycle complet de l'Agent Autonome Kora V3 pour une plateforme isolée."""
    def _emit(msg: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb(msg)
            except Exception:
                pass

    clean_slug = tenant_slug.strip().lower()
    active_req = req or AgentRunRequest()
    active_settings = settings or get_settings()
    tenant_id = _resolve_tenant_id(db_target, clean_slug)
    idem_key = (active_req.idempotency_key or "").strip() or _default_idempotency_key(
        clean_slug, active_req.trigger_source
    )
    started_at = _utc_now_iso()
    steps: list[AgentStepRecord] = []
    _emit(f"[1/4] Verrou d'idempotence vérifié ({clean_slug} · clé={idem_key})")

    # 1. Trigger & Idempotency Lock (+ reprise checkpoint si échec SMTP précédent).
    resumed = False
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    saved_checkpoint: dict[str, Any] = {}

    with get_connection(db_target) as conn:
        existing = conn.execute(
            "SELECT * FROM agent_runs WHERE idempotency_key = ?",
            (idem_key,),
        ).fetchone()

    if existing is not None:
        ex_dict = dict(existing)
        ex_status = str(ex_dict.get("status") or "")
        if ex_status in {"completed", "dry_run_completed"}:
            return AgentRunResult(
                run_id=str(ex_dict["run_id"]),
                tenant_slug=clean_slug,
                idempotency_key=idem_key,
                trigger_source=str(ex_dict.get("trigger_source") or active_req.trigger_source),
                status="skipped_duplicate",
                resumed_from_checkpoint=False,
                attempt_count=int(ex_dict.get("attempt_count") or 0),
                campaign_id=ex_dict.get("campaign_id"),
                qa_verdict=(
                    CriticQAVerdict.model_validate_json(ex_dict["qa_feedback_json"])
                    if ex_dict.get("qa_feedback_json")
                    else None
                ),
                deliverables=json.loads(ex_dict["deliverables_json"]) if ex_dict.get("deliverables_json") else {},
                email_result=json.loads(ex_dict["email_result_json"]) if ex_dict.get("email_result_json") else None,
                started_at_utc=str(ex_dict["started_at_utc"]),
                completed_at_utc=ex_dict.get("completed_at_utc"),
            )

        # Reprise depuis checkpoint : évite de repayer Gemini / régénérer les fichiers.
        run_id = str(ex_dict["run_id"])
        started_at = str(ex_dict["started_at_utc"])
        saved_checkpoint = json.loads(ex_dict["checkpoint_json"]) if ex_dict.get("checkpoint_json") else {}
        resumed = bool(saved_checkpoint.get("qa_passed") and saved_checkpoint.get("campaign_id"))
        _update_run(db_target, run_id, status="running", error_message="")
    else:
        with get_connection(db_target) as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, tenant_id, idempotency_key, trigger_source,
                    status, current_stage, attempt_count, started_at_utc
                ) VALUES (?, ?, ?, ?, 'running', 'collect', 0, ?)
                """,
                (run_id, tenant_id, idem_key, active_req.trigger_source, started_at),
            )
            conn.commit()

    attempt_count = int(saved_checkpoint.get("attempt_count") or 0)
    qa_verdict: CriticQAVerdict | None = None
    deliverables: dict[str, Any] = saved_checkpoint.get("deliverables") or {}
    campaign_id: str | None = saved_checkpoint.get("campaign_id")

    try:
        if resumed and campaign_id:
            steps.append(
                _log_step(
                    db_target,
                    run_id,
                    "supervisor_checkpoint_resume",
                    "skipped",
                    0.0,
                    {"campaign_id": campaign_id, "reason": "QA déjà validée — reprise directe à la livraison"},
                )
            )
            if saved_checkpoint.get("qa_verdict"):
                qa_verdict = CriticQAVerdict.model_validate(saved_checkpoint["qa_verdict"])
        else:
            # 2. Fan-Out Collecte en parallèle (Data/Churn + Veille Sportive).
            _update_run(db_target, run_id, current_stage="collect")
            _emit("[2/4] Collecte parallèle en cours (Agent Churn ML + Agent Veille Sportive)...")
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=2) as pool:
                churn_future = pool.submit(
                    run_data_churn_agent,
                    db_target,
                    clean_slug,
                    dataset_path_override,
                    models_dir_override,
                )
                sports_future = pool.submit(
                    run_sports_scout_agent,
                    db_target,
                    clean_slug,
                    active_req.refresh_sports,
                    scraper_override,
                )
                churn_report: ChurnIntelReport = churn_future.result()
                sports_report: SportsScoutReport = sports_future.result()

            collect_ms = (time.perf_counter() - t0) * 1000.0
            steps.append(
                _log_step(
                    db_target,
                    run_id,
                    "data_churn_agent",
                    "completed",
                    collect_ms,
                    {
                        "has_model": churn_report.has_model,
                        "auto_trained": churn_report.auto_trained,
                        "critical_count": churn_report.critical_count,
                        "excluded_rg_count": churn_report.excluded_rg_count,
                        "churn_spike_detected": churn_report.churn_spike_detected,
                    },
                )
            )
            steps.append(
                _log_step(
                    db_target,
                    run_id,
                    "sports_scout_agent",
                    "completed",
                    collect_ms,
                    {
                        "refreshed": sports_report.refreshed,
                        "total_matches": sports_report.total_matches,
                        "live_count": sports_report.live_count,
                        "featured_match": sports_report.featured_match_label,
                    },
                )
            )

            # 3. Boucle Création + Critic QA Gate (bornée à `max_qa_retries` corrections max).
            max_attempts = 1 + active_req.max_qa_retries
            critic_feedback: str | None = None
            pack: CreativePackReport | None = None

            for idx in range(max_attempts):
                attempt_count = idx + 1
                layout_override = _RETRY_LAYOUT_ROTATION[idx % len(_RETRY_LAYOUT_ROTATION)] if idx > 0 else None
                palette_override = _RETRY_PALETTE_ROTATION[idx % len(_RETRY_PALETTE_ROTATION)] if idx > 0 else None

                _update_run(db_target, run_id, current_stage="create", attempt_count=attempt_count)
                _emit(f"[3/4] Création du pack 4 pièces (tentative {attempt_count}/{max_attempts})...")
                tc0 = time.perf_counter()
                pack = run_creative_pack_agent(
                    db_target=db_target,
                    tenant_slug=clean_slug,
                    req=active_req,
                    churn_report=churn_report,
                    sports_report=sports_report,
                    generator_override=strategy_generator_override,
                    exports_root=exports_root,
                    scraper_override=scraper_override,
                    settings=active_settings,
                    poster_layout_override=layout_override,
                    poster_palette_override=palette_override,
                    critic_feedback=critic_feedback,
                )
                steps.append(
                    _log_step(
                        db_target,
                        run_id,
                        "creative_pack_agent",
                        "completed" if idx == 0 else "retried",
                        (time.perf_counter() - tc0) * 1000.0,
                        {
                            "attempt": attempt_count,
                            "campaign_id": pack.campaign_id,
                            "model_used": pack.model_used,
                            "layout_override": layout_override,
                            "palette_override": palette_override,
                        },
                    )
                )

                _update_run(db_target, run_id, current_stage="qa")
                _emit(f"[3/4] Audit qualité Critic QA Gate + Vision (tentative {attempt_count}/{max_attempts})...")
                tq0 = time.perf_counter()
                qa_verdict = run_critic_qa_agent(
                    pack=pack,
                    churn_report=churn_report,
                    sports_report=sports_report,
                    use_vision_qa=active_req.use_vision_qa,
                    settings=active_settings,
                    vision_audit_fn=vision_audit_fn,
                )
                steps.append(
                    _log_step(
                        db_target,
                        run_id,
                        "critic_qa_agent",
                        "completed" if qa_verdict.passed else "failed",
                        (time.perf_counter() - tq0) * 1000.0,
                        {
                            "attempt": attempt_count,
                            "passed": qa_verdict.passed,
                            "score": qa_verdict.score,
                            "vision_used": qa_verdict.vision_used,
                            "issues": qa_verdict.issues,
                        },
                    )
                )

                campaign_id = pack.campaign_id
                deliverables = {
                    "pdf_path": pack.pdf_path,
                    "excel_path": pack.excel_path,
                    "poster_path": pack.poster_path,
                    "sms_text": pack.sms_text,
                    "exported_targets_count": pack.exported_targets_count,
                }
                if qa_verdict.passed:
                    break
                critic_feedback = qa_verdict.correction_instructions

            if qa_verdict is None or not qa_verdict.passed or not campaign_id:
                done_at = _utc_now_iso()
                err_msg = f"QA Gate rejeté après {attempt_count} tentative(s) : {qa_verdict.issues if qa_verdict else 'unknown'}"
                _update_run(
                    db_target,
                    run_id,
                    status="failed_qa",
                    current_stage="qa_rejected",
                    attempt_count=attempt_count,
                    qa_verdict=qa_verdict,
                    campaign_id=campaign_id,
                    deliverables=deliverables,
                    error_message=err_msg,
                    completed_at_utc=done_at,
                )
                return AgentRunResult(
                    run_id=run_id,
                    tenant_slug=clean_slug,
                    idempotency_key=idem_key,
                    trigger_source=active_req.trigger_source,
                    status="failed_qa",
                    resumed_from_checkpoint=resumed,
                    attempt_count=attempt_count,
                    campaign_id=campaign_id,
                    qa_verdict=qa_verdict,
                    deliverables=deliverables,
                    error_message=err_msg,
                    steps=steps,
                    started_at_utc=started_at,
                    completed_at_utc=done_at,
                )

            # Sauvegarde checkpoint avant livraison SMTP (zéro re-génération en cas de panne mail).
            checkpoint_blob = {
                "qa_passed": True,
                "campaign_id": campaign_id,
                "deliverables": deliverables,
                "attempt_count": attempt_count,
                "qa_verdict": qa_verdict.model_dump(),
            }
            _update_run(
                db_target,
                run_id,
                current_stage="deliver",
                attempt_count=attempt_count,
                qa_verdict=qa_verdict,
                campaign_id=campaign_id,
                deliverables=deliverables,
                checkpoint=checkpoint_blob,
            )

        # 4. Livraison e-mail au marketeur (`Human-in-the-Loop`).
        _emit(
            "[4/4] Finalisation en mode dry-run (sans envoi e-mail)..."
            if active_req.dry_run
            else "[4/4] Envoi du pack complet 4 pièces par e-mail au marketeur..."
        )
        td0 = time.perf_counter()
        email_result = run_delivery_agent(
            db_target=db_target,
            tenant_slug=clean_slug,
            campaign_id=campaign_id,
            recipient_email=active_req.recipient_email,
            dry_run=active_req.dry_run,
            settings=active_settings,
            exports_root=exports_root,
        )
        steps.append(
            _log_step(
                db_target,
                run_id,
                "delivery_agent",
                "skipped" if active_req.dry_run else "completed",
                (time.perf_counter() - td0) * 1000.0,
                email_result,
            )
        )

        final_status = "dry_run_completed" if active_req.dry_run else "completed"
        done_at = _utc_now_iso()
        _update_run(
            db_target,
            run_id,
            status=final_status,
            current_stage="done",
            email_result=email_result,
            completed_at_utc=done_at,
        )
        return AgentRunResult(
            run_id=run_id,
            tenant_slug=clean_slug,
            idempotency_key=idem_key,
            trigger_source=active_req.trigger_source,
            status=final_status,
            resumed_from_checkpoint=resumed,
            attempt_count=attempt_count,
            campaign_id=campaign_id,
            qa_verdict=qa_verdict,
            deliverables=deliverables,
            email_result=email_result,
            steps=steps,
            started_at_utc=started_at,
            completed_at_utc=done_at,
        )
    except Exception as exc:
        logger.exception("Échec du cycle agent autonome V3 (%s)", clean_slug)
        _update_run(
            db_target,
            run_id,
            status="failed",
            error_message=str(exc),
        )
        return AgentRunResult(
            run_id=run_id,
            tenant_slug=clean_slug,
            idempotency_key=idem_key,
            trigger_source=active_req.trigger_source,
            status="failed",
            resumed_from_checkpoint=resumed,
            attempt_count=attempt_count,
            campaign_id=campaign_id,
            qa_verdict=qa_verdict,
            deliverables=deliverables,
            error_message=str(exc),
            steps=steps,
            started_at_utc=started_at,
        )


def get_agent_global_status(db_target: str | Path, limit: int = 5) -> dict[str, Any]:
    """Retourne l'état opérationnel global de l'Agent V3 (runs actifs + derniers runs)."""
    with get_connection(db_target) as conn:
        total_row = conn.execute("SELECT COUNT(*) AS cnt FROM agent_runs").fetchone()
        active_rows = conn.execute(
            """
            SELECT r.run_id, t.slug AS tenant_slug, r.status, r.current_stage,
                   r.attempt_count, r.started_at_utc
            FROM agent_runs r
            JOIN tenants t ON t.id = r.tenant_id
            WHERE r.status = 'running'
            ORDER BY r.started_at_utc DESC
            """
        ).fetchall()
        recent_rows = conn.execute(
            """
            SELECT r.run_id, t.slug AS tenant_slug, r.trigger_source, r.status,
                   r.current_stage, r.qa_score, r.qa_passed, r.campaign_id,
                   r.started_at_utc, r.completed_at_utc
            FROM agent_runs r
            JOIN tenants t ON t.id = r.tenant_id
            ORDER BY r.started_at_utc DESC
            LIMIT ?
            """,
            (max(1, min(20, limit)),),
        ).fetchall()

    return {
        "total_runs": int(total_row["cnt"]) if total_row else 0,
        "active_count": len(active_rows),
        "active_runs": [dict(r) for r in active_rows],
        "recent_runs": [
            {**dict(r), "qa_passed": bool(r["qa_passed"])}
            for r in recent_rows
        ],
    }


def list_agent_runs(db_target: str | Path, tenant_slug: str, limit: int = 20) -> dict[str, Any]:
    """Liste les exécutions récentes de l'agent autonome pour une plateforme."""
    tenant_id = _resolve_tenant_id(db_target, tenant_slug)
    with get_connection(db_target) as conn:
        rows = conn.execute(
            """
            SELECT run_id, idempotency_key, trigger_source, status, current_stage,
                   attempt_count, qa_score, qa_passed, campaign_id, error_message,
                   started_at_utc, completed_at_utc
            FROM agent_runs
            WHERE tenant_id = ?
            ORDER BY started_at_utc DESC
            LIMIT ?
            """,
            (tenant_id, max(1, min(100, limit))),
        ).fetchall()
    return {
        "tenant_slug": tenant_slug.strip().lower(),
        "runs": [
            {
                **dict(r),
                "qa_passed": bool(r["qa_passed"]),
            }
            for r in rows
        ],
    }


def get_agent_run_detail(db_target: str | Path, tenant_slug: str, run_id: str) -> dict[str, Any]:
    """Retourne le détail complet + le journal d'étapes d'une exécution autonome."""
    tenant_id = _resolve_tenant_id(db_target, tenant_slug)
    with get_connection(db_target) as conn:
        row = conn.execute(
            "SELECT * FROM agent_runs WHERE run_id = ? AND tenant_id = ?",
            (run_id, tenant_id),
        ).fetchone()
        if row is None:
            raise CollectorError(f"Exécution agent introuvable : {run_id}", status_code=404)
        step_rows = conn.execute(
            """
            SELECT agent_name, status, duration_ms, summary_json, created_at_utc
            FROM agent_step_logs
            WHERE run_id = ?
            ORDER BY created_at_utc ASC
            """,
            (run_id,),
        ).fetchall()
    rec = dict(row)
    return {
        "run_id": rec["run_id"],
        "tenant_slug": tenant_slug.strip().lower(),
        "idempotency_key": rec["idempotency_key"],
        "trigger_source": rec["trigger_source"],
        "status": rec["status"],
        "current_stage": rec["current_stage"],
        "attempt_count": rec["attempt_count"],
        "qa_score": rec["qa_score"],
        "qa_passed": bool(rec["qa_passed"]),
        "qa_verdict": json.loads(rec["qa_feedback_json"]) if rec.get("qa_feedback_json") else None,
        "campaign_id": rec["campaign_id"],
        "deliverables": json.loads(rec["deliverables_json"]) if rec.get("deliverables_json") else {},
        "email_result": json.loads(rec["email_result_json"]) if rec.get("email_result_json") else None,
        "error_message": rec["error_message"],
        "started_at_utc": rec["started_at_utc"],
        "completed_at_utc": rec["completed_at_utc"],
        "steps": [
            {
                "agent_name": sr["agent_name"],
                "status": sr["status"],
                "duration_ms": sr["duration_ms"],
                "summary": json.loads(sr["summary_json"]) if sr["summary_json"] else {},
                "created_at_utc": sr["created_at_utc"],
            }
            for sr in step_rows
        ],
    }


_WEEKDAY_MAP = {
    "lundi": 0, "monday": 0, "mon": 0, "lun": 0,
    "mardi": 1, "tuesday": 1, "tue": 1, "mar": 1,
    "mercredi": 2, "wednesday": 2, "wed": 2, "mer": 2,
    "jeudi": 3, "thursday": 3, "thu": 3, "jeu": 3,
    "vendredi": 4, "friday": 4, "fri": 4, "ven": 4,
    "samedi": 5, "saturday": 5, "sat": 5, "sam": 5,
    "dimanche": 6, "sunday": 6, "sun": 6, "dim": 6,
}


def _is_schedule_due(
    schedule_frequency: str,
    schedule_day: str,
    schedule_time: str,
    now_utc: datetime,
) -> tuple[bool, str]:
    """Vérifie si le créneau planifié dans `tenant_settings` est atteint et renvoie sa clé d'idempotence."""
    freq = (schedule_frequency or "weekly").strip().lower()
    raw_time = (schedule_time or "14:00").strip()
    try:
        hour_str, minute_str = raw_time.split(":", 1)
        target_hour = max(0, min(23, int(hour_str)))
        target_minute = max(0, min(59, int(minute_str)))
    except ValueError:
        target_hour, target_minute = 14, 0

    current_minutes = now_utc.hour * 60 + now_utc.minute
    target_minutes = target_hour * 60 + target_minute
    time_reached = current_minutes >= target_minutes

    if freq == "daily":
        return time_reached, now_utc.strftime("%Y-%m-%d")

    if freq == "monthly":
        period_key = now_utc.strftime("%Y-%m")
        return (now_utc.day == 1 and time_reached), period_key

    # Par défaut : weekly (clé ISO semaine YYYY-Www → zéro envoi en double dans la même semaine).
    iso_year, iso_week, _ = now_utc.isocalendar()
    period_key = f"{iso_year}-W{iso_week:02d}"
    day_clean = (schedule_day or "Vendredi").strip().lower().rstrip(".")
    target_weekday = _WEEKDAY_MAP.get(day_clean, 4)
    return (now_utc.weekday() == target_weekday and time_reached), period_key


def run_autonomous_sweep(
    db_target: str | Path,
    settings: Settings | None = None,
    *,
    dry_run: bool = False,
    language: str | None = None,
    exports_root: Path | None = None,
    respect_schedule: bool = True,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Balaye les plateformes actives en respectant strictement `tenant_settings`."""
    current_utc = now_utc or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)

    try:
        from app.services.plan_service import evaluate_due_campaign_plans

        evaluate_due_campaign_plans(
            db_target,
            settings=settings,
            now_utc=current_utc,
            send_emails=not dry_run,
            exports_root=exports_root,
        )
    except Exception:
        logger.exception("Erreur lors de l'évaluation des plans d'objectifs arrivés à échéance")

    with get_connection(db_target) as conn:
        tenants = conn.execute(
            """
            SELECT
                t.slug,
                ts.autonomous_enabled,
                ts.schedule_frequency,
                ts.schedule_day,
                ts.schedule_time,
                ts.default_language,
                ts.odds_mode
            FROM tenants t
            LEFT JOIN tenant_settings ts ON ts.tenant_id = t.id
            WHERE t.is_active = 1
            ORDER BY t.slug ASC
            """
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in tenants:
        slug = str(row["slug"])
        rec = dict(row)
        autonomous_enabled = True if rec.get("autonomous_enabled") is None else bool(rec["autonomous_enabled"])
        if not autonomous_enabled:
            results.append({"tenant_slug": slug, "status": "skipped_paused"})
            continue

        sched_freq = str(rec.get("schedule_frequency") or "weekly")
        sched_day = str(rec.get("schedule_day") or "Vendredi")
        sched_time = str(rec.get("schedule_time") or "14:00")
        is_due, period_key = _is_schedule_due(sched_freq, sched_day, sched_time, current_utc)
        if respect_schedule and not is_due:
            results.append({"tenant_slug": slug, "status": "skipped_not_due"})
            continue

        effective_lang = language or str(rec.get("default_language") or "fr")
        refresh_sports = str(rec.get("odds_mode") or "eco") == "full"
        idempotency_key = f"{slug}:{period_key}:scheduler"
        try:
            res = run_autonomous_agent_cycle(
                db_target=db_target,
                tenant_slug=slug,
                req=AgentRunRequest(
                    trigger_source="scheduler",
                    language="en" if effective_lang == "en" else "fr",
                    dry_run=dry_run,
                    idempotency_key=idempotency_key,
                    refresh_sports=refresh_sports,
                ),
                settings=settings,
                exports_root=exports_root,
            )
            results.append(res.model_dump())
        except Exception as exc:
            logger.exception("Échec sweep autonome pour %s", slug)
            results.append({"tenant_slug": slug, "status": "failed", "error_message": str(exc)})
    return results
