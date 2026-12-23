"""CLI autonome de l'Agent Kora V3 (exécution unique ou démon périodique).

Exemples :
  python scripts/run_agent.py --tenant plateforme-bet-1 --dry-run --force
  python scripts/run_agent.py --tenant plateforme-bet-1 --dry-run --force --layout agency_gameweek_slate
  python scripts/run_agent.py --tenant plateforme-bet-1 --language fr --promo "Bonus +100%" --recipient marketing@brand.com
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
from app.agent.supervisor import run_autonomous_agent_cycle, run_autonomous_sweep
from app.core.config import get_settings
from app.db.database import init_database
from app.services.auth_service import seed_default_users


def main() -> int:
    parser = argparse.ArgumentParser(description="Exécute l'Agent Autonome Kora V3.")
    parser.add_argument("--tenant", default="plateforme-bet-1", help="Slug de la plateforme cible.")
    parser.add_argument("--language", choices=["fr", "en"], default="fr", help="Langue de la campagne.")
    parser.add_argument("--promo", default=None, help="Offre/promotion à mettre en avant sur l'affiche & le SMS.")
    parser.add_argument("--recipient", default=None, help="Adresse e-mail destinataire du pack 4 pièces.")
    parser.add_argument("--idempotency-key", default=None, help="Clé unique pour empêcher tout doublon.")
    parser.add_argument("--force", action="store_true", help="Génère une nouvelle campagne à chaque appel (nouvelle clé horodatée).")
    parser.add_argument("--dry-run", action="store_true", help="Génère et audite le pack sans envoyer d'e-mail.")
    parser.add_argument("--no-vision", action="store_true", help="Désactive la relecture visuelle Gemini Vision.")
    parser.add_argument("--daemon", action="store_true", help="Mode continu sur toutes les plateformes actives.")
    parser.add_argument("--interval-minutes", type=int, default=60, help="Pause entre deux balayages en mode démon.")
    args = parser.parse_args()

    settings = get_settings()
    db_url = init_database(settings.database_url)
    if settings.app_env != "production":
        seed_default_users(db_url)

    if args.daemon:
        print(f"Kora Agent V3 démarré en mode démon (intervalle={args.interval_minutes} min).")
        while True:
            sweep_results = run_autonomous_sweep(
                db_target=db_url,
                settings=settings,
                dry_run=args.dry_run,
                language=args.language,
            )
            print(json.dumps(sweep_results, ensure_ascii=False, indent=2))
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
    result = run_autonomous_agent_cycle(db_target=db_url, tenant_slug=args.tenant, req=req, settings=settings)
    print(json.dumps(result.model_dump(), ensure_ascii=False, indent=2))
    return 0 if result.status in {"completed", "dry_run_completed", "skipped_duplicate"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
