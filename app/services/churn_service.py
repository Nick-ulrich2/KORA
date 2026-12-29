"""Service de persistance et requête des scores Churn & Personas cloisonné par marque.

CONTEXTE DANS LE PROJET :
- Qui appelle ce fichier ? `app/routers/churn.py` (toutes les actions de `/dashboard`)
  et `app/services/strategy_service.py` (pour récupérer les cibles exactes d'une campagne).
- Ce qu'il lit / écrit : fichiers CSV dans `data/uploads/` ou `data/seeds/`, modèles
  `.joblib` dans `models/`, et tables SQL `model_registry` + `player_churn_scores`.
- En cas d'erreur 404 ou 400, vérifier qu'un CSV valide a été importé et contient bien
  les colonnes attendues par `app/ml/preprocessing.py`.
"""

from __future__ import annotations

import csv
import gc
import gzip
import hashlib
from io import BytesIO, StringIO
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT, normalize_database_url
from app.core.memory import reclaim_memory
from app.db.database import get_connection
from app.services.collector_service import CollectorError

SEEDS_DIR = PROJECT_ROOT / "data" / "seeds"
UPLOADS_DIR = PROJECT_ROOT / "data" / "uploads"
DEFAULT_DATASET_PATH = SEEDS_DIR / "primebet_players_clean.csv"
BUNDLED_DEFAULT_DATASET_PATH = PROJECT_ROOT / "assets" / "seeds" / "primebet_players_clean.csv.gz"
DEFAULT_MODELS_DIR = PROJECT_ROOT / "models"
logger = logging.getLogger(__name__)


def resolve_tenant_dataset_path(tenant_slug: str) -> Path:
    """Résout le dataset dédié à la marque sans jamais mélanger les joueurs d'une autre enseigne."""
    clean_slug = tenant_slug.strip().lower()
    upload_candidate = UPLOADS_DIR / f"{clean_slug}_players.csv"
    if upload_candidate.exists():
        return upload_candidate

    seed_candidate = SEEDS_DIR / f"{clean_slug}_players.csv"
    if seed_candidate.exists():
        return seed_candidate

    if clean_slug in {"plateforme-bet-1", "primebet"} and DEFAULT_DATASET_PATH.exists():
        return DEFAULT_DATASET_PATH

    if clean_slug in {"plateforme-bet-1", "primebet"} and BUNDLED_DEFAULT_DATASET_PATH.exists():
        return BUNDLED_DEFAULT_DATASET_PATH

    raise CollectorError(
        f"Aucun dataset joueur configuré pour '{clean_slug}'. "
        f"Importez d'abord un CSV via POST /api/v1/workspace/{clean_slug}/players/import.",
        status_code=404,
    )


def import_tenant_players_csv(
    db_target: str | Path,
    tenant_slug: str,
    csv_bytes: bytes,
) -> dict[str, Any]:
    """Valide puis enregistre un fichier CSV joueurs propre à la marque active."""
    import pandas as pd
    from app.ml.churn_engine import CHURN_FEATURES, DEDUP_SIGNATURE, prepare_usd_dataframe

    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        slug = tenant["slug"]

    if not csv_bytes or not csv_bytes.strip():
        raise CollectorError("Fichier CSV vide.", status_code=400)

    try:
        raw_df = pd.read_csv(BytesIO(csv_bytes))
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError, ValueError) as exc:
        raise CollectorError(f"CSV illisible : {exc}", status_code=400) from exc

    if raw_df.empty:
        raise CollectorError("Le fichier CSV ne contient aucune ligne.", status_code=400)

    try:
        prepared = prepare_usd_dataframe(raw_df)
    except ValueError as exc:
        raise CollectorError(str(exc), status_code=400) from exc

    missing = [c for c in CHURN_FEATURES + ["user_id", "churn"] if c not in prepared.columns]
    if missing:
        raise CollectorError(f"Colonnes obligatoires manquantes : {missing}", status_code=400)

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = UPLOADS_DIR / f"{slug}_players.csv"
    target_path.write_bytes(csv_bytes)

    unique_cnt = int(len(prepared.drop_duplicates(subset=DEDUP_SIGNATURE)))
    return {
        "tenant_slug": slug,
        "rows_imported": int(len(prepared)),
        "unique_profiles": unique_cnt,
        "dataset_path": str(target_path),
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_tenant(conn, tenant_slug: str) -> Any:
    tenant = conn.execute(
        "SELECT * FROM tenants WHERE slug = ? AND is_active = 1",
        (tenant_slug.strip().lower(),),
    ).fetchone()
    if tenant is None:
        raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
    return tenant


def train_tenant_churn(
    db_target: str | Path,
    tenant_slug: str,
    dataset_path: Path | None = None,
    models_dir: Path | None = None,
) -> dict[str, Any]:
    """Entraîne le moteur V2 (USD) pour une marque et sauvegarde scores + modèle en base."""
    from app.ml.churn_engine import train_and_score_tenant_churn

    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        tid = tenant["id"]
        slug = tenant["slug"]

    src_csv = dataset_path or resolve_tenant_dataset_path(slug)
    dst_models = models_dir or DEFAULT_MODELS_DIR

    try:
        result = train_and_score_tenant_churn(
            dataset_path=src_csv,
            models_dir=dst_models,
            tenant_slug=slug,
        )
    except FileNotFoundError as exc:
        raise CollectorError(str(exc), status_code=404) from exc
    except ValueError as exc:
        raise CollectorError(str(exc), status_code=400) from exc

    trained_at = _utc_now_iso()
    model_id = f"mdl_{uuid.uuid4().hex[:12]}"

    with get_connection(db_target) as conn:
        conn.execute("UPDATE model_registry SET is_production = 0 WHERE tenant_id = ?", (tid,))
        conn.execute(
            """
            INSERT INTO model_registry (
                id, tenant_id, model_family, version, window_days, horizon_days,
                metrics_json, artifact_path, is_production, trained_at_utc
            )
            VALUES (?, ?, ?, ?, 0, 21, ?, ?, 1, ?)
            """,
            (
                model_id,
                tid,
                result["model_family"],
                result["version"],
                json.dumps(result["metrics"], ensure_ascii=False),
                result["artifact_path"],
                trained_at,
            ),
        )

        # Remplace les scores de la marque proprement sans toucher aux autres marques
        conn.execute("DELETE FROM player_churn_scores WHERE tenant_id = ?", (tid,))
        seen_refs: set[str] = set()
        rows_to_insert = []
        for p in result["player_scores"]:
            ref = p["player_ref"]
            if ref in seen_refs:
                continue
            seen_refs.add(ref)
            rows_to_insert.append(
                (
                    p["id"],
                    tid,
                    ref,
                    p["persona"],
                    p["risk_level"],
                    p["churn_risk_pct"],
                    p["predicted_horizon"],
                    json.dumps(p["top_reasons"], ensure_ascii=False),
                    p["avg_bet_usd"],
                    p["total_stake_usd"],
                    p["days_since_last_activity"],
                    p["payment_failures"],
                    p["payment_method"],
                    p["responsible_gambling_flag"],
                    p["scored_at_utc"],
                )
            )
        is_postgres = normalize_database_url(db_target).startswith("postgresql")
        chunk_size = 200 if is_postgres else 30
        row_placeholders = "(" + ", ".join(["?"] * 15) + ")"
        insert_prefix = """
            INSERT INTO player_churn_scores (
                id, tenant_id, player_ref, persona, risk_level, churn_risk_pct,
                predicted_horizon, top_reasons_json, avg_bet_usd, total_stake_usd,
                days_since_last_activity, payment_failures, payment_method,
                responsible_gambling_flag, scored_at_utc
            )
            VALUES
        """
        for start in range(0, len(rows_to_insert), chunk_size):
            batch = rows_to_insert[start : start + chunk_size]
            values_sql = ", ".join([row_placeholders] * len(batch))
            flat_params: list[Any] = []
            for item in batch:
                flat_params.extend(item)
            conn.execute(f"{insert_prefix} {values_sql}", flat_params)
        conn.commit()

    reclaim_memory()
    return {
        "tenant_slug": slug,
        "model_id": model_id,
        "version": result["version"],
        "model_family": result["model_family"],
        "scored_players_count": len(result["player_scores"]),
        "metrics": result["metrics"],
        "trained_at_utc": trained_at,
    }


def get_churn_summary(db_target: str | Path, tenant_slug: str) -> dict[str, Any]:
    """Retourne les métriques du modèle actif et la synthèse par persona/niveau de risque."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        tid = tenant["id"]

        model_row = conn.execute(
            """
            SELECT * FROM model_registry
            WHERE tenant_id = ? AND is_production = 1
            ORDER BY trained_at_utc DESC
            LIMIT 1
            """,
            (tid,),
        ).fetchone()

        if model_row is None:
            return {
                "tenant_slug": tenant["slug"],
                "has_model": False,
                "active_model": None,
                "totals": {"total_players": 0, "eligible_marketing": 0, "excluded_rg": 0},
                "by_persona": [],
                "by_risk_level": {},
            }

        totals_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_players,
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 0 THEN 1 ELSE 0 END), 0) AS eligible_marketing,
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END), 0) AS excluded_rg
            FROM player_churn_scores
            WHERE tenant_id = ?
            """,
            (tid,),
        ).fetchone()

        persona_rows = conn.execute(
            """
            SELECT
                persona,
                COUNT(*) AS players_count,
                AVG(churn_risk_pct) AS avg_risk_pct,
                AVG(avg_bet_usd) AS avg_bet_usd,
                AVG(total_stake_usd) AS avg_stake_usd,
                SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Critique' THEN 1 ELSE 0 END) AS critical_count,
                SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Modéré' THEN 1 ELSE 0 END) AS moderate_count,
                SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Faible' THEN 1 ELSE 0 END) AS low_count,
                SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END) AS excluded_rg_count
            FROM player_churn_scores
            WHERE tenant_id = ?
            GROUP BY persona
            ORDER BY avg_stake_usd DESC
            """,
            (tid,),
        ).fetchall()

        risk_rows = conn.execute(
            """
            SELECT risk_level, COUNT(*) AS cnt
            FROM player_churn_scores
            WHERE tenant_id = ?
            GROUP BY risk_level
            """,
            (tid,),
        ).fetchall()

    by_persona = [
        {
            "persona": r["persona"],
            "players_count": int(r["players_count"] or 0),
            "avg_risk_pct": round(float(r["avg_risk_pct"] or 0.0), 1),
            "avg_bet_usd": round(float(r["avg_bet_usd"] or 0.0), 2),
            "avg_stake_usd": round(float(r["avg_stake_usd"] or 0.0), 2),
            "critical_count": int(r["critical_count"] or 0),
            "moderate_count": int(r["moderate_count"] or 0),
            "low_count": int(r["low_count"] or 0),
            "excluded_rg_count": int(r["excluded_rg_count"] or 0),
        }
        for r in persona_rows
    ]

    return {
        "tenant_slug": tenant["slug"],
        "has_model": True,
        "active_model": {
            "model_id": model_row["id"],
            "model_family": model_row["model_family"],
            "version": model_row["version"],
            "trained_at_utc": model_row["trained_at_utc"],
            "metrics": json.loads(model_row["metrics_json"] or "{}"),
        },
        "totals": {
            "total_players": int(totals_row["total_players"]),
            "eligible_marketing": int(totals_row["eligible_marketing"]),
            "excluded_rg": int(totals_row["excluded_rg"]),
        },
        "by_persona": by_persona,
        "by_risk_level": {r["risk_level"]: int(r["cnt"]) for r in risk_rows},
    }


def _build_targets_where(
    tenant_id: str,
    exclude_rg: bool = True,
    only_rg: bool = False,
    risk_level: str | None = None,
    persona: str | None = None,
    search: str | None = None,
) -> tuple[str, list[Any]]:
    """Construit la clause SQL WHERE et ses paramètres pour les listes et exports de cibles."""
    clauses = ["tenant_id = ?"]
    params: list[Any] = [tenant_id]

    if only_rg:
        clauses.append("responsible_gambling_flag = 1")
    elif exclude_rg:
        clauses.append("responsible_gambling_flag = 0")
    if risk_level:
        clean_risk = risk_level.strip()
        if clean_risk.lower() == "at_risk":
            clauses.append("risk_level IN ('Critique', 'Modéré')")
        else:
            clauses.append("risk_level = ?")
            params.append(clean_risk)
    if persona:
        clauses.append("persona = ?")
        params.append(persona.strip())
    if search and search.strip():
        like_term = f"%{search.strip().lower()}%"
        clauses.append(
            "(LOWER(player_ref) LIKE ? OR LOWER(persona) LIKE ? OR LOWER(top_reasons_json) LIKE ?)"
        )
        params.extend([like_term, like_term, like_term])

    return " AND ".join(clauses), params


def _safe_csv_cell(val: Any) -> str:
    """Neutralise l'injection de formules CSV (=, +, -, @) à l'ouverture dans Excel."""
    text = str(val if val is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def list_churn_targets(
    db_target: str | Path,
    tenant_slug: str,
    exclude_rg: bool = True,
    only_rg: bool = False,
    risk_level: str | None = None,
    persona: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Liste les joueurs ciblables (ou à ne jamais contacter si only_rg=True) triés par risque décroissant."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        where_sql, params = _build_targets_where(
            tenant["id"],
            exclude_rg=exclude_rg,
            only_rg=only_rg,
            risk_level=risk_level,
            persona=persona,
            search=search,
        )
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))

        base_where_sql, base_params = _build_targets_where(
            tenant["id"],
            exclude_rg=False,
            only_rg=False,
            risk_level=None,
            persona=persona,
            search=search,
        )
        tab_row = conn.execute(
            f"""
            SELECT
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Faible' THEN 1 ELSE 0 END), 0) AS regular,
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Modéré' THEN 1 ELSE 0 END), 0) AS moderate,
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 0 AND risk_level = 'Critique' THEN 1 ELSE 0 END), 0) AS urgent,
                COALESCE(SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END), 0) AS never_contact
            FROM player_churn_scores
            WHERE {base_where_sql}
            """,
            tuple(base_params),
        ).fetchone()

        total_matching = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM player_churn_scores WHERE {where_sql}",
            tuple(params),
        ).fetchone()["cnt"]

        rows = conn.execute(
            f"""
            SELECT player_ref, persona, risk_level, churn_risk_pct, predicted_horizon,
                   top_reasons_json, avg_bet_usd, total_stake_usd,
                   days_since_last_activity, payment_failures, payment_method,
                   responsible_gambling_flag, scored_at_utc
            FROM player_churn_scores
            WHERE {where_sql}
            ORDER BY churn_risk_pct DESC, total_stake_usd DESC
            LIMIT ? OFFSET ?
            """,
            tuple(params + [safe_limit, safe_offset]),
        ).fetchall()

    return {
        "tenant_slug": tenant["slug"],
        "exclude_rg": False if only_rg else exclude_rg,
        "only_rg": only_rg,
        "pagination": {"limit": safe_limit, "offset": safe_offset},
        "total_matching": int(total_matching),
        "returned_count": len(rows),
        "tab_counts": {
            "regular": int(tab_row["regular"] or 0),
            "moderate": int(tab_row["moderate"] or 0),
            "urgent": int(tab_row["urgent"] or 0),
            "never_contact": int(tab_row["never_contact"] or 0),
        },
        "targets": [
            {
                "player_ref": r["player_ref"],
                "persona": r["persona"],
                "risk_level": r["risk_level"],
                "churn_risk_pct": r["churn_risk_pct"],
                "predicted_horizon": r["predicted_horizon"],
                "top_reasons": json.loads(r["top_reasons_json"] or "[]"),
                "avg_bet_usd": r["avg_bet_usd"],
                "total_stake_usd": r["total_stake_usd"],
                "days_since_last_activity": r["days_since_last_activity"],
                "payment_failures": r["payment_failures"],
                "payment_method": r["payment_method"],
                "responsible_gambling_flag": bool(r["responsible_gambling_flag"]),
                "scored_at_utc": r["scored_at_utc"],
            }
            for r in rows
        ],
    }


def fetch_all_churn_targets(
    db_target: str | Path,
    tenant_slug: str,
    exclude_rg: bool = True,
    only_rg: bool = False,
    risk_level: str | None = None,
    persona: str | None = None,
) -> list[dict[str, Any]]:
    """Retourne l'intégralité des cibles correspondantes (sans troncature à 200) pour campagnes/exports."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        where_sql, params = _build_targets_where(
            tenant["id"],
            exclude_rg=exclude_rg,
            only_rg=only_rg,
            risk_level=risk_level,
            persona=persona,
        )
        rows = conn.execute(
            f"""
            SELECT player_ref, persona, risk_level, churn_risk_pct, predicted_horizon,
                   top_reasons_json, avg_bet_usd, total_stake_usd,
                   days_since_last_activity, payment_failures, payment_method,
                   responsible_gambling_flag, scored_at_utc
            FROM player_churn_scores
            WHERE {where_sql}
            ORDER BY churn_risk_pct DESC, total_stake_usd DESC
            """,
            tuple(params),
        ).fetchall()

    return [
        {
            "player_ref": r["player_ref"],
            "persona": r["persona"],
            "risk_level": r["risk_level"],
            "churn_risk_pct": r["churn_risk_pct"],
            "predicted_horizon": r["predicted_horizon"],
            "top_reasons": json.loads(r["top_reasons_json"] or "[]"),
            "avg_bet_usd": r["avg_bet_usd"],
            "total_stake_usd": r["total_stake_usd"],
            "days_since_last_activity": r["days_since_last_activity"],
            "payment_failures": r["payment_failures"],
            "payment_method": r["payment_method"],
            "responsible_gambling_flag": bool(r["responsible_gambling_flag"]),
            "scored_at_utc": r["scored_at_utc"],
        }
        for r in rows
    ]


def export_churn_targets_csv(
    db_target: str | Path,
    tenant_slug: str,
    exclude_rg: bool = True,
    only_rg: bool = False,
    risk_level: str | None = None,
    persona: str | None = None,
    search: str | None = None,
) -> tuple[bytes, str]:
    """Exporte en CSV (UTF-8 BOM pour Excel) l'intégralité des joueurs d'une catégorie filtrée."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        where_sql, params = _build_targets_where(
            tenant["id"],
            exclude_rg=exclude_rg,
            only_rg=only_rg,
            risk_level=risk_level,
            persona=persona,
            search=search,
        )
        rows = conn.execute(
            f"""
            SELECT player_ref, persona, risk_level, churn_risk_pct, top_reasons_json,
                   days_since_last_activity, payment_failures, payment_method
            FROM player_churn_scores
            WHERE {where_sql}
            ORDER BY churn_risk_pct DESC, total_stake_usd DESC
            """,
            tuple(params),
        ).fetchall()

    buf = StringIO()
    writer = csv.writer(buf, delimiter=";")

    if only_rg:
        writer.writerow([
            "ID Joueur",
            "Profil",
            "Regle envoi",
            "Niveau interne",
            "Risque (%)",
            "Signaux observes",
        ])
        for r in rows:
            reasons = " | ".join(json.loads(r["top_reasons_json"] or "[]")[:2])
            writer.writerow([
                _safe_csv_cell(r["player_ref"]),
                _safe_csv_cell(r["persona"]),
                "Ne jamais contacter (Jeu Responsable)",
                _safe_csv_cell(r["risk_level"]),
                f"{float(r['churn_risk_pct'] or 0.0):.1f}",
                _safe_csv_cell(reasons),
            ])
        cat_slug = "ne_jamais_contacter"
    else:
        writer.writerow([
            "ID Joueur",
            "Profil",
            "Niveau",
            "Risque (%)",
            "Jours inactivite",
            "Echecs paiement",
            "Moyen de paiement",
            "Raisons detectees",
        ])
        for r in rows:
            reasons = " | ".join(json.loads(r["top_reasons_json"] or "[]")[:2])
            writer.writerow([
                _safe_csv_cell(r["player_ref"]),
                _safe_csv_cell(r["persona"]),
                _safe_csv_cell(r["risk_level"]),
                f"{float(r['churn_risk_pct'] or 0.0):.1f}",
                int(round(float(r["days_since_last_activity"] or 0.0))),
                int(r["payment_failures"] or 0),
                _safe_csv_cell(r["payment_method"]),
                _safe_csv_cell(reasons),
            ])
        clean_risk = (risk_level or "").strip().lower()
        cat_slug = (
            "departs_urgents"
            if clean_risk == "critique"
            else ("a_surveiller" if clean_risk == "modéré" else "joueurs_filtres")
        )

    filename = f"{tenant['slug']}_{cat_slug}.csv"
    return buf.getvalue().encode("utf-8-sig"), filename


def _compute_dataset_sha256(path: Path) -> str | None:
    try:
        if path.suffix.lower() == ".gz":
            with gzip.open(path, "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def record_dataset_upload(
    db_target: str | Path,
    tenant_slug: str,
    *,
    filename: str,
    file_size_bytes: int,
    rows_imported: int,
    profiles_synced: int,
    source_kind: str = "manual_csv",
    churn_status: str = "training",
    uploaded_by_email: str | None = None,
    content_hash: str | None = None,
) -> str:
    """Enregistre un import CSV et supprime automatiquement les doublons identiques."""
    upload_id = f"upl_{uuid.uuid4().hex[:12]}"
    clean_name = (filename or "players.csv").strip()[:180]
    clean_rows = max(0, int(rows_imported))
    now_iso = _utc_now_iso()
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        tid = tenant["id"]
        # Supprime tout ancien doublon (même contenu binaire ou même nom + même nombre de lignes).
        if content_hash:
            conn.execute(
                """
                DELETE FROM dataset_uploads
                WHERE tenant_id = ?
                  AND (content_hash = ? OR (LOWER(filename) = LOWER(?) AND rows_imported = ?))
                """,
                (tid, content_hash, clean_name, clean_rows),
            )
        else:
            conn.execute(
                """
                DELETE FROM dataset_uploads
                WHERE tenant_id = ?
                  AND LOWER(filename) = LOWER(?) AND rows_imported = ?
                """,
                (tid, clean_name, clean_rows),
            )
        conn.execute(
            """
            INSERT INTO dataset_uploads (
                id, tenant_id, filename, file_size_bytes, rows_imported,
                profiles_synced, source_kind, churn_status, uploaded_by_email, content_hash, uploaded_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                upload_id,
                tid,
                clean_name,
                max(0, int(file_size_bytes)),
                clean_rows,
                max(0, int(profiles_synced)),
                source_kind,
                churn_status,
                uploaded_by_email,
                content_hash,
                now_iso,
            ),
        )
        conn.commit()
    return upload_id


def update_dataset_upload_churn_status(
    db_target: str | Path,
    upload_id: str,
    churn_status: str,
) -> None:
    """Met à jour le statut d'entraînement Churn associé à un import CSV."""
    with get_connection(db_target) as conn:
        conn.execute(
            "UPDATE dataset_uploads SET churn_status = ? WHERE id = ?",
            (churn_status, upload_id),
        )
        conn.commit()


def delete_dataset_upload(
    db_target: str | Path,
    tenant_slug: str,
    upload_id: str,
) -> dict[str, str]:
    """Supprime manuellement une entrée de l'historique des imports CSV."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        cur = conn.execute(
            "DELETE FROM dataset_uploads WHERE id = ? AND tenant_id = ?",
            (upload_id, tenant["id"]),
        )
        conn.commit()
    if (cur.rowcount or 0) == 0:
        raise CollectorError(f"Historique introuvable : {upload_id}", status_code=404)
    return {"status": "deleted", "upload_id": upload_id}


def list_dataset_uploads(
    db_target: str | Path,
    tenant_slug: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Retourne l'historique dédupliqué des derniers datasets importés pour une plateforme."""
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, tenant_slug)
        rows = conn.execute(
            """
            SELECT id, filename, file_size_bytes, rows_imported, profiles_synced,
                   source_kind, churn_status, uploaded_by_email, content_hash, uploaded_at_utc
            FROM dataset_uploads
            WHERE tenant_id = ?
            ORDER BY uploaded_at_utc DESC
            LIMIT ?
            """,
            (tenant["id"], max(1, min(50, int(limit) * 3))),
        ).fetchall()

        seen_keys: set[tuple[str, int]] = set()
        seen_hashes: set[str] = set()
        dup_ids: list[str] = []
        unique_items: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            name_key = (str(item.get("filename") or "").strip().lower(), int(item.get("rows_imported") or 0))
            h_val = str(item.get("content_hash") or "").strip()
            is_dup = name_key in seen_keys or (h_val and h_val in seen_hashes)
            if is_dup:
                dup_ids.append(str(item["id"]))
                continue
            seen_keys.add(name_key)
            if h_val:
                seen_hashes.add(h_val)
            item.pop("content_hash", None)
            unique_items.append(item)

        if dup_ids:
            for did in dup_ids:
                conn.execute("DELETE FROM dataset_uploads WHERE id = ? AND tenant_id = ?", (did, tenant["id"]))
            conn.commit()
    return unique_items[: max(1, min(50, int(limit)))]


def bootstrap_default_dataset_if_empty(
    db_target: str | Path,
    tenant_slug: str = "plateforme-bet-1",
    models_dir: Path | None = None,
) -> dict[str, Any]:
    """Charge le dataset initial embarqué et entraîne le modèle Churn si la base est vide."""
    from app.agent.analyst import sync_tenant_player_profiles

    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        tenant = _resolve_tenant(conn, clean_slug)
        tid = tenant["id"]
        profiles_count = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM player_profiles WHERE tenant_id = ?",
                (tid,),
            ).fetchone()["cnt"]
        )
        models_count = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM model_registry WHERE tenant_id = ? AND is_production = 1",
                (tid,),
            ).fetchone()["cnt"]
        )

    if profiles_count > 0 and models_count > 0:
        logger.info(
            "Bootstrap dataset ignoré pour %s (déjà prêt : %s profils, %s modèle actif).",
            clean_slug,
            profiles_count,
            models_count,
        )
        return {"status": "already_ready", "profiles_count": profiles_count, "models_count": models_count}

    try:
        dataset_path = resolve_tenant_dataset_path(clean_slug)
    except CollectorError:
        logger.warning("Bootstrap dataset : aucun fichier trouvé pour %s.", clean_slug)
        return {"status": "no_dataset_found"}

    upload_id: str | None = None
    synced = profiles_count
    if profiles_count == 0:
        logger.info("Bootstrap dataset : import des profils initiaux pour %s depuis %s.", clean_slug, dataset_path.name)
        synced = sync_tenant_player_profiles(
            db_target,
            clean_slug,
            dataset_path=dataset_path,
            force=False,
        )
        if synced > 0:
            upload_id = record_dataset_upload(
                db_target,
                clean_slug,
                filename="primebet_players_clean.csv",
                file_size_bytes=dataset_path.stat().st_size if dataset_path.exists() else 0,
                rows_imported=synced,
                profiles_synced=synced,
                source_kind="default_seed",
                churn_status="training",
                uploaded_by_email="system@kora.com",
                content_hash=_compute_dataset_sha256(dataset_path),
            )
    elif models_count == 0:
        with get_connection(db_target) as conn:
            existing_uploads = int(
                conn.execute(
                    "SELECT COUNT(*) AS cnt FROM dataset_uploads WHERE tenant_id = ?",
                    (tid,),
                ).fetchone()["cnt"]
            )
        if existing_uploads == 0:
            upload_id = record_dataset_upload(
                db_target,
                clean_slug,
                filename="primebet_players_clean.csv",
                file_size_bytes=dataset_path.stat().st_size if dataset_path.exists() else 0,
                rows_imported=profiles_count,
                profiles_synced=profiles_count,
                source_kind="default_seed",
                churn_status="training",
                uploaded_by_email="system@kora.com",
                content_hash=_compute_dataset_sha256(dataset_path),
            )

    if models_count == 0 and synced > 0:
        logger.info("Bootstrap dataset : entraînement du modèle Churn initial pour %s (%s profils).", clean_slug, synced)
        try:
            train_tenant_churn(
                db_target,
                clean_slug,
                dataset_path=dataset_path,
                models_dir=models_dir,
            )
            if upload_id:
                update_dataset_upload_churn_status(db_target, upload_id, "ready")
            logger.info("Bootstrap dataset terminé pour %s : modèle Churn prêt.", clean_slug)
            return {"status": "bootstrapped", "profiles_synced": synced, "churn_trained": True, "upload_id": upload_id}
        except Exception as exc:
            if upload_id:
                update_dataset_upload_churn_status(db_target, upload_id, "failed")
            logger.exception("Bootstrap dataset : échec entraînement Churn pour %s", clean_slug)
            return {"status": "profiles_only", "profiles_synced": synced, "churn_trained": False, "error": str(exc)}

    if upload_id and models_count > 0:
        update_dataset_upload_churn_status(db_target, upload_id, "ready")
    logger.info("Bootstrap dataset : %s profils synchronisés pour %s.", synced, clean_slug)
    return {"status": "profiles_synced", "profiles_synced": synced, "churn_trained": models_count > 0}
