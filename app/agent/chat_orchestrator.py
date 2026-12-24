"""Orchestrateur conversationnel du chat web Kora V3 (bilingue FR / EN).

Rôle simple :
- Reçoit le message libre du marketeur.
- Comprend s'il veut :
  1. Une analyse chiffrée (`analytics`) → appelle `answer_open_question` (SQL lecture seule).
  2. Une campagne complète (`campaign`) → appelle `run_autonomous_agent_cycle` avec `dry_run=True`
     (aucun e-mail envoyé automatiquement depuis le chat : l'utilisateur choisit sur place).
  3. Les deux en même temps (`hybrid`) : ex. « Sur quoi nos joueurs ont misé ? Et prépare une
     campagne live sur Arsenal vs Liverpool ».
  4. Une question générale d'aide (`general`).
- Enregistre la discussion et les messages dans `chat_threads` / `chat_messages` (isolés par plateforme).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from app.agent.analyst import answer_open_question
from app.agent.contracts import AgentRunRequest
from app.agent.supervisor import run_autonomous_agent_cycle
from app.ai.client import generate_structured_output
from app.core.config import Settings, get_settings
from app.db.database import get_connection
from app.services.collector_service import CollectorError

logger = logging.getLogger(__name__)


class ChatIntentPlan(BaseModel):
    """Intention détectée dans le message du marketeur."""

    intent: Literal["analytics", "campaign", "hybrid", "general"] = "analytics"
    wants_live_match: bool = False
    match_query: str = Field(default="", max_length=120)
    target_persona: str = Field(default="ALL", max_length=120)
    risk_scope: Literal["Critique", "Modéré", "at_risk"] = "at_risk"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _detect_intent_heuristic(message: str) -> ChatIntentPlan:
    """Détection d'intention fiable sans appel réseau (secours hors-ligne)."""
    low = (message or "").lower()
    campaign_words = (
        "campagne", "campaign", "affiche", "poster", "flyer", "pack",
        "sms", "prépare", "prepare", "lance", "launch", "crée", "creer", "create", "génère", "generate",
    )
    analytics_words = (
        "combien", "how many", "quel", "quels", "quelle", "which", "what",
        "sur quoi", "misé", "mise", "bet", "actif", "active", "inactif", "inactive",
        "sport", "jeu", "game", "aviator", "casino", "vip", "risque", "risk", "rg",
        "match", "score", "cote", "odd", "bilan", "stats", "top", "région", "region",
        "semaine", "mois", "week", "month", "aujourd", "today", "churn", "moyenne", "total",
    )
    has_campaign = any(w in low for w in campaign_words)
    has_analytics = any(w in low for w in analytics_words) or "?" in low
    wants_live = any(w in low for w in ("live", "direct", "en cours"))

    if has_campaign and has_analytics:
        return ChatIntentPlan(intent="hybrid", wants_live_match=wants_live)
    if has_campaign:
        return ChatIntentPlan(intent="campaign", wants_live_match=wants_live)
    if has_analytics:
        return ChatIntentPlan(intent="analytics", wants_live_match=wants_live)
    return ChatIntentPlan(intent="analytics", wants_live_match=wants_live)


def _detect_intent(
    message: str,
    settings: Settings,
    llm_fn: Callable[..., Any] | None = None,
) -> ChatIntentPlan:
    effective_llm = llm_fn or generate_structured_output
    if llm_fn is None and not settings.gemini_api_key:
        return _detect_intent_heuristic(message)
    try:
        plan, _used = effective_llm(
            user_prompt=f"Message utilisateur : {message}",
            system_prompt=(
                "Classe l'intention d'un marketeur de paris sportifs :\n"
                "- `analytics` : question sur les joueurs, mises, sports, actifs, inactifs, VIP, matchs ou stats.\n"
                "- `campaign` : demande de créer/préparer/lancer une campagne, affiche, SMS ou pack.\n"
                "- `hybrid` : demande une analyse chiffrée ET une campagne dans le même message.\n"
                "- `general` : simple salutation ou question générale sur l'outil."
            ),
            response_schema=ChatIntentPlan,
            temperature=0.0,
            use_prod_fallback=True,
            settings=settings,
        )
        return plan
    except Exception as exc:
        logger.warning("Détection d'intention fallback (%s)", exc)
        return _detect_intent_heuristic(message)


def _build_deliverables_payload(db_target: str | Path, tenant_slug: str, campaign_id: str | None) -> dict[str, Any] | None:
    """Construit l'objet livrables (URLs d'aperçu/téléchargement + SMS) à partir de la table campaigns."""
    if not campaign_id:
        return None
    with get_connection(db_target) as conn:
        row = conn.execute(
            """
            SELECT c.id, c.title, c.target_segment, c.brief_json, c.sms_text,
                   c.model_used, c.created_at_utc
            FROM campaigns c
            JOIN tenants t ON t.id = c.tenant_id
            WHERE t.slug = ? AND c.id = ?
            """,
            (tenant_slug.strip().lower(), campaign_id),
        ).fetchone()
    if row is None:
        return None

    blob = json.loads(row["brief_json"] or "{}")
    base = f"/api/v1/workspace/{tenant_slug}/campaigns/{campaign_id}"
    return {
        "campaign_id": campaign_id,
        "title": row["title"],
        "target_segment": row["target_segment"],
        "sms_text": row["sms_text"] or "",
        "model_used": row["model_used"] or "",
        "exported_targets_count": int(blob.get("exported_targets_count") or 0),
        "poster_url": f"{base}/poster",
        "pdf_url": f"{base}/pdf",
        "excel_url": f"{base}/excel",
        "pack_zip_url": f"{base}/pack.zip",
        "created_at_utc": row["created_at_utc"],
    }


def list_chat_threads(db_target: str | Path, tenant_slug: str, limit: int = 30) -> list[dict[str, Any]]:
    """Liste les discussions récentes appartenant uniquement à la plateforme active."""
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        rows = conn.execute(
            """
            SELECT id, title, language, last_campaign_id, created_at_utc, updated_at_utc
            FROM chat_threads
            WHERE tenant_id = ?
            ORDER BY updated_at_utc DESC
            LIMIT ?
            """,
            (tenant["id"], max(1, min(int(limit), 100))),
        ).fetchall()
    return [dict(r) for r in rows]


def get_chat_thread_detail(db_target: str | Path, tenant_slug: str, thread_id: str) -> dict[str, Any]:
    """Charge un thread complet avec ses messages et les derniers livrables campagne."""
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        thread = conn.execute(
            """
            SELECT th.id, th.title, th.language, th.last_campaign_id, th.created_at_utc, th.updated_at_utc
            FROM chat_threads th
            JOIN tenants t ON t.id = th.tenant_id
            WHERE t.slug = ? AND th.id = ?
            """,
            (clean_slug, thread_id),
        ).fetchone()
        if thread is None:
            raise CollectorError(f"Discussion introuvable : {thread_id}", status_code=404)

        msg_rows = conn.execute(
            """
            SELECT id, role, content, metrics_json, steps_json, campaign_id, sql_executed, created_at_utc
            FROM chat_messages
            WHERE thread_id = ?
            ORDER BY created_at_utc ASC
            """,
            (thread_id,),
        ).fetchall()

    messages: list[dict[str, Any]] = []
    for r in msg_rows:
        messages.append(
            {
                "id": r["id"],
                "role": r["role"],
                "content": r["content"],
                "metrics": json.loads(r["metrics_json"] or "[]"),
                "steps": json.loads(r["steps_json"] or "[]"),
                "campaign_id": r["campaign_id"],
                "sql_executed": r["sql_executed"],
                "created_at_utc": r["created_at_utc"],
            }
        )

    return {
        "thread": dict(thread),
        "messages": messages,
        "latest_deliverables": _build_deliverables_payload(db_target, clean_slug, thread["last_campaign_id"]),
    }


def delete_chat_thread(db_target: str | Path, tenant_slug: str, thread_id: str) -> dict[str, str]:
    """Supprime une discussion de la plateforme active."""
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        cur = conn.execute(
            "DELETE FROM chat_threads WHERE tenant_id = ? AND id = ?",
            (tenant["id"], thread_id),
        )
        conn.commit()
    if (cur.rowcount or 0) == 0:
        raise CollectorError(f"Discussion introuvable : {thread_id}", status_code=404)
    return {"status": "deleted", "thread_id": thread_id}


def handle_chat_message(
    db_target: str | Path,
    tenant_slug: str,
    user_id: str,
    message: str,
    thread_id: str | None = None,
    language: Literal["fr", "en"] = "fr",
    settings: Settings | None = None,
    scraper_override=None,
    dataset_path_override: Path | None = None,
    models_dir_override: Path | None = None,
    strategy_generator_override=None,
    exports_root: Path | None = None,
    intent_llm_fn: Callable[..., Any] | None = None,
    analyst_llm_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Traite un message du chat web, répond avec des chiffres réels et/ou prépare un pack (dry_run=True)."""
    clean_slug = tenant_slug.strip().lower()
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise CollectorError("Le message ne peut pas être vide.", status_code=400)

    active_settings = settings or get_settings()
    now_iso = _utc_now_iso()

    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id, slug, name FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        tenant_id = str(tenant["id"])
        tenant_name = str(tenant["name"])

        active_thread_id = thread_id
        if active_thread_id:
            existing = conn.execute(
                "SELECT id FROM chat_threads WHERE tenant_id = ? AND id = ?",
                (tenant_id, active_thread_id),
            ).fetchone()
            if existing is None:
                active_thread_id = None

        if not active_thread_id:
            active_thread_id = f"thr_{uuid.uuid4().hex[:12]}"
            short_title = clean_msg[:46] + ("…" if len(clean_msg) > 46 else "")
            conn.execute(
                """
                INSERT INTO chat_threads (id, tenant_id, user_id, title, language, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (active_thread_id, tenant_id, user_id, short_title, language, now_iso, now_iso),
            )

        user_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO chat_messages (id, thread_id, role, content, created_at_utc)
            VALUES (?, ?, 'user', ?, ?)
            """,
            (user_msg_id, active_thread_id, clean_msg, now_iso),
        )
        conn.commit()

    plan = _detect_intent(clean_msg, active_settings, llm_fn=intent_llm_fn)
    is_en = language == "en"

    reply_parts: list[str] = []
    metrics: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    sql_executed: str | None = None
    campaign_id: str | None = None
    deliverables: dict[str, Any] | None = None

    if plan.intent == "general":
        reply_parts.append(
            f"Hello! I am Kora for {tenant_name}. Ask me anything about your players, active bets, sports, or live matches — or ask me to prepare a campaign pack (poster, SMS, PDF & Excel)."
            if is_en
            else f"Bonjour ! Je suis Kora pour {tenant_name}. Pose-moi n'importe quelle question sur tes joueurs, leurs mises, les sports ou les matchs en direct — ou demande-moi de préparer un pack campagne (affiche, SMS, PDF et Excel)."
        )

    if plan.intent in {"analytics", "hybrid"}:
        analysis = answer_open_question(
            db_target=db_target,
            tenant_slug=clean_slug,
            question=clean_msg,
            language=language,
            settings=active_settings,
            dataset_path_override=dataset_path_override,
            llm_fn=analyst_llm_fn,
        )
        reply_parts.append(str(analysis.get("answer_text") or ""))
        metrics = list(analysis.get("kpi_cards") or [])[:3]
        sql_executed = analysis.get("sql_executed")
        steps.append(
            {
                "label": (
                    f"Player SQL analysis ({tenant_name})"
                    if is_en
                    else f"Analyse joueurs {tenant_name}"
                ),
                "meta": "Read-only SQL" if is_en else "SQL isolé",
                "done": True,
            }
        )

    if plan.intent in {"campaign", "hybrid"}:
        agent_req = AgentRunRequest(
            trigger_source="api",
            language=language,
            risk_scope=plan.risk_scope,
            target_persona=plan.target_persona or "ALL",
            dry_run=True,  # GARDE-FOU CHAT : aucun e-mail ne part sans clic utilisateur.
            idempotency_key=f"chat_{uuid.uuid4().hex[:14]}",
            max_qa_retries=1,
            refresh_sports=plan.wants_live_match,
            use_vision_qa=(strategy_generator_override is None),
        )
        run_result = run_autonomous_agent_cycle(
            db_target=db_target,
            tenant_slug=clean_slug,
            req=agent_req,
            settings=active_settings,
            scraper_override=scraper_override,
            dataset_path_override=dataset_path_override,
            models_dir_override=models_dir_override,
            strategy_generator_override=strategy_generator_override,
            exports_root=exports_root,
        )
        campaign_id = run_result.campaign_id
        deliverables = _build_deliverables_payload(db_target, clean_slug, campaign_id)
        qa_score = run_result.qa_verdict.score if run_result.qa_verdict else None

        steps.append(
            {
                "label": "Featured match fetched (The Odds)" if is_en else "Match récupéré (The Odds)",
                "meta": "Eco Mode" if is_en else "Mode Éco",
                "done": True,
            }
        )
        qa_label = f"QA {qa_score}/100" if qa_score is not None else "OK"
        steps.append(
            {
                "label": (
                    f"4-piece pack ready · {qa_label}"
                    if is_en
                    else f"Pack 4 pièces prêt · {qa_label}"
                ),
                "meta": "Poster · SMS · PDF · Excel" if is_en else "Affiche · SMS · PDF · Excel",
                "done": bool(campaign_id),
            }
        )

        if campaign_id:
            reply_parts.append(
                "Nothing has been sent automatically. Preview the pack on the right, download it locally, or click 'Receive by email'."
                if is_en
                else "Rien n'est envoyé automatiquement. Vous pouvez voir le pack à droite, le télécharger sur place ou cliquer sur « Recevoir par e-mail »."
            )
        else:
            reply_parts.append(
                f"Campaign generation failed: {run_result.error_message or 'unknown error'}."
                if is_en
                else f"La préparation de la campagne a échoué : {run_result.error_message or 'erreur inconnue'}."
            )

    final_content = "\n\n".join(p for p in reply_parts if p).strip()
    assistant_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    reply_iso = _utc_now_iso()

    with get_connection(db_target) as conn:
        conn.execute(
            """
            INSERT INTO chat_messages (
                id, thread_id, role, content, metrics_json, steps_json,
                campaign_id, sql_executed, created_at_utc
            ) VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?)
            """,
            (
                assistant_msg_id,
                active_thread_id,
                final_content,
                json.dumps(metrics, ensure_ascii=False),
                json.dumps(steps, ensure_ascii=False),
                campaign_id,
                sql_executed,
                reply_iso,
            ),
        )
        if campaign_id:
            conn.execute(
                "UPDATE chat_threads SET last_campaign_id = ?, updated_at_utc = ? WHERE id = ?",
                (campaign_id, reply_iso, active_thread_id),
            )
        else:
            conn.execute(
                "UPDATE chat_threads SET updated_at_utc = ? WHERE id = ?",
                (reply_iso, active_thread_id),
            )
        conn.commit()

    return {
        "thread_id": active_thread_id,
        "intent": plan.intent,
        "message": {
            "id": assistant_msg_id,
            "role": "assistant",
            "content": final_content,
            "metrics": metrics,
            "steps": steps,
            "campaign_id": campaign_id,
            "sql_executed": sql_executed,
            "created_at_utc": reply_iso,
        },
        "deliverables": deliverables,
    }
