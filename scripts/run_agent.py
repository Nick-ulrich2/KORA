"""CLI autonome de l'Agent Kora V3 (exécution unique, suivi temps réel, --status ou démon).

Exemples :
  python scripts/run_agent.py --status
  python scripts/run_agent.py --tenant plateforme-bet-1 --dry-run --force
  python scripts/run_agent.py --tenant plateforme-bet-1 --force --language fr --promo "Bonus +100%"
  python scripts/run_agent.py --daemon --interval-minutes 60
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent.contracts import AgentRunRequest
from app.agent.supervisor import (
    get_agent_global_status,
    run_autonomous_agent_cycle,
    run_autonomous_sweep,
)
from app.core.config import get_settings
from app.db.database import init_database
from app.services.auth_service import seed_default_users


def _print_status_report(db_url: str, settings) -> None:
    report = get_agent_global_status(db_url, limit=5)
    mode_auto = settings.enable_scheduler and settings.enable_autonomous_agent
    print("=== ÉTAT AGENT KORA V3 ===", flush=True)
    print(f"Planificateur auto : {'ACTIF' if mode_auto else 'INACTIF (lancement manuel CLI/API)'}", flush=True)
    print(f"Total exécutions   : {report['total_runs']}", flush=True)
    print(f"En cours (running) : {report['active_count']}", flush=True)
    if report["active_runs"]:
        for r in report["active_runs"]:
            print(
                f"  • [RUNNING] {r['run_id']} | {r['tenant_slug']} | étape={r['current_stage']} | depuis {r['started_at_utc']}",
                flush=True,
            )
    print("\n5 dernières exécutions :", flush=True)
    if not report["recent_runs"]:
        print("  (aucune exécution enregistrée pour le moment)", flush=True)
        return
    for r in report["recent_runs"]:
        qa = f"{r['qa_score']}/100" if r.get("qa_score") is not None else "—"
        print(
            f"  • {r['run_id']} | {r['tenant_slug']} | {r['status']} | QA={qa} | camp={r.get('campaign_id') or '—'} | {r['started_at_utc']}",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Exécute l'Agent Autonome Kora V3.")
    parser.add_argument("--status", action="store_true", help="Affiche l'état en direct de l'agent et les 5 derniers runs.")
    parser.add_argument("--tenant", default="plateforme-bet-1", help="Slug de la plateforme cible.")
    parser.add_argument("--language", choices=["fr", "en"], default="fr", help="Langue de la campagne.")
    parser.add_argument("--promo", default=None, help="Offre/promotion à mettre en avant sur l'affiche & le SMS.")
    parser.add_argument("--recipient", default=None, help="Adresse e-mail destinataire du pack 4 pièces.")
    parser.add_argument("--idempotency-key", default=None, help="Clé unique pour empêcher tout doublon.")
    parser.add_argument("--force", action="store_true", help="Génère une nouvelle campagne à chaque appel (clé horodatée).")
    parser.add_argument("--dry-run", action="store_true", help="Génère et audite le pack sans envoyer d'e-mail.")
    parser.add_argument("--no-vision", action="store_true", help="Désactive la relecture visuelle Gemini Vision.")
    parser.add_argument("--daemon", action="store_true", help="Mode continu sur toutes les plateformes actives.")
    parser.add_argument("--interval-minutes", type=int, default=60, help="Pause entre deux balayages en mode démon.")
    args = parser.parse_args()

    settings = get_settings()
    db_url = init_database(settings.database_url)
    if settings.app_env != "production":
        seed_default_users(db_url)

    if args.status:
        _print_status_report(db_url, settings)
        return 0

    def _log_progress(message: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        print(f"[{now}] {message}", flush=True)

    if args.daemon:
        print(f"Kora Agent V3 démarré en mode démon (intervalle={args.interval_minutes} min).", flush=True)
        while True:
            sweep_results = run_autonomous_sweep(
                db_target=db_url,
                settings=settings,
                dry_run=args.dry_run,
                language=args.language,
            )
            print(json.dumps(sweep_results, ensure_ascii=False, indent=2), flush=True)
            time.sleep(max(60, args.interval_minutes * 60))

    idem_key = args.idempotency_key
    if args.force and not idem_key:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        idem_key = f"{args.tenant}:cli:{stamp}"

    req = AgentRunRequest(
        trigger_source="cli",
        language=args.language,
        promo_note=args.promo,
        recipient_email=args.recipient,
        dry_run=args.dry_run,
        idempotency_key=idem_key,
        use_vision_qa=not args.no_vision,
    )
    result = run_autonomous_agent_cycle(
        db_target=db_url,
        tenant_slug=args.tenant,
        req=req,
        settings=settings,
        progress_cb=_log_progress,
    )
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2), flush=True)
    return 0 if result.status in {"completed", "dry_run_completed", "skipped_duplicate"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
