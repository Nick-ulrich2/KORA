"""Orchestrateur conversationnel rapide, intelligent et structuré (Kora V3, FR / EN).

Principes :
1. Mémoire longue (20 derniers messages) pour des résumés fidèles et des suivis cohérents.
2. Connaissance exacte des **38 variables du CSV** (dont **26 dans la vue SQL `players`**) :
   les questions sur le schéma / features / résumé / langue sont traitées en `general`
   (ZÉRO requête SQL parasite !).
3. Auto-détection de la langue du message (FR/EN) + réponses structurées en Markdown
   (1 phrase directe puis puces propres par thème).
4. API-Football temps réel + cache Odds protégé (15 min).
5. Campagnes lancées depuis le chat : rapides (< 15s : `use_prod_fallback=False`,
   7 garde-fous déterministes QA actifs, `dry_run=True` garanti sans e-mail auto).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from app.agent.analyst import SCHEMA_GUIDE_FOR_LLM, _is_v2_categories_question, answer_open_question
from app.agent.contracts import AgentRunRequest
from app.agent.supervisor import run_autonomous_agent_cycle
from app.ai.client import generate_structured_output
from app.collector.adapters.api_football_adapter import get_live_football_context
from app.core.config import Settings, get_settings
from app.db.database import get_connection
from app.services.collector_service import CollectorError, run_tenant_scrape

logger = logging.getLogger(__name__)

# Vérité terrain vérifiée sur primebet_players_clean.csv (38 colonnes) et la vue SQL `players` (26 colonnes).
DATASET_SCHEMA_FACTS = """
Faits EXACTS sur le dataset joueurs :
- Total CSV complet : **38 variables** (dont 26 exposées dans la vue SQL `players` et 12 variables marketing/session en plus dans le CSV brut).
- **26 colonnes dans la vue SQL `players`**, organisées par thème :
  - Identité & Profil (6) : `player_ref` (`user_id`), `age`, `gender`, `region`, `primary_device`, `subscription_tenure_months`
  - Habitudes de paris & jeux (7) : `favourite_sport`, `preferred_bet_type`, `betting_profile` (`Casual`, `High-Roller`, `Regular`), `game_genre_preference`, `avg_betting_odds`, `betting_win_rate`, `casino_share_ratio`
  - Finance & Paiements (6) : `bets_placed_total`, `avg_bet_usd` (`avg_bet_amount_eur`), `total_stake_usd` (`total_stake_eur`), `total_gain_usd` (`total_gain_eur`), `total_ggr`, `payment_method`, `payment_failures`
  - Activité & Rétention (5) : `days_since_last_activity`, `gaming_sessions_per_week`, `loyalty_points`, `satisfaction_score`, `churn`
  - Jeu Responsable (1) : `responsible_gambling_flag` (0 = éligible, 1 = protégé RG exclu des promos)
- **12 variables supplémentaires dans le CSV brut** (non exposées dans la vue SQL `players`) :
  - Sessions (3) : `avg_gaming_session_mins`, `time_on_site_mins`, `peak_viewing_hour`
  - Marketing & Acquisition (8) : `acquisition_channel`, `acquisition_campaign_type`, `ad_spend_eur`, `ctr`, `conversion_rate`, `roas`, `promo_discount_pct`, `promo_discount_applied`
  - Support (1) : `support_tickets_raised`
"""

_DATASET_META_RE = re.compile(
    r"\b(variable|variables|feature|features|colonne|colonnes|champ|champs|schema|schéma|structure du dataset)\b",
    flags=re.IGNORECASE,
)
_CONVERSATION_META_RE = re.compile(
    r"\b(résumé|resume|résume|summary|recap|récap|récapitule|de quoi on a parlé|cette conversation|nos échanges|reply in english|réponds en français|answer in french|in english please)\b",
    flags=re.IGNORECASE,
)
_IDENTITY_OR_ROLE_RE = re.compile(
    r"(qui es[\s\-]?tu|who are you|présente[\s\-]?toi|presente[\s\-]?toi|introduce yourself|"
    r"c['’]?est quoi kora|what is kora|[àa] quoi sert|what do you do|what can you do|"
    r"que fais[\s\-]?tu|ton r[ôo]le|your role|tu es qui|tu fais quoi)",
    flags=re.IGNORECASE,
)
_EN_MARKERS = re.compile(
    r"\b(how are you|hello|hi|hey|what|which|how many|who|when|where|can you|please|thanks|thank you|"
    r"players|active|inactive|sports|games|matches|odds|launch|prepare|campaign|poster|settings|email|help|doing|summary|english)\b",
    flags=re.IGNORECASE,
)
_FR_MARKERS = re.compile(
    r"\b(bonjour|salut|bonsoir|comment|combien|quel|quels|quelle|quelles|qui|quand|où|merci|"
    r"joueurs|actifs|inactifs|mises|misé|sports|jeux|matchs|cotes|lancer|préparer|prepare|campagne|affiche|réglages|reglages|aide|vas|résumé|resume|variables)\b",
    flags=re.IGNORECASE,
)
_SPORTS_CONTEXT_RE = re.compile(
    r"\b(live|en direct|en cours|temps de jeu|temps restant|minute|score|prochain|next|"
    r"év[èe]nement|event|match|cote|odd|compo|composition|titulaire|lineup|terrain|joueurs sur le terrain|"
    r"football|foot|nba|basket|cricket|big bash|premier league|champions league)\b",
    flags=re.IGNORECASE,
)


class ChatTurnPlan(BaseModel):
    """Routage rapide 1-passe + SQL ou réponse directe."""

    intent: Literal["analytics", "campaign", "hybrid", "general"] = "analytics"
    direct_reply: str = Field(
        default="",
        max_length=1800,
        description="Rempli uniquement quand intent='general' : réponse naturelle, ordonnée en Markdown.",
    )
    sql_query: str = Field(
        default="",
        max_length=1500,
        description="Rempli si intent='analytics' ou 'hybrid' : une seule requête SELECT valide sur les 5 vues virtuelles.",
    )
    needs_live_sports: bool = False
    wants_live_match: bool = False
    match_query: str = Field(default="", max_length=120)
    target_persona: str = Field(default="ALL", max_length=120)
    risk_scope: Literal["Critique", "Modéré", "at_risk"] = "at_risk"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_DIRECT_CAMPAIGN_RE = re.compile(
    r"^\s*(?:prépare|prepare|lance|lancer|launch|essaie|essayer|try|crée|creer|create|génère|genere|generate)"
    r"\s+(?:une|un|a|le|la|the)?\s*(?:campagne|campaign|pack)\b[^?]*$",
    flags=re.IGNORECASE,
)


def _normalize_target_persona(raw_persona: str | None) -> str:
    """Ramène toute variante renvoyée par Gemini vers l'un des 4 segments exacts ou 'ALL'."""
    raw = (raw_persona or "").strip()
    if not raw:
        return "ALL"
    low = raw.lower()
    if low in {"all", "tous", "toutes", "everyone", "tous les parieurs", "tous les profils", "all players", "all profiles"}:
        return "ALL"
    if "vip" in low or "high-roller" in low or "high roller" in low or "gros parieur" in low:
        return "VIP / High-Rollers à Sécuriser"
    if "casino" in low or "crash" in low or "aviator" in low:
        return "Passionnés Casino & Crash Games"
    if "volatil" in low or "casual" in low:
        return "Parieurs Sportifs Volatils (À Fidéliser)"
    if "fid" in low or "regular" in low or "loyal" in low or "régulier" in low or "regulier" in low:
        return "Parieurs Sportifs Fidèles"
    return "ALL"


def _detect_message_language(message: str, fallback_lang: Literal["fr", "en"]) -> Literal["fr", "en"]:
    text = (message or "").strip()
    if re.search(r"\b(in english|reply in english)\b", text, flags=re.IGNORECASE):
        return "en"
    if re.search(r"\b(en français|en francais|in french)\b", text, flags=re.IGNORECASE):
        return "fr"
    en_hits = len(_EN_MARKERS.findall(text))
    fr_hits = len(_FR_MARKERS.findall(text))
    if en_hits > fr_hits:
        return "en"
    if fr_hits > en_hits:
        return "fr"
    return fallback_lang


def _format_dataset_schema_reply(lang: Literal["fr", "en"]) -> str:
    if lang == "en":
        return (
            "The full player CSV dataset contains **38 variables** in total (**26** exposed directly in the SQL `players` view and **12** extra marketing/session columns in the raw CSV).\n\n"
            "- **Identity & Profile (6)**: `player_ref` (`user_id`), `age`, `gender`, `region`, `primary_device`, `subscription_tenure_months`\n"
            "- **Betting & Games (7)**: `favourite_sport`, `preferred_bet_type`, `betting_profile` (`Casual`, `High-Roller`, `Regular`), `game_genre_preference`, `avg_betting_odds`, `betting_win_rate`, `casino_share_ratio`\n"
            "- **Finance & Payments (7)**: `bets_placed_total`, `avg_bet_usd`, `total_stake_usd`, `total_gain_usd`, `total_ggr`, `payment_method`, `payment_failures`\n"
            "- **Activity & Retention (5)**: `days_since_last_activity`, `gaming_sessions_per_week`, `loyalty_points`, `satisfaction_score`, `churn`\n"
            "- **Responsible Gambling (1)**: `responsible_gambling_flag` (`0` = eligible, `1` = protected/excluded)\n"
            "- **12 extra columns in the raw CSV**: `avg_gaming_session_mins`, `time_on_site_mins`, `peak_viewing_hour`, `acquisition_channel`, `acquisition_campaign_type`, `ad_spend_eur`, `ctr`, `conversion_rate`, `roas`, `promo_discount_pct`, `promo_discount_applied`, `support_tickets_raised`"
        )
    return (
        "Le dataset joueurs complet compte **38 variables** au total (**26** exposées directement dans la vue SQL `players` et **12** variables marketing/session en plus dans le CSV brut).\n\n"
        "- **Identité & Profil (6)** : `player_ref` (`user_id`), `age`, `gender`, `region`, `primary_device`, `subscription_tenure_months`\n"
        "- **Habitudes de paris & jeux (7)** : `favourite_sport`, `preferred_bet_type`, `betting_profile` (`Casual`, `High-Roller`, `Regular`), `game_genre_preference`, `avg_betting_odds`, `betting_win_rate`, `casino_share_ratio`\n"
        "- **Finance & Paiements (7)** : `bets_placed_total`, `avg_bet_usd`, `total_stake_usd`, `total_gain_usd`, `total_ggr`, `payment_method`, `payment_failures`\n"
        "- **Activité & Rétention (5)** : `days_since_last_activity`, `gaming_sessions_per_week`, `loyalty_points`, `satisfaction_score`, `churn`\n"
        "- **Jeu Responsable (1)** : `responsible_gambling_flag` (`0` = éligible, `1` = protégé RG exclu des promos)\n"
        "- **12 variables supplémentaires dans le CSV brut** : `avg_gaming_session_mins`, `time_on_site_mins`, `peak_viewing_hour`, `acquisition_channel`, `acquisition_campaign_type`, `ad_spend_eur`, `ctr`, `conversion_rate`, `roas`, `promo_discount_pct`, `promo_discount_applied`, `support_tickets_raised`"
    )


def _format_offline_summary(history_text: str, lang: Literal["fr", "en"]) -> str:
    if not history_text.strip():
        return (
            "There are no earlier messages in this conversation yet."
            if lang == "en"
            else "Il n'y a pas encore d'autres messages dans cette discussion à résumer."
        )
    user_lines = [
        line.replace("User:", "").strip()
        for line in history_text.splitlines()
        if line.startswith("User:")
    ]
    if not user_lines:
        return (
            "Conversation started, no user questions to summarize yet."
            if lang == "en"
            else "La discussion vient de commencer."
        )
    bullets = "\n".join(f"- {q}" for q in user_lines[-8:])
    header = "Here is a summary of your requests in this conversation:" if lang == "en" else "Voici le résumé ordonné de tes demandes dans cette discussion :"
    return f"{header}\n\n{bullets}"


def _normalize_markdown_reply(text: str) -> str:
    """Corrige les puces collées sur une même ligne afin que le Markdown s'affiche proprement."""
    clean = (text or "").strip()
    if not clean:
        return ""
    clean = re.sub(r"(?<!\n)\s+-\s+\*\*", "\n- **", clean)
    clean = re.sub(r":\s+-\s+", ":\n\n- ", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    return clean


def _format_identity_reply(tenant_name: str, lang: Literal["fr", "en"]) -> str:
    if lang == "en":
        return (
            f"I am **Kora**, the marketing assistant connected to **{tenant_name}**.\n\n"
            f"- **Player answers**: ask simple questions about your active players, inactive bettors or top sports using your real data.\n"
            f"- **Ready campaign packs**: I prepare the poster, a short SMS and the Excel list with protected accounts excluded.\n"
            f"- **You stay in control**: nothing is sent directly to players, you review and approve every campaign."
        )
    return (
        f"Je suis **Kora**, l'assistant marketing dédié à **{tenant_name}**.\n\n"
        f"- **Questions sur vos données** : je réponds avec les vrais chiffres sur vos joueurs actifs, vos absents ou vos sports les plus joués.\n"
        f"- **Préparation de campagnes** : je crée l'affiche, le SMS court et le fichier Excel en écartant les comptes sensibles.\n"
        f"- **Contrôle total** : rien ne part directement vers les joueurs, vous validez chaque envoi."
    )


def _format_campaign_reply(
    deliverables: dict[str, Any] | None,
    tenant_name: str,
    is_en: bool,
    from_cache: bool,
) -> str:
    if not deliverables:
        return (
            "Your campaign pack is ready on the right."
            if is_en
            else "Votre pack campagne est prêt à droite."
        )
    title = str(deliverables.get("title") or ("Featured match campaign" if is_en else "Campagne match phare")).strip()
    segment = str(deliverables.get("target_segment") or ("All eligible players" if is_en else "Tous les profils éligibles")).strip()
    count = int(deliverables.get("exported_targets_count") or 0)
    sms_text = str(deliverables.get("sms_text") or "").strip()

    if is_en:
        intro = (
            f"Here is the ready campaign for **{tenant_name}** (loaded instantly from cache):"
            if from_cache
            else f"I prepared a new campaign for **{tenant_name}**:"
        )
        lines = [
            intro,
            "",
            f"- **Campaign**: {title}",
            f"- **Audience**: {count} eligible players ({segment}, sensitive accounts excluded)",
        ]
        if sms_text:
            lines.append(f"- **Ready SMS**: {sms_text}")
        lines.extend(
            [
                "",
                "Nothing has been sent to players. Open the pack on the right to preview the poster, download the files or click **Receive by email**.",
            ]
        )
        return "\n".join(lines)

    intro = (
        f"Voici la campagne déjà prête pour **{tenant_name}** (chargée depuis le cache) :"
        if from_cache
        else f"J'ai préparé une nouvelle campagne pour **{tenant_name}** :"
    )
    lines = [
        intro,
        "",
        f"- **Campagne** : {title}",
        f"- **Cibles** : {count} joueurs éligibles ({segment}, comptes sensibles exclus)",
    ]
    if sms_text:
        lines.append(f"- **SMS prêt** : {sms_text}")
    lines.extend(
        [
            "",
            "Rien n'est envoyé aux joueurs automatiquement. Consultez le pack à droite pour voir l'affiche, télécharger les fichiers ou cliquer sur **Recevoir par e-mail**.",
        ]
    )
    return "\n".join(lines)


def _general_reply_offline(
    message: str,
    tenant_name: str,
    lang: Literal["fr", "en"],
    history_text: str = "",
) -> str:
    low = (message or "").strip().lower()
    is_en = lang == "en"

    if low in {"clear", "/clear", "reset", "effacer", "vider"}:
        return (
            "To start a fresh conversation, click **+ New conversation** in the left sidebar."
            if is_en
            else "Pour repartir d'une page vide, clique sur **+ Nouvelle discussion** dans la barre de gauche."
        )
    if _IDENTITY_OR_ROLE_RE.search(message or ""):
        return _format_identity_reply(tenant_name, lang)
    if _DATASET_META_RE.search(message or ""):
        return _format_dataset_schema_reply(lang)
    if _CONVERSATION_META_RE.search(message or ""):
        return _format_offline_summary(history_text, lang)
    if any(w in low for w in ("how are you", "how's it going", "doing", "comment tu vas", "ça va", "ca va", "comment vas")):
        return (
            f"Doing great, thanks! Ready to help you analyze **{tenant_name}** or prepare a campaign pack. What would you like to check?"
            if is_en
            else f"Je vais très bien, merci ! Je suis prêt à analyser **{tenant_name}** ou préparer un pack campagne. Par quoi veux-tu commencer ?"
        )
    if any(w in low for w in ("automatique", "automatic", "auto", "planifier", "schedule", "comment faire pour lancer")):
        return (
            "To schedule an automatic campaign:\n\n- Open **Settings** in the left menu\n- Go to **Schedule & Emails**\n- Enable **Autonomous agent**, add recipient emails, choose day/time and click **Save**\n- Click **Test campaign now** anytime to try it immediately"
            if is_en
            else "Pour programmer une campagne automatique :\n\n- Ouvre **Réglages** dans le menu de gauche\n- Va dans **Planification & E-mails**\n- Active **Agent autonome**, ajoute les adresses e-mail, choisis jour/heure puis clique sur **Enregistrer**\n- Clique sur **Tester la campagne maintenant** pour un essai immédiat"
        )
    if any(w in low for w in ("merci", "thank", "thanks")):
        return "You're welcome!" if is_en else "Avec plaisir !"
    return (
        f"Hi! I'm ready for **{tenant_name}**. Ask about active players, VIPs, top sports, live matches, dataset variables, or say **Launch a campaign**."
        if is_en
        else f"Salut ! Je suis prêt pour **{tenant_name}**. Pose une question sur tes joueurs actifs, tes VIP, les sports les plus misés, les matchs en direct, les variables du dataset, ou demande un pack campagne."
    )


def _detect_intent_heuristic(
    message: str,
    tenant_name: str,
    lang: Literal["fr", "en"],
    history_text: str = "",
) -> ChatTurnPlan:
    low = (message or "").strip().lower()
    if low in {"clear", "/clear", "reset", "effacer", "vider"}:
        return ChatTurnPlan(intent="general", direct_reply=_general_reply_offline(message, tenant_name, lang, history_text))

    # Questions d'identité ou de rôle ("Qui es tu ?", "À quoi sert cette plateforme ?") -> réponse directe précise.
    if _IDENTITY_OR_ROLE_RE.search(message or ""):
        return ChatTurnPlan(intent="general", direct_reply=_format_identity_reply(tenant_name, lang))

    # Questions sur les variables/features du dataset -> JAMAIS de SQL joueur parasite.
    if _DATASET_META_RE.search(message or ""):
        return ChatTurnPlan(intent="general", direct_reply=_format_dataset_schema_reply(lang))

    # Questions méta sur la conversation (résumé, changement de langue) -> JAMAIS de SQL.
    if _CONVERSATION_META_RE.search(message or ""):
        return ChatTurnPlan(intent="general", direct_reply=_format_offline_summary(history_text, lang))

    # Suivi court "à combien sont-ils ?" juste après avoir parlé de variables/features.
    if re.search(r"\b(combien sont|a combien|à combien|how many are they|how many columns)\b", low):
        last_user_ctx = history_text.lower()
        if _DATASET_META_RE.search(last_user_ctx):
            return ChatTurnPlan(intent="general", direct_reply=_format_dataset_schema_reply(lang))

    if any(
        phrase in low
        for phrase in (
            "comment faire", "comment lancer", "comment utiliser", "comment programmer",
            "how to", "how do i", "how can i", "explain", "explique",
        )
    ):
        return ChatTurnPlan(intent="general", direct_reply=_general_reply_offline(message, tenant_name, lang, history_text))

    smalltalk_phrases = (
        "bonjour", "salut", "bonsoir", "hello", "hi", "hey", "how are you",
        "comment tu vas", "ca va", "ça va", "merci", "thanks", "thank you",
    )
    analytics_words = (
        "combien", "how many", "quel", "quels", "quelle", "which", "what",
        "sur quoi", "misé", "mise", "bet", "actif", "active", "inactif", "inactive",
        "sport", "jeu", "game", "aviator", "casino", "vip", "risque", "risk", "rg",
        "match", "score", "cote", "odd", "bilan", "stats", "top", "région", "region",
        "semaine", "mois", "week", "month", "aujourd", "today", "churn", "moyenne", "total",
        "identifiant", "client", "dépense", "depense", "temps de jeu", "temps restant", "prochain",
    )
    campaign_words = (
        "campagne", "campaign", "affiche", "poster", "flyer", "pack",
        "prépare", "prepare", "lance", "launch", "crée", "creer", "create", "génère", "generate", "essaie", "essayer",
    )
    has_campaign = any(w in low for w in campaign_words)
    has_analytics = any(w in low for w in analytics_words)
    wants_live = bool(_SPORTS_CONTEXT_RE.search(low))

    if has_campaign and has_analytics:
        return ChatTurnPlan(intent="hybrid", wants_live_match=wants_live, needs_live_sports=wants_live)
    if has_campaign:
        return ChatTurnPlan(intent="campaign", wants_live_match=wants_live, needs_live_sports=wants_live)
    if has_analytics:
        return ChatTurnPlan(intent="analytics", wants_live_match=wants_live, needs_live_sports=wants_live)
    is_question = "?" in low or bool(re.search(r"\b(qui|quoi|who|what|pourquoi|why)\b", low))
    if any(p in low for p in smalltalk_phrases) or (len(low) <= 12 and not is_question):
        return ChatTurnPlan(intent="general", direct_reply=_general_reply_offline(message, tenant_name, lang, history_text))
    return ChatTurnPlan(intent="analytics", wants_live_match=wants_live, needs_live_sports=wants_live)


def _load_recent_history(db_target: str | Path, thread_id: str, limit: int = 20) -> str:
    with get_connection(db_target) as conn:
        rows = conn.execute(
            """
            SELECT role, content
            FROM chat_messages
            WHERE thread_id = ?
            ORDER BY created_at_utc DESC
            LIMIT ?
            """,
            (thread_id, limit),
        ).fetchall()
    ordered = list(reversed(rows))
    lines = []
    for r in ordered[:-1]:
        role_label = "User" if r["role"] == "user" else "Kora"
        lines.append(f"{role_label}: {str(r['content'])[:450]}")
    return "\n".join(lines)


def _maybe_refresh_odds_cache(
    db_target: str | Path,
    tenant_slug: str,
    scraper_override=None,
    max_age_minutes: int = 15,
) -> None:
    try:
        with get_connection(db_target) as conn:
            row = conn.execute(
                """
                SELECT MAX(m.updated_at_utc) AS last_upd
                FROM matches m
                JOIN tenants t ON t.id = m.tenant_id
                WHERE t.slug = ?
                """,
                (tenant_slug,),
            ).fetchone()
        last_upd = row["last_upd"] if row else None
        if last_upd:
            dt = datetime.fromisoformat(str(last_upd).replace("Z", "+00:00"))
            if datetime.now(timezone.utc) - dt < timedelta(minutes=max_age_minutes):
                return
        run_tenant_scrape(db_target, tenant_slug, scraper=scraper_override, mode="fast")
    except Exception as exc:
        logger.warning("Rafraîchissement Odds API ignoré (%s) — cache conservé.", exc)


def _plan_turn(
    message: str,
    tenant_name: str,
    lang: Literal["fr", "en"],
    history_text: str,
    now_utc_str: str,
    settings: Settings,
    llm_fn: Callable[..., Any] | None = None,
) -> ChatTurnPlan:
    low = (message or "").strip().lower()
    if low in {"clear", "/clear", "reset", "effacer", "vider"}:
        return ChatTurnPlan(intent="general", direct_reply=_general_reply_offline(message, tenant_name, lang, history_text))

    # Garde-fou déterministe ultra-rapide : identité, rôle et schéma/variables ne passent JAMAIS par SQL.
    if _IDENTITY_OR_ROLE_RE.search(message or ""):
        return ChatTurnPlan(intent="general", direct_reply=_format_identity_reply(tenant_name, lang))
    if _DATASET_META_RE.search(message or ""):
        return ChatTurnPlan(intent="general", direct_reply=_format_dataset_schema_reply(lang))

    # Chemin rapide déterministe pour le classement des joueurs par catégories V2 (0 appel Gemini).
    if _is_v2_categories_question(message or ""):
        return ChatTurnPlan(intent="analytics")

    # Court-circuit déterministe pour le clic sur « Lancer campagne » / « Essayer une campagne maintenant ».
    if _DIRECT_CAMPAIGN_RE.search(message or "") and not re.search(r"\b(combien|how many|analyse|analyze|stats|top)\b", low):
        return ChatTurnPlan(
            intent="campaign",
            target_persona=_normalize_target_persona(message),
            wants_live_match=bool(_SPORTS_CONTEXT_RE.search(low)),
            needs_live_sports=bool(_SPORTS_CONTEXT_RE.search(low)),
        )

    effective_llm = llm_fn or generate_structured_output
    if llm_fn is None and not settings.gemini_api_key:
        return _detect_intent_heuristic(message, tenant_name, lang, history_text)

    lang_name = "anglais" if lang == "en" else "français"
    try:
        plan, _used = effective_llm(
            user_prompt=(
                f"Date/heure actuelle : {now_utc_str}\n"
                f"Plateforme active : {tenant_name}\n"
                f"Langue de réponse obligatoire : {lang_name}\n"
                f"Historique complet récent :\n{history_text or '(nouvelle discussion)'}\n\n"
                f"Nouveau message : {message}"
            ),
            system_prompt=(
                "Tu es Kora, assistant marketing dédié aux plateformes de paris sportifs.\n"
                "RÈGLE D'ORDRE & PRÉCISION : réponds directement à la question exacte posée dès la première phrase (jamais de salutation générique à côté de la question). Pour toute liste, mets chaque puce sur sa propre ligne avec `\\n- **Titre** : valeur`.\n"
                "STYLE NATUREL (ZÉRO TIC IA) : évite tout chiasme, tout tricolon, toute parataxe hachée, toute queue de phrase en « -ant » et toute tournure « ce n'est pas X, c'est Y ».\n\n"
                "Classe l'intention EN TENANT COMPTE de l'historique :\n"
                "- `general` (AUCUNE requête SQL !) pour :\n"
                "  1) Salutations, remerciements, aide sur Kora.\n"
                "  2) Questions méta sur la **conversation** (ex: « fais le résumé de cette conversation », « répète en anglais »).\n"
                "  3) Questions sur les **variables / features / colonnes du dataset** ou leur nombre (ex: « à combien sont-ils ? » juste après une liste de features).\n"
                "  → Remplis `direct_reply` de façon précise, fidèle et structurée en " + lang_name + ".\n"
                "- `analytics` (SQL) UNIQUEMENT quand il faut interroger de vraies lignes ou calculs en base (joueurs, VIP, matchs, cotes, stats).\n"
                "  → Remplis `sql_query` avec UNE requête SELECT valide (pour 'prochain' match, filtre `kickoff_at_utc >= '"
                + now_utc_str.replace(" UTC", "")
                + "'`).\n"
                "- `campaign` : demande EXPLICITE de créer/préparer/lancer maintenant un pack campagne.\n"
                "- `hybrid` : analyse chiffrée + création de campagne dans le même message (remplis `sql_query`).\n"
                "Mets `needs_live_sports=true` dès que la question (ou son suivi) porte sur un match live, le temps restant, un score ou les joueurs sur le terrain / compos.\n"
                + DATASET_SCHEMA_FACTS
                + "\n"
                + SCHEMA_GUIDE_FOR_LLM
            ),
            response_schema=ChatTurnPlan,
            temperature=0.1,
            use_prod_fallback=False,
            settings=settings,
            max_models=2,
        )
        # Double garde-fou : si c'est clairement un résumé de conversation, ne jamais lancer de SQL.
        if _CONVERSATION_META_RE.search(message or "") and plan.intent != "general" and plan.direct_reply:
            plan.intent = "general"
            plan.sql_query = ""
        elif _CONVERSATION_META_RE.search(message or "") and plan.intent != "general":
            return ChatTurnPlan(intent="general", direct_reply=_format_offline_summary(history_text, lang))
        plan.target_persona = _normalize_target_persona(plan.target_persona)
        return plan
    except Exception as exc:
        logger.warning("Routage chat fallback (%s)", exc)
        return _detect_intent_heuristic(message, tenant_name, lang, history_text)


def _build_deliverables_payload_with_conn(conn, tenant_slug: str, campaign_id: str | None) -> dict[str, Any] | None:
    if not campaign_id:
        return None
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


def _build_deliverables_payload(db_target: str | Path, tenant_slug: str, campaign_id: str | None) -> dict[str, Any] | None:
    if not campaign_id:
        return None
    with get_connection(db_target) as conn:
        return _build_deliverables_payload_with_conn(conn, tenant_slug, campaign_id)


def list_chat_threads(
    db_target: str | Path,
    tenant_slug: str,
    limit: int = 30,
    user_id: str | None = None,
) -> list[dict[str, Any]]:
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        tenant = conn.execute(
            "SELECT id FROM tenants WHERE slug = ? AND is_active = 1",
            (clean_slug,),
        ).fetchone()
        if tenant is None:
            raise CollectorError(f"Plateforme introuvable : {tenant_slug}", status_code=404)
        if user_id:
            rows = conn.execute(
                """
                SELECT id, title, language, last_campaign_id, created_at_utc, updated_at_utc
                FROM chat_threads
                WHERE tenant_id = ? AND user_id = ?
                ORDER BY updated_at_utc DESC
                LIMIT ?
                """,
                (tenant["id"], user_id, max(1, min(int(limit), 100))),
            ).fetchall()
        else:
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


def get_chat_thread_detail(
    db_target: str | Path,
    tenant_slug: str,
    thread_id: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        if user_id:
            thread = conn.execute(
                """
                SELECT th.id, th.title, th.language, th.last_campaign_id, th.created_at_utc, th.updated_at_utc
                FROM chat_threads th
                JOIN tenants t ON t.id = th.tenant_id
                WHERE t.slug = ? AND th.id = ? AND th.user_id = ?
                """,
                (clean_slug, thread_id, user_id),
            ).fetchone()
        else:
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
        latest_deliverables = _build_deliverables_payload_with_conn(conn, clean_slug, thread["last_campaign_id"])
        seen_cids: set[str] = set()
        thread_campaigns: list[dict[str, Any]] = []
        for mr in reversed(msg_rows):
            cid = mr["campaign_id"]
            if cid and cid not in seen_cids:
                seen_cids.add(str(cid))
                payload = _build_deliverables_payload_with_conn(conn, clean_slug, str(cid))
                if payload is not None:
                    thread_campaigns.append(payload)
        if latest_deliverables and latest_deliverables["campaign_id"] not in seen_cids:
            thread_campaigns.insert(0, latest_deliverables)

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
        "latest_deliverables": latest_deliverables,
        "thread_campaigns": thread_campaigns,
    }


def delete_chat_thread(
    db_target: str | Path,
    tenant_slug: str,
    thread_id: str,
    user_id: str | None = None,
) -> dict[str, str]:
    clean_slug = tenant_slug.strip().lower()
    with get_connection(db_target) as conn:
        if user_id:
            cur = conn.execute(
                """
                DELETE FROM chat_threads
                WHERE id = ? AND user_id = ?
                  AND tenant_id IN (SELECT id FROM tenants WHERE slug = ? AND is_active = 1)
                """,
                (thread_id, user_id, clean_slug),
            )
        else:
            cur = conn.execute(
                """
                DELETE FROM chat_threads
                WHERE id = ?
                  AND tenant_id IN (SELECT id FROM tenants WHERE slug = ? AND is_active = 1)
                """,
                (thread_id, clean_slug),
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
    use_cached_campaign: bool = False,
) -> dict[str, Any]:
    clean_slug = tenant_slug.strip().lower()
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise CollectorError("Le message ne peut pas être vide.", status_code=400)

    active_settings = settings or get_settings()
    reply_lang = _detect_message_language(clean_msg, language)
    now_utc = datetime.now(timezone.utc)
    now_utc_str = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    now_iso = now_utc.isoformat()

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
        thread_title = ""
        thread_created_at = now_iso
        thread_last_campaign_id: str | None = None
        if active_thread_id:
            existing = conn.execute(
                "SELECT id, title, created_at_utc, last_campaign_id FROM chat_threads WHERE tenant_id = ? AND id = ? AND user_id = ?",
                (tenant_id, active_thread_id, user_id),
            ).fetchone()
            if existing is None:
                active_thread_id = None
            else:
                thread_title = str(existing["title"])
                thread_created_at = str(existing["created_at_utc"])
                thread_last_campaign_id = existing["last_campaign_id"]

        if not active_thread_id:
            active_thread_id = f"thr_{uuid.uuid4().hex[:12]}"
            thread_title = clean_msg[:46] + ("…" if len(clean_msg) > 46 else "")
            conn.execute(
                """
                INSERT INTO chat_threads (id, tenant_id, user_id, title, language, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (active_thread_id, tenant_id, user_id, thread_title, reply_lang, now_iso, now_iso),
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

    is_en = reply_lang == "en"
    reply_parts: list[str] = []
    metrics: list[dict[str, Any]] = []
    rows_out: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    sql_executed: str | None = None
    campaign_id: str | None = None
    deliverables: dict[str, Any] | None = None
    detected_intent: str = "general"

    try:
        history_text = _load_recent_history(db_target, active_thread_id, limit=20)
        plan = _plan_turn(clean_msg, tenant_name, reply_lang, history_text, now_utc_str, active_settings, llm_fn=intent_llm_fn)
        detected_intent = plan.intent

        wants_sports_live = plan.needs_live_sports or bool(_SPORTS_CONTEXT_RE.search(clean_msg))
        sports_live_context: dict[str, Any] | None = None
        if plan.intent in {"analytics", "hybrid"} and wants_sports_live:
            if scraper_override is None and active_settings.odds_api_key:
                _maybe_refresh_odds_cache(db_target, clean_slug, scraper_override=scraper_override)
            if active_settings.apifootball_api_key:
                sports_live_context = get_live_football_context(
                    api_key=active_settings.apifootball_api_key,
                    question=clean_msg,
                    history_text=history_text,
                    now_utc=now_utc,
                )

        if plan.intent == "general":
            reply_parts.append(
                (plan.direct_reply or "").strip()
                or _general_reply_offline(clean_msg, tenant_name, reply_lang, history_text)
            )

        if plan.intent in {"analytics", "hybrid"}:
            analysis = answer_open_question(
                db_target=db_target,
                tenant_slug=clean_slug,
                question=clean_msg,
                language=reply_lang,
                settings=active_settings,
                dataset_path_override=dataset_path_override,
                llm_fn=analyst_llm_fn,
                history_text=history_text,
                pregenerated_sql=plan.sql_query or None,
                sports_live_context=sports_live_context,
            )
            reply_parts.append(str(analysis.get("answer_text") or ""))
            metrics = list(analysis.get("kpi_cards") or [])[:3]
            rows_out = list(analysis.get("rows") or [])[:10]
            sql_executed = analysis.get("sql_executed")
            steps.append(
                {
                    "label": f"Player SQL analysis ({tenant_name})" if is_en else f"Analyse joueurs {tenant_name}",
                    "meta": "Read-only SQL" if is_en else "SQL isolé",
                    "done": True,
                }
            )
            if sports_live_context:
                steps.append(
                    {
                        "label": "Live football data fetched" if is_en else "Données foot en direct récupérées",
                        "meta": "API-Football",
                        "done": True,
                    }
                )

        if plan.intent in {"campaign", "hybrid"}:
            cached_pack = None
            if plan.intent == "campaign" and use_cached_campaign:
                from app.services.plan_service import get_cached_ready_campaign

                cached_pack = get_cached_ready_campaign(
                    db_target,
                    clean_slug,
                    exports_root=exports_root,
                    max_age_hours=24,
                )

            if cached_pack is not None:
                campaign_id = cached_pack["campaign_id"]
                deliverables = cached_pack["deliverables"]
                steps.append(
                    {
                        "label": "Ready campaign loaded from cache" if is_en else "Campagne prête chargée depuis le cache",
                        "meta": "Instant" if is_en else "Instantané",
                        "done": True,
                    }
                )
                reply_parts.append(
                    _format_campaign_reply(deliverables, tenant_name, is_en, from_cache=True)
                )
            else:
                # Mode interactif rapide (< 15s) : cache Odds récent + 7 contrôles QA déterministes actifs.
                if scraper_override is None and active_settings.odds_api_key:
                    _maybe_refresh_odds_cache(db_target, clean_slug, scraper_override=scraper_override)
                agent_req = AgentRunRequest(
                    trigger_source="api",
                    language=reply_lang,
                    risk_scope=plan.risk_scope,
                    target_persona=_normalize_target_persona(plan.target_persona),
                    dry_run=True,
                    idempotency_key=f"chat_{uuid.uuid4().hex[:14]}",
                    max_qa_retries=0,
                    refresh_sports=False,
                    use_vision_qa=False,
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
                if campaign_id:
                    steps.append(
                        {
                            "label": f"Campaign pack ready · {qa_label}" if is_en else f"Pack prêt · {qa_label}",
                            "meta": "Poster · SMS · Excel" if is_en else "Affiche · SMS · Excel",
                            "done": True,
                        }
                    )
                    reply_parts.append(
                        _format_campaign_reply(deliverables, tenant_name, is_en, from_cache=False)
                    )
                else:
                    steps.append(
                        {
                            "label": "Campaign failed" if is_en else "Échec de préparation",
                            "meta": "Retry after data import" if is_en else "Importer les données joueurs",
                            "done": False,
                        }
                    )
                    reply_parts.append(
                        f"Campaign generation failed: {run_result.error_message or 'unknown error'}."
                        if is_en
                        else f"La préparation de la campagne a échoué : {run_result.error_message or 'erreur inconnue'}."
                    )
    except Exception:
        logger.exception("Erreur lors du traitement du message chat (%s)", clean_slug)
        reply_parts = [
            "I couldn't complete this analysis right now. Please rephrase your question or try again in a few seconds."
            if is_en
            else "Je n'ai pas pu terminer cette analyse à l'instant. Reformule ta question ou réessaie dans quelques secondes."
        ]

    final_content = _normalize_markdown_reply("\n\n".join(p for p in reply_parts if p))
    assistant_msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    reply_iso = _utc_now_iso()
    final_last_campaign_id = campaign_id or thread_last_campaign_id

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
        "thread": {
            "id": active_thread_id,
            "title": thread_title,
            "language": reply_lang,
            "last_campaign_id": final_last_campaign_id,
            "created_at_utc": thread_created_at,
            "updated_at_utc": reply_iso,
        },
        "intent": detected_intent,
        "language": reply_lang,
        "message": {
            "id": assistant_msg_id,
            "role": "assistant",
            "content": final_content,
            "metrics": metrics,
            "rows": rows_out,
            "steps": steps,
            "campaign_id": campaign_id,
            "sql_executed": sql_executed,
            "created_at_utc": reply_iso,
        },
        "deliverables": deliverables,
    }
