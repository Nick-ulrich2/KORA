"""Outil Data Analyst SQL lecture seule strictement isolé par plateforme (Kora V3).

Permet à l'agent Kora de répondre à N'IMPORTE QUELLE question imprévisible
d'un marketeur (joueurs actifs, inactifs, sports favoris, Casino/Aviator, VIP,
régions, appareils, risques de churn, matchs en direct…) à partir des vraies
données SQL de la plateforme active — jamais de chiffres inventés.

Sécurité SQL (verrouillée côté Python, jamais déléguée à l'IA) :
1. Une seule requête `SELECT` autorisée (aucun `;` interne, aucun commentaire `--`/`/*`).
2. Interdiction stricte de tout mot-clé d'écriture / DDL / administration.
3. Interdiction stricte des tables brutes et sensibles (`users`, `tenants`,
   `revoked_tokens`, `tenant_settings`, `email_schedules`, `player_profiles`, etc.).
4. Seules 5 vues virtuelles pré-filtrées par `tenant_id` (`players`, `churn_scores`,
   `events`, `matches_live`, `campaigns_history`) sont visibles dans la requête.
5. `LIMIT 50` ajouté automatiquement s'il n'est pas déjà présent.
"""

from __future__ import annotations

import logging
import math
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from app.ai.client import generate_structured_output
from app.core.config import Settings, get_settings, normalize_database_url
from app.db.database import get_connection
from app.services.churn_service import resolve_tenant_dataset_path
from app.services.collector_service import CollectorError

logger = logging.getLogger(__name__)

# Vues virtuelles filtrées sur le seul tenant_id actif.
ALLOWED_VIRTUAL_VIEWS = frozenset(
    {"players", "churn_scores", "events", "matches_live", "campaigns_history"}
)

_FORBIDDEN_SQL_KEYWORDS = frozenset(
    {
        "insert",
        "update",
        "delete",
        "drop",
        "alter",
        "create",
        "replace",
        "attach",
        "detach",
        "pragma",
        "vacuum",
        "grant",
        "revoke",
        "truncate",
        "exec",
        "execute",
        "merge",
        "copy",
        "load_extension",
    }
)

_FORBIDDEN_RAW_TABLES = frozenset(
    {
        "users",
        "tenants",
        "revoked_tokens",
        "tenant_settings",
        "email_schedules",
        "chat_threads",
        "chat_messages",
        "agent_runs",
        "agent_step_logs",
        "scrape_jobs",
        "model_registry",
        "schema_migrations",
        "sqlite_master",
        "sqlite_schema",
        "sqlite_temp_master",
        "pg_catalog",
        "information_schema",
        "player_profiles",
        "player_churn_scores",
        "player_events",
        "matches",
        "odds_snapshots",
        "campaigns",
        "promotions",
        "casino_games",
    }
)

_TENANT_CTES_SQL = """WITH
players AS (
    SELECT
        player_ref, age, gender, region, primary_device, subscription_tenure_months,
        favourite_sport, preferred_bet_type, betting_profile, game_genre_preference,
        avg_betting_odds, betting_win_rate, responsible_gambling_flag,
        bets_placed_total, avg_bet_usd, total_stake_usd, total_gain_usd, total_ggr,
        payment_method, payment_failures, days_since_last_activity,
        gaming_sessions_per_week, loyalty_points, satisfaction_score, churn, casino_share_ratio
    FROM player_profiles
    WHERE tenant_id = ?
),
churn_scores AS (
    SELECT
        player_ref, persona, risk_level, churn_risk_pct, avg_bet_usd,
        total_stake_usd, days_since_last_activity, payment_failures,
        payment_method, responsible_gambling_flag, scored_at_utc
    FROM player_churn_scores
    WHERE tenant_id = ?
),
events AS (
    SELECT
        player_ref, event_type, vertical, amount_usd, payment_method,
        event_status, event_at_utc
    FROM player_events
    WHERE tenant_id = ?
),
matches_live AS (
    SELECT
        m.external_match_id, m.competition, m.home_team, m.away_team,
        m.kickoff_at_utc, m.match_status,
        (
            SELECT o.odd_1 FROM odds_snapshots o
            WHERE o.match_id = m.id
            ORDER BY o.captured_at_utc DESC LIMIT 1
        ) AS odd_1,
        (
            SELECT o.odd_x FROM odds_snapshots o
            WHERE o.match_id = m.id
            ORDER BY o.captured_at_utc DESC LIMIT 1
        ) AS odd_x,
        (
            SELECT o.odd_2 FROM odds_snapshots o
            WHERE o.match_id = m.id
            ORDER BY o.captured_at_utc DESC LIMIT 1
        ) AS odd_2
    FROM matches m
    WHERE m.tenant_id = ?
),
campaigns_history AS (
    SELECT id AS campaign_id, title, target_segment, sms_text, model_used, created_at_utc
    FROM campaigns
    WHERE tenant_id = ?
)
"""

SCHEMA_GUIDE_FOR_LLM = """
Tu as accès en LECTURE SEULE aux 5 vues virtuelles SQL déjà filtrées sur la plateforme active :
1. `players` (profil complet des joueurs) :
   player_ref, age, gender, region, primary_device, subscription_tenure_months,
   favourite_sport, preferred_bet_type, betting_profile (valeurs : 'Casual', 'High-Roller', 'Regular' — PAS 'VIP'), game_genre_preference,
   avg_betting_odds, betting_win_rate, responsible_gambling_flag (0=normal, 1=protégé RG),
   bets_placed_total, avg_bet_usd, total_stake_usd, total_gain_usd, total_ggr,
   payment_method, payment_failures, days_since_last_activity (jours depuis dernière activité : <=7 actif 7j, <=30 actif 30j, >60 inactif),
   gaming_sessions_per_week, loyalty_points, satisfaction_score, churn (0/1), casino_share_ratio (0 à 1).
2. `churn_scores` (prédictions ML anti-churn & personas) :
   player_ref, persona (valeurs : 'VIP / High-Rollers à Sécuriser', 'Parieurs Sportifs Fidèles', 'Parieurs Sportifs Volatils (À Fidéliser)', 'Passionnés Casino & Crash Games'), risk_level ('Faible','Modéré','Critique'), churn_risk_pct,
   avg_bet_usd, total_stake_usd, days_since_last_activity, payment_failures,
   payment_method, responsible_gambling_flag (0/1), scored_at_utc.
   ASTUCE : pour les VIP, filtre `churn_scores WHERE persona LIKE '%VIP%'` (ou `players WHERE betting_profile = 'High-Roller'`).
3. `events` (événements temps réel s'il y en a) :
   player_ref, event_type, vertical, amount_usd, payment_method, event_status, event_at_utc.
4. `matches_live` (matchs et cotes The Odds API) :
   external_match_id, competition, home_team, away_team, kickoff_at_utc, match_status ('upcoming','live','finished'), odd_1, odd_x, odd_2.
5. `campaigns_history` (campagnes déjà générées) :
   campaign_id, title, target_segment, sms_text, model_used, created_at_utc.

Règles strictes :
- Une seule requête commençant par SELECT (jamais de WITH, INSERT, UPDATE, DELETE, DROP, ni de table brute).
- Syntaxe compatible SQLite ET PostgreSQL : pour arrondir, écris toujours `ROUND(CAST(expr AS NUMERIC), 2)` (jamais `ROUND(real, int)`).
- Utilise des alias clairs en snake_case et arrondis avec ROUND(..., 2).
- Ajoute LIMIT 20 (ou moins) pour les classements et listes.
"""


class SqlPlanDraft(BaseModel):
    """Plan SQL généré par l'IA pour répondre à la question."""

    sql_query: str = Field(..., min_length=6, max_length=1500)
    explanation_goal: str = Field(default="", max_length=240)


class KpiCard(BaseModel):
    """Petite carte chiffre affichée dans la bulle de réponse du chat."""

    label: str = Field(..., max_length=48)
    value: str = Field(..., max_length=32)
    sub: str = Field(default="", max_length=48)


class AnalystAnswerDraft(BaseModel):
    """Réponse finale claire et chiffrée rédigée à partir des vrais résultats SQL."""

    answer_text: str = Field(..., min_length=5, max_length=1200)
    kpi_cards: list[KpiCard] = Field(default_factory=list, max_length=3)


class SqlSecurityError(ValueError):
    """Levée dès qu'une requête SQL enfreint les garde-fous de sécurité."""


def _strip_single_quoted_literals(sql_text: str) -> str:
    """Remplace les chaînes entre apostrophes par des espaces pour l'analyse de tokens."""
    return re.sub(r"'(?:''|[^'])*'", "''", sql_text)


def validate_and_scope_readonly_sql(raw_sql: str) -> str:
    """Valide une requête SELECT unique et retourne la version sécurisée avec LIMIT."""
    if not raw_sql or not raw_sql.strip():
        raise SqlSecurityError("Requête SQL vide.")

    cleaned = raw_sql.strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()

    if not cleaned:
        raise SqlSecurityError("Requête SQL vide.")

    if "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        raise SqlSecurityError("Commentaires SQL interdits.")

    without_strings = _strip_single_quoted_literals(cleaned)
    if ";" in without_strings:
        raise SqlSecurityError("Une seule requête SELECT est autorisée.")

    if not re.match(r"^\s*select\b", without_strings, flags=re.IGNORECASE):
        raise SqlSecurityError("Seules les requêtes SELECT sont autorisées.")

    tokens = set(re.findall(r"\b[a-z_][a-z0-9_]*\b", without_strings.lower()))
    forbidden_kw = sorted(tokens & _FORBIDDEN_SQL_KEYWORDS)
    if forbidden_kw:
        raise SqlSecurityError(f"Mot-clé SQL interdit : {forbidden_kw[0]}.")

    forbidden_tbl = sorted(tokens & _FORBIDDEN_RAW_TABLES)
    if forbidden_tbl:
        raise SqlSecurityError(f"Accès à la table brute interdit : {forbidden_tbl[0]}.")

    # Vérifie que toute table référencée après FROM ou JOIN appartient à la liste blanche.
    referenced_sources = re.findall(
        r"\b(?:from|join)\s+([a-z_][a-z0-9_\.]*)",
        without_strings,
        flags=re.IGNORECASE,
    )
    for source_name in referenced_sources:
        normalized = source_name.lower().strip()
        if normalized not in ALLOWED_VIRTUAL_VIEWS:
            raise SqlSecurityError(
                f"Source SQL non autorisée : '{source_name}'. "
                f"Autorisées : {sorted(ALLOWED_VIRTUAL_VIEWS)}."
            )

    if not re.search(r"\blimit\s+\d+\b", without_strings, flags=re.IGNORECASE):
        cleaned = f"{cleaned} LIMIT 50"

    return cleaned


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value)
    return False


def _safe_float(value: Any) -> float | None:
    if _is_missing(value):
        return None
    try:
        num = float(value)
        return None if math.isnan(num) else num
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any, default: int = 0) -> int:
    if _is_missing(value):
        return default
    try:
        num = float(value)
        return default if math.isnan(num) else int(num)
    except (TypeError, ValueError):
        return default


def _safe_str(value: Any) -> str | None:
    if _is_missing(value):
        return None
    text = str(value).strip()
    return text or None


def sync_tenant_player_profiles(
    db_target: str | Path,
    tenant_slug: str,
    dataset_path: Path | None = None,
    force: bool = False,
) -> int:
    """Remplit la table `player_profiles` depuis le CSV de la plateforme si elle est vide."""
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id, slug FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        tenant_id = str(tenant["id"])

        existing_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM player_profiles WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()["cnt"]
        if existing_count > 0 and not force:
            return int(existing_count)

    resolved_path = dataset_path
    if resolved_path is None:
        try:
            resolved_path = resolve_tenant_dataset_path(clean_slug)
        except CollectorError:
            return 0

    if not resolved_path.exists():
        return 0

    import pandas as pd

    df = pd.read_csv(resolved_path)
    if df.empty:
        return 0

    now_iso = datetime.now(timezone.utc).isoformat()
    rows_to_insert: list[tuple[Any, ...]] = []

    has_eur_avg = "avg_bet_amount_eur" in df.columns
    has_eur_stake = "total_stake_eur" in df.columns
    has_eur_gain = "total_gain_eur" in df.columns

    for idx, row in enumerate(df.to_dict(orient="records")):
        player_ref = _safe_str(row.get("user_id")) or _safe_str(row.get("player_ref")) or f"P-{idx + 1}"
        raw_rg = str(row.get("responsible_gambling_flag", "no")).strip().lower()
        rg_flag = 1 if raw_rg in {"yes", "1", "true", "oui"} else 0
        raw_churn = _safe_int(row.get("churn"), default=0)

        rows_to_insert.append(
            (
                f"pf_{tenant_id[:8]}_{player_ref}",
                tenant_id,
                player_ref,
                _safe_float(row.get("age")),
                _safe_str(row.get("gender")),
                _safe_str(row.get("region")),
                _safe_str(row.get("primary_device")),
                _safe_float(row.get("subscription_tenure_months")),
                _safe_str(row.get("favourite_sport")),
                _safe_str(row.get("preferred_bet_type")),
                _safe_str(row.get("betting_profile")),
                _safe_str(row.get("game_genre_preference")),
                _safe_float(row.get("avg_betting_odds")),
                _safe_float(row.get("betting_win_rate")),
                rg_flag,
                _safe_float(row.get("bets_placed_total")),
                _safe_float(row.get("avg_bet_amount_eur") if has_eur_avg else row.get("avg_bet_usd")),
                _safe_float(row.get("total_stake_eur") if has_eur_stake else row.get("total_stake_usd")),
                _safe_float(row.get("total_gain_eur") if has_eur_gain else row.get("total_gain_usd")),
                _safe_float(row.get("total_ggr")),
                _safe_str(row.get("payment_method")),
                _safe_int(row.get("payment_failures"), default=0),
                _safe_float(row.get("days_since_last_activity")),
                _safe_float(row.get("gaming_sessions_per_week")),
                _safe_float(row.get("loyalty_points")),
                _safe_float(row.get("satisfaction_score")),
                1 if raw_churn else 0,
                _safe_float(row.get("casino_share_ratio")),
                now_iso,
            )
        )

    # Dédupliquer sur player_ref (dernière occurrence) pour éviter tout conflit dans un INSERT multi-lignes.
    deduped: dict[str, tuple[Any, ...]] = {}
    for row_tuple in rows_to_insert:
        deduped[str(row_tuple[2])] = row_tuple
    unique_rows = list(deduped.values())

    is_postgres = normalize_database_url(db_target).startswith("postgresql")
    chunk_size = 200 if is_postgres else 30
    row_placeholders = "(" + ", ".join(["?"] * 29) + ")"
    insert_prefix = """
        INSERT INTO player_profiles (
            id, tenant_id, player_ref, age, gender, region, primary_device,
            subscription_tenure_months, favourite_sport, preferred_bet_type,
            betting_profile, game_genre_preference, avg_betting_odds,
            betting_win_rate, responsible_gambling_flag, bets_placed_total,
            avg_bet_usd, total_stake_usd, total_gain_usd, total_ggr,
            payment_method, payment_failures, days_since_last_activity,
            gaming_sessions_per_week, loyalty_points, satisfaction_score,
            churn, casino_share_ratio, synced_at_utc
        ) VALUES
    """
    upsert_suffix = """
        ON CONFLICT (tenant_id, player_ref) DO UPDATE SET
            days_since_last_activity = excluded.days_since_last_activity,
            favourite_sport = excluded.favourite_sport,
            game_genre_preference = excluded.game_genre_preference,
            total_stake_usd = excluded.total_stake_usd,
            total_gain_usd = excluded.total_gain_usd,
            total_ggr = excluded.total_ggr,
            responsible_gambling_flag = excluded.responsible_gambling_flag,
            satisfaction_score = excluded.satisfaction_score,
            payment_failures = excluded.payment_failures,
            churn = excluded.churn,
            synced_at_utc = excluded.synced_at_utc
    """

    with get_connection(db_target) as conn:
        if force:
            conn.execute("DELETE FROM player_profiles WHERE tenant_id = ?", (tenant_id,))
        for start in range(0, len(unique_rows), chunk_size):
            batch = unique_rows[start : start + chunk_size]
            values_sql = ", ".join([row_placeholders] * len(batch))
            flat_params: list[Any] = []
            for item in batch:
                flat_params.extend(item)
            conn.execute(f"{insert_prefix} {values_sql} {upsert_suffix}", flat_params)
        conn.commit()
        final_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM player_profiles WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()["cnt"]

    return int(final_count)


def _rewrite_postgres_round(sql: str) -> str:
    """Réécrit ROUND(expr, n) en ROUND(CAST(expr AS NUMERIC), n) pour PostgreSQL."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        # Préserver les littéraux SQL entre apostrophes sans rien réécrire à l'intérieur.
        if ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(sql[i:j])
            i = j
            continue

        # Repérer un appel de fonction ROUND( (en dehors d'un identifiant plus long).
        if (
            sql[i : i + 5].upper() == "ROUND"
            and (i == 0 or not (sql[i - 1].isalnum() or sql[i - 1] == "_"))
        ):
            k = i + 5
            while k < n and sql[k].isspace():
                k += 1
            if k < n and sql[k] == "(":
                depth = 1
                pos = k + 1
                top_comma = -1
                in_quote = False
                while pos < n and depth > 0:
                    c = sql[pos]
                    if in_quote:
                        if c == "'":
                            if pos + 1 < n and sql[pos + 1] == "'":
                                pos += 2
                                continue
                            in_quote = False
                    else:
                        if c == "'":
                            in_quote = True
                        elif c == "(":
                            depth += 1
                        elif c == ")":
                            depth -= 1
                        elif c == "," and depth == 1 and top_comma == -1:
                            top_comma = pos
                    pos += 1
                if depth == 0 and top_comma != -1:
                    inner_expr = sql[k + 1 : top_comma].strip()
                    scale_arg = sql[top_comma + 1 : pos - 1].strip()
                    rewritten_inner = _rewrite_postgres_round(inner_expr)
                    if re.match(r"^cast\s*\(.*\bas\s+numeric\s*\)$", rewritten_inner, flags=re.IGNORECASE):
                        out.append(f"ROUND({rewritten_inner}, {scale_arg})")
                    else:
                        out.append(f"ROUND(CAST({rewritten_inner} AS NUMERIC), {scale_arg})")
                    i = pos
                    continue

        out.append(ch)
        i += 1
    return "".join(out)


def execute_readonly_query(
    db_target: str | Path,
    tenant_id: str,
    raw_sql: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Valide puis exécute la requête SELECT dans le périmètre strict du tenant_id."""
    scoped_select = validate_and_scope_readonly_sql(raw_sql)
    exec_select = (
        _rewrite_postgres_round(scoped_select)
        if normalize_database_url(db_target).startswith("postgresql")
        else scoped_select
    )
    full_sql = f"{_TENANT_CTES_SQL}{exec_select}"
    params = (tenant_id, tenant_id, tenant_id, tenant_id, tenant_id)

    with get_connection(db_target) as conn:
        rows = conn.execute(full_sql, params).fetchall()

    result_rows = [dict(r) for r in rows]
    return exec_select, result_rows


def _is_v2_categories_question(question: str) -> bool:
    """Détecte une demande de classement des joueurs selon les catégories/personas ML de la V2."""
    low = (question or "").strip().lower()
    if not low:
        return False
    # Exclure les requêtes ciblant explicitement un match, un sport précis, une région ou un mode de paiement.
    if re.search(r"\b(match|cote|odd|score|direct|live|moyen de paiement|payment|région|region|ville)\b", low):
        return False
    if re.search(r"\b(classe|classer|classement|catégor|categor|segment|personas?|répart|repart|groupe|type de joueur|types de joueurs)\b", low):
        if re.search(r"\b(joueur|joueurs|parieur|parieurs|client|clients|player|players|utilisateur|user|profil|profile|v2|base|dataset|tous)\b", low):
            return True
    return False


def _answer_v2_player_categories(
    db_target: str | Path,
    tenant_id: str,
    tenant_name: str,
    language: str,
) -> dict[str, Any]:
    """Classe les joueurs selon les 4 catégories ML V2 (personas K-Means + risque churn)."""
    is_en = language == "en"
    sql_personas = (
        "SELECT persona AS categorie, "
        "COUNT(*) AS joueurs, "
        "ROUND(CAST(AVG(COALESCE(churn_risk_pct, 0)) AS NUMERIC), 1) AS risque_moyen_pct, "
        "SUM(CASE WHEN risk_level = 'Critique' THEN 1 ELSE 0 END) AS critique, "
        "SUM(CASE WHEN risk_level = 'Modéré' THEN 1 ELSE 0 END) AS modere, "
        "SUM(CASE WHEN risk_level = 'Faible' THEN 1 ELSE 0 END) AS faible, "
        "SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END) AS proteges_rg, "
        "ROUND(CAST(AVG(COALESCE(total_stake_usd, 0)) AS NUMERIC), 2) AS mise_moy_usd "
        "FROM churn_scores "
        "GROUP BY persona "
        "ORDER BY joueurs DESC LIMIT 10"
    )
    scoped, rows = execute_readonly_query(db_target, tenant_id, sql_personas)
    used_churn_model = len(rows) > 0

    if not used_churn_model:
        sql_profiles = (
            "SELECT COALESCE(betting_profile, 'Non classé') AS categorie, "
            "COUNT(*) AS joueurs, "
            "SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END) AS proteges_rg, "
            "ROUND(CAST(AVG(COALESCE(total_stake_usd, 0)) AS NUMERIC), 2) AS mise_moy_usd "
            "FROM players "
            "GROUP BY betting_profile "
            "ORDER BY joueurs DESC LIMIT 10"
        )
        scoped, rows = execute_readonly_query(db_target, tenant_id, sql_profiles)

    total_players = sum(_safe_int(r.get("joueurs")) for r in rows)
    total_rg = sum(_safe_int(r.get("proteges_rg")) for r in rows)
    total_crit = sum(_safe_int(r.get("critique")) for r in rows)

    if not rows:
        text = (
            f"No player data available yet for {tenant_name}. Import a CSV file in Settings first."
            if is_en
            else f"Aucune donnée joueur n'est encore chargée pour {tenant_name}. Importe d'abord un fichier CSV dans Réglages."
        )
        cards = [KpiCard(label="Players" if is_en else "Joueurs", value="0").model_dump()]
        return {"answer_text": text, "kpi_cards": cards, "sql_executed": scoped, "rows": []}

    lines: list[str] = []
    if used_churn_model:
        intro = (
            f"Here is the V2 ML player classification (K-Means personas & churn risk) for **{tenant_name}** ({total_players:,} players):".replace(",", " ")
            if is_en
            else f"Voici le classement des joueurs de **{tenant_name}** selon les catégories du modèle V2 (K-Means & risque de churn, {total_players:,} joueurs) :".replace(",", " ")
        )
        for r in rows:
            cat = str(r.get("categorie") or "Autre")
            cnt = _safe_int(r.get("joueurs"))
            pct = round((cnt / total_players) * 100.0, 1) if total_players else 0.0
            risk = float(r.get("risque_moyen_pct") or 0.0)
            crit = _safe_int(r.get("critique"))
            rg = _safe_int(r.get("proteges_rg"))
            stake = float(r.get("mise_moy_usd") or 0.0)
            if is_en:
                lines.append(
                    f"- **{cat}** : {cnt:,} players ({pct}%) · avg risk {risk:.1f}% · {crit} critical · {rg} RG excluded · avg stake ${stake:,.2f}".replace(",", " ")
                )
            else:
                lines.append(
                    f"- **{cat}** : {cnt:,} joueurs ({pct}%) · risque moyen {risk:.1f}% · {crit} critiques · {rg} exclus RG · mise moy. {stake:,.2f} $".replace(",", " ")
                )
    else:
        intro = (
            f"Here is the player breakdown by betting profile for **{tenant_name}** ({total_players:,} players; run the churn model to unlock the 4 V2 K-Means personas):".replace(",", " ")
            if is_en
            else f"Voici la répartition par profil de pari sur **{tenant_name}** ({total_players:,} joueurs). Le modèle Churn V2 n'est pas encore entraîné, donc les 4 personas K-Means arriveront dès son exécution :".replace(",", " ")
        )
        for r in rows:
            cat = str(r.get("categorie") or "Non classé")
            cnt = _safe_int(r.get("joueurs"))
            pct = round((cnt / total_players) * 100.0, 1) if total_players else 0.0
            rg = _safe_int(r.get("proteges_rg"))
            stake = float(r.get("mise_moy_usd") or 0.0)
            if is_en:
                lines.append(f"- **{cat}** : {cnt:,} players ({pct}%) · {rg} RG excluded · avg stake ${stake:,.2f}".replace(",", " "))
            else:
                lines.append(f"- **{cat}** : {cnt:,} joueurs ({pct}%) · {rg} exclus RG · mise moy. {stake:,.2f} $".replace(",", " "))

    text = f"{intro}\n\n" + "\n".join(lines)
    top_cat = str(rows[0].get("categorie") or "—")
    top_cnt = _safe_int(rows[0].get("joueurs"))
    cards = [
        KpiCard(
            label="Total Players" if is_en else "Joueurs classés",
            value=f"{total_players:,}".replace(",", " "),
            sub=f"{len(rows)} {'categories' if is_en else 'catégories'}",
        ).model_dump(),
        KpiCard(
            label="Top Category" if is_en else "Catégorie principale",
            value=f"{top_cnt:,}".replace(",", " "),
            sub=top_cat[:28],
        ).model_dump(),
        (
            KpiCard(
                label="Critical Churn" if is_en else "Risque critique",
                value=str(total_crit),
                sub=f"{total_rg} RG",
            ).model_dump()
            if used_churn_model
            else KpiCard(
                label="RG Protected" if is_en else "Exclus RG",
                value=str(total_rg),
                sub=f"/{total_players}",
            ).model_dump()
        ),
    ]
    return {"answer_text": text, "kpi_cards": cards, "sql_executed": scoped, "rows": rows}


def _deterministic_sql_fallback(
    db_target: str | Path,
    tenant_id: str,
    tenant_name: str,
    question: str,
    language: str,
) -> dict[str, Any]:
    """Répond avec de vrais chiffres SQL si Gemini est indisponible ou hors-ligne."""
    q_low = (question or "").lower()
    is_en = language == "en"

    if _is_v2_categories_question(question):
        return _answer_v2_player_categories(db_target, tenant_id, tenant_name, language)

    if any(w in q_low for w in ("match", "cote", "odd", "direct", "live", "fixture", "arsenal", "liverpool")):
        sql = (
            "SELECT competition, home_team, away_team, match_status, "
            "odd_1, odd_x, odd_2 FROM matches_live "
            "ORDER BY CASE WHEN match_status = 'live' THEN 0 ELSE 1 END, kickoff_at_utc ASC LIMIT 10"
        )
        scoped, rows = execute_readonly_query(db_target, tenant_id, sql)
        live_n = sum(1 for r in rows if str(r.get("match_status") or "").lower() == "live")
        if rows:
            preview = ", ".join(f"{r['home_team']} vs {r['away_team']} ({r['match_status']})" for r in rows[:3])
            text = (
                f"Found {len(rows)} upcoming/live matches for {tenant_name} ({live_n} live): {preview}."
                if is_en
                else f"Voici {len(rows)} matchs trouvés pour {tenant_name} ({live_n} en direct) : {preview}."
            )
        else:
            text = (
                f"No cached matches yet for {tenant_name}. Sync The Odds API first."
                if is_en
                else f"Aucun match en cache pour {tenant_name}. Lancez d'abord une synchro The Odds API."
            )
        cards = [
            KpiCard(label="Matches" if is_en else "Matchs", value=str(len(rows)), sub="Cache SQL"),
            KpiCard(label="Live" if is_en else "En direct", value=str(live_n)),
            KpiCard(label="Source", value="The Odds", sub="Mode Éco" if not is_en else "Eco Mode"),
        ]
        return {"answer_text": text, "kpi_cards": [c.model_dump() for c in cards], "sql_executed": scoped, "rows": rows}

    if any(w in q_low for w in ("sport", "misé", "mise", "bet", "jeu", "game", "aviator", "casino", "crash")):
        sql = (
            "SELECT COALESCE(favourite_sport, 'N/A') AS sport, COUNT(*) AS players_count, "
            "ROUND(CAST(SUM(COALESCE(total_stake_usd, 0)) AS NUMERIC), 2) AS total_stake "
            "FROM players GROUP BY favourite_sport ORDER BY total_stake DESC LIMIT 5"
        )
        scoped, rows = execute_readonly_query(db_target, tenant_id, sql)
        total_stake = sum(float(r.get("total_stake") or 0) for r in rows) or 1.0
        cards: list[KpiCard] = []
        for r in rows[:3]:
            pct = round((float(r.get("total_stake") or 0) / total_stake) * 100.0, 1)
            cards.append(
                KpiCard(
                    label=str(r.get("sport") or "Sport"),
                    value=f"{pct} %",
                    sub=f"{int(r.get('players_count') or 0)} {'players' if is_en else 'joueurs'}",
                )
            )
        top_line = ", ".join(f"{r['sport']} ({int(r['players_count'])})" for r in rows[:3])
        text = (
            f"Top wagered sports on {tenant_name} (real SQL data): {top_line}."
            if is_en
            else f"Voici les sports les plus misés sur {tenant_name} (chiffres SQL réels) : {top_line}."
        )
        return {"answer_text": text, "kpi_cards": [c.model_dump() for c in cards], "sql_executed": scoped, "rows": rows}

    if any(w in q_low for w in ("actif", "active", "inactif", "inactive", "dormant", "rg", "protég", "risque", "risk", "churn")):
        sql = (
            "SELECT COUNT(*) AS total_players, "
            "SUM(CASE WHEN days_since_last_activity <= 30 THEN 1 ELSE 0 END) AS active_30d, "
            "SUM(CASE WHEN days_since_last_activity > 60 THEN 1 ELSE 0 END) AS inactive_60d, "
            "SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END) AS rg_protected "
            "FROM players"
        )
        scoped, rows = execute_readonly_query(db_target, tenant_id, sql)
        r = rows[0] if rows else {}
        total_p = _safe_int(r.get("total_players"))
        active_30 = _safe_int(r.get("active_30d"))
        inactive_60 = _safe_int(r.get("inactive_60d"))
        rg_p = _safe_int(r.get("rg_protected"))
        text = (
            f"For {tenant_name}: {total_p} players total — {active_30} active (≤30 days), {inactive_60} inactive (>60 days), and {rg_p} RG protected."
            if is_en
            else f"Sur {tenant_name} : {total_p} joueurs au total — {active_30} actifs (≤30 jours), {inactive_60} inactifs (>60 jours), et {rg_p} protégés RG."
        )
        cards = [
            KpiCard(label="Active ≤30d" if is_en else "Actifs ≤30j", value=str(active_30)),
            KpiCard(label="Inactive >60d" if is_en else "Inactifs >60j", value=str(inactive_60)),
            KpiCard(label="RG Protected" if is_en else "Protégés RG", value=str(rg_p), sub=f"/{total_p}"),
        ]
        return {"answer_text": text, "kpi_cards": [c.model_dump() for c in cards], "sql_executed": scoped, "rows": rows}

    # Bilan global par défaut (vrais chiffres joueurs + churn + RG).
    sql = (
        "SELECT COUNT(*) AS total_players, "
        "SUM(CASE WHEN days_since_last_activity <= 30 THEN 1 ELSE 0 END) AS active_30d, "
        "SUM(CASE WHEN responsible_gambling_flag = 1 THEN 1 ELSE 0 END) AS rg_protected, "
        "ROUND(CAST(AVG(COALESCE(avg_bet_usd, 0)) AS NUMERIC), 2) AS avg_bet, "
        "ROUND(CAST(SUM(COALESCE(total_stake_usd, 0)) AS NUMERIC), 2) AS total_stake "
        "FROM players"
    )
    scoped, rows = execute_readonly_query(db_target, tenant_id, sql)
    r = rows[0] if rows else {}
    total_p = _safe_int(r.get("total_players"))
    active_30 = _safe_int(r.get("active_30d"))
    rg_p = _safe_int(r.get("rg_protected"))
    avg_b = float(r.get("avg_bet") or 0.0)
    text = (
        f"Overview for {tenant_name}: {total_p} players ({active_30} active in the last 30 days, {rg_p} RG protected, average bet {avg_b:.2f})."
        if is_en
        else f"Aperçu réel pour {tenant_name} : {total_p} joueurs ({active_30} actifs ces 30 derniers jours, {rg_p} protégés RG, mise moyenne {avg_b:.2f})."
    )
    cards = [
        KpiCard(label="Players" if is_en else "Joueurs", value=str(total_p)),
        KpiCard(label="Active ≤30d" if is_en else "Actifs ≤30j", value=str(active_30)),
        KpiCard(label="RG Excluded" if is_en else "Exclus RG", value=str(rg_p)),
    ]
    return {"answer_text": text, "kpi_cards": [c.model_dump() for c in cards], "sql_executed": scoped, "rows": rows}


def _format_cell(val: Any) -> str:
    if val is None:
        return "—"
    if isinstance(val, float):
        return f"{val:,.2f}".replace(",", " ")
    return str(val)


def _human_label(col_name: str) -> str:
    return col_name.replace("_", " ").strip().capitalize()


def _format_rows_human_readable(
    rows: list[dict[str, Any]],
    tenant_name: str,
    language: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Formate les vraies lignes SQL en réponse claire sans jamais masquer les valeurs."""
    is_en = language == "en"
    if not rows:
        empty_msg = (
            f"No matching records found for {tenant_name}."
            if is_en
            else f"Aucun enregistrement correspondant trouvé pour {tenant_name}."
        )
        return empty_msg, [KpiCard(label="Results" if is_en else "Résultats", value="0").model_dump()]

    # Construit des cartes KPI directement depuis les 3 premières colonnes de la 1re ligne.
    first = rows[0]
    cards: list[KpiCard] = []
    for col, val in list(first.items())[:3]:
        cards.append(KpiCard(label=_human_label(col)[:40], value=_format_cell(val)[:30]))

    if len(rows) == 1:
        details = ", ".join(f"{_human_label(k)} : {_format_cell(v)}" for k, v in first.items())
        text = (
            f"Exact result for {tenant_name} — {details}."
            if is_en
            else f"Résultat exact pour {tenant_name} — {details}."
        )
        return text, [c.model_dump() for c in cards]

    # Plusieurs lignes : aperçu des 3 premières + tableau complet dans `rows`.
    preview_lines = []
    for r in rows[:3]:
        summary = " · ".join(f"{_format_cell(v)}" for v in list(r.values())[:3])
        preview_lines.append(summary)
    text = (
        f"Found {len(rows)} results for {tenant_name} ({' | '.join(preview_lines)})."
        if is_en
        else f"Voici les {len(rows)} résultats pour {tenant_name} ({' | '.join(preview_lines)})."
    )
    return text, [c.model_dump() for c in cards]


def answer_open_question(
    db_target: str | Path,
    tenant_slug: str,
    question: str,
    language: str = "fr",
    settings: Settings | None = None,
    dataset_path_override: Path | None = None,
    llm_fn: Callable[..., Any] | None = None,
    history_text: str = "",
    pregenerated_sql: str | None = None,
    sports_live_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Répond à toute question libre en utilisant des requêtes SQL lecture seule isolées (+ API-Football si fourni)."""
    clean_slug = tenant_slug.strip().lower()
    active_settings = settings or get_settings()
    now_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id, slug, name FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        tenant_id = str(tenant["id"])
        tenant_name = str(tenant["name"])

    # Garantit que la table player_profiles est chargée si un dataset existe.
    sync_tenant_player_profiles(db_target, clean_slug, dataset_path=dataset_path_override)

    # Chemin rapide déterministe pour le classement V2 des joueurs (4 personas K-Means + risque churn).
    if _is_v2_categories_question(question):
        return _answer_v2_player_categories(db_target, tenant_id, tenant_name, language)

    effective_llm = llm_fn or generate_structured_output
    use_live_llm = llm_fn is not None or bool(active_settings.gemini_api_key)

    if not use_live_llm:
        return _deterministic_sql_fallback(db_target, tenant_id, tenant_name, question, language)

    # Étape 1 : réutiliser le SQL déjà produit en 1 passe, sinon demander à Gemini.
    scoped_sql: str | None = None
    rows: list[dict[str, Any]] = []
    if pregenerated_sql and pregenerated_sql.strip():
        try:
            scoped_sql, rows = execute_readonly_query(db_target, tenant_id, pregenerated_sql.strip())
        except Exception as exc:
            logger.warning("SQL pré-généré invalide (%s) — régénération.", exc)

    if scoped_sql is None:
        try:
            sql_plan, _model_sql = effective_llm(
                user_prompt=(
                    f"Date/heure actuelle : {now_utc_str}\n"
                    f"Plateforme active : {tenant_name}\n"
                    f"Historique récent :\n{history_text or '(aucun)'}\n\n"
                    f"Question du marketeur : {question}\n"
                    "Produis une requête SELECT exacte pour répondre à cette question. "
                    "Pour un « prochain » événement, filtre kickoff_at_utc >= '"
                    f"{now_utc_str.replace(' UTC', '')}'."
                ),
                system_prompt=(
                    "Tu es un Data Analyst SQL expert et rigoureux. "
                    "Tu n'écris QUE des requêtes SELECT strictement valides sur les 5 vues virtuelles.\n"
                    + SCHEMA_GUIDE_FOR_LLM
                ),
                response_schema=SqlPlanDraft,
                temperature=0.0,
                use_prod_fallback=False,
                settings=active_settings,
                max_models=2,
            )
            scoped_sql, rows = execute_readonly_query(db_target, tenant_id, sql_plan.sql_query)
        except Exception as exc:
            logger.warning("Analyst SQL fallback déterministe (%s)", exc)
            return _deterministic_sql_fallback(db_target, tenant_id, tenant_name, question, language)

    # Étape 2 : reformuler les vrais chiffres SQL + contexte temps réel API-Football (max_models=1 = rapide !).
    try:
        lang_label = "anglais simple et clair" if language == "en" else "français simple et clair"
        preview_rows = rows[:15]
        live_block = ""
        if sports_live_context:
            live_block = (
                f"\nDonnées FOOTBALL TEMPS RÉEL (API-Football, fiables à la minute) :\n"
                f"{sports_live_context}\n"
            )
        draft, model_used = effective_llm(
            user_prompt=(
                f"Date/heure actuelle : {now_utc_str}\n"
                f"Plateforme : {tenant_name}\n"
                f"Historique récent :\n{history_text or '(aucun)'}\n"
                f"Question : {question}\n"
                f"Requête SQL exécutée : {scoped_sql}\n"
                f"Résultats réels SQL ({len(rows)} lignes) : {preview_rows}\n"
                f"{live_block}\n"
                f"Rédige une réponse exacte et directe en {lang_label}.\n"
                "- N'invente AUCUN chiffre ni nom absent des résultats.\n"
                "- Réponds à TOUTES les sous-questions posées (si une info manque, ex: chrono d'un match de cricket/basket ou compos foot pas encore publiées, dis-le clairement).\n"
                "- Cites les valeurs exactes (ex: identifiant player_ref SUB-XXXXX, mise, minute exacte, temps restant, score)."
            ),
            system_prompt=(
                "Tu es Kora, l'assistant marketing et data analyst pour plateformes de paris sportifs. "
                "Donne des réponses claires et exactes à partir des chiffres réels. "
                "Commence par une phrase directe, puis utilise des puces Markdown (`- **Titre** : valeur`) dès qu'il y a plusieurs éléments. "
                "Écris dans un français (ou anglais) naturel sans chiasme, sans tricolon, sans phrases hachées en rafale, sans queue de phrase en « -ant » et sans tournure « ce n'est pas X, c'est Y ». "
                "Ajoute jusqu'à 3 cartes KPI compactes."
            ),
            response_schema=AnalystAnswerDraft,
            temperature=0.1,
            use_prod_fallback=False,
            settings=active_settings,
            max_models=1,
        )
        return {
            "answer_text": draft.answer_text,
            "kpi_cards": [c.model_dump() for c in draft.kpi_cards[:3]],
            "sql_executed": scoped_sql,
            "rows": rows[:10],
            "model_used": model_used,
        }
    except Exception as exc:
        logger.warning("Reformulation Analyst fallback humain (%s)", exc)
        fallback_text, fallback_cards = _format_rows_human_readable(rows, tenant_name, language)
        return {
            "answer_text": fallback_text,
            "kpi_cards": fallback_cards,
            "sql_executed": scoped_sql,
            "rows": rows[:10],
        }
