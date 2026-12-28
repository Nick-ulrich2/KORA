"""Adaptateur API-Football (api-sports.io) avec cache TTL strict (quota gratuit : 100 req/jour).

Fournit en temps réel ce que The Odds API ne fournit pas :
- Minute exacte et temps restant estimé sur les matchs de football en direct (`/fixtures?live=all`).
- Matchs de football du jour triés par heure UTC (`/fixtures?date=YYYY-MM-DD`).
- Compositions officielles, formations et coachs (`/fixtures/lineups?fixture=<id>`).

Les requêtes ne sont déclenchées QUE sur des questions sportives / live / compos
et sont mises en cache en mémoire (2 min live, 10 min calendrier, 15 min compos)
pour protéger le quota gratuit de 100 requêtes par jour.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable

import requests

logger = logging.getLogger(__name__)

API_FOOTBALL_BASE = "https://v3.football.api-sports.io"

_CACHE: dict[str, tuple[float, Any]] = {}
_TTL_LIVE_S = 120.0
_TTL_TODAY_S = 600.0
_TTL_LINEUPS_S = 900.0

_LIVE_STATUS_LABELS = {
    "1H": "1re mi-temps",
    "HT": "Mi-temps",
    "2H": "2e mi-temps",
    "ET": "Prolongations",
    "BT": "Pause prolongations",
    "P": "Tirs au but",
    "LIVE": "En direct",
}

FetcherFn = Callable[[str, dict[str, Any], dict[str, str]], dict[str, Any]]


def clear_api_football_cache() -> None:
    """Vide le cache mémoire API-Football (utile pour les tests)."""
    _CACHE.clear()


def _default_fetcher(url: str, params: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    resp = requests.get(url, params=params, headers=headers, timeout=8.0)
    resp.raise_for_status()
    return resp.json()


def _cached_get(
    cache_key: str,
    ttl_s: float,
    url: str,
    params: dict[str, Any],
    api_key: str,
    fetcher: FetcherFn | None = None,
) -> list[dict[str, Any]]:
    now = time.monotonic()
    hit = _CACHE.get(cache_key)
    if hit is not None and hit[0] > now:
        return hit[1]

    headers = {"x-apisports-key": api_key}
    fn = fetcher or _default_fetcher
    payload = fn(url, params, headers)
    if not isinstance(payload, dict):
        return []
    errors = payload.get("errors")
    if errors:
        logger.warning("API-Football (%s) errors: %s", cache_key, errors)
        return []
    items = payload.get("response") or []
    if not isinstance(items, list):
        items = []
    _CACHE[cache_key] = (now + ttl_s, items)
    return items


def _estimate_remaining_minutes(short_status: str, elapsed: int | None) -> str:
    st = (short_status or "").upper()
    if st == "HT":
        return "Mi-temps (~45 min restantes hors temps additionnel)"
    if st == "P":
        return "Tirs au but en cours"
    if st == "ET":
        if elapsed is not None:
            rem_et = max(0, 120 - int(elapsed))
            return f"~{rem_et} min restantes en prolongations (+ temps additionnel)"
        return "Prolongations en cours"
    if elapsed is None:
        return "Temps restant non communiqué"
    if st == "1H":
        rem_half = max(0, 45 - int(elapsed))
        rem_total = max(0, 90 - int(elapsed))
        return f"~{rem_half} min avant la mi-temps (~{rem_total} min au total + temps additionnel)"
    rem_total = max(0, 90 - int(elapsed))
    if rem_total == 0:
        return "Temps additionnel (90'+)"
    return f"~{rem_total} min restantes (+ temps additionnel)"


def _parse_fixture(raw: dict[str, Any]) -> dict[str, Any]:
    fx = raw.get("fixture") or {}
    status = fx.get("status") or {}
    league = raw.get("league") or {}
    teams = raw.get("teams") or {}
    goals = raw.get("goals") or {}
    venue = fx.get("venue") or {}

    short_st = str(status.get("short") or "").upper()
    elapsed = status.get("elapsed")
    elapsed_int = int(elapsed) if isinstance(elapsed, (int, float)) else None
    kickoff = str(fx.get("date") or "")

    return {
        "fixture_id": fx.get("id"),
        "league": str(league.get("name") or ""),
        "country": str(league.get("country") or ""),
        "home": str((teams.get("home") or {}).get("name") or ""),
        "away": str((teams.get("away") or {}).get("name") or ""),
        "home_goals": goals.get("home"),
        "away_goals": goals.get("away"),
        "status_short": short_st,
        "status_label": _LIVE_STATUS_LABELS.get(short_st, str(status.get("long") or short_st)),
        "elapsed_min": elapsed_int,
        "remaining_estimate": _estimate_remaining_minutes(short_st, elapsed_int) if short_st in _LIVE_STATUS_LABELS else None,
        "kickoff_utc": kickoff,
        "venue": str(venue.get("name") or ""),
        "city": str(venue.get("city") or ""),
    }


def fetch_live_football_matches(
    api_key: str,
    fetcher: FetcherFn | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Retourne les matchs de football en direct avec minute exacte et estimation du temps restant."""
    if not api_key:
        return []
    try:
        items = _cached_get(
            "live_all",
            _TTL_LIVE_S,
            f"{API_FOOTBALL_BASE}/fixtures",
            {"live": "all"},
            api_key,
            fetcher=fetcher,
        )
    except Exception as exc:
        logger.warning("API-Football live indisponible : %s", exc)
        return []
    parsed = [_parse_fixture(x) for x in items[: max(1, min(limit, 20))]]
    return [m for m in parsed if m.get("home") and m.get("away")]


def fetch_today_football_fixtures(
    api_key: str,
    now_utc: datetime | None = None,
    fetcher: FetcherFn | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Retourne les prochains matchs de football du jour (kickoff >= now_utc)."""
    if not api_key:
        return []
    ref = now_utc or datetime.now(timezone.utc)
    date_str = ref.strftime("%Y-%m-%d")
    try:
        items = _cached_get(
            f"today_{date_str}",
            _TTL_TODAY_S,
            f"{API_FOOTBALL_BASE}/fixtures",
            {"date": date_str},
            api_key,
            fetcher=fetcher,
        )
    except Exception as exc:
        logger.warning("API-Football today indisponible : %s", exc)
        return []

    parsed = [_parse_fixture(x) for x in items]
    upcoming: list[tuple[datetime, dict[str, Any]]] = []
    for m in parsed:
        raw_dt = m.get("kickoff_utc") or ""
        if not raw_dt or m.get("status_short") in {"FT", "AET", "PEN", "PST", "CANC", "ABD"}:
            continue
        try:
            dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt >= ref:
            upcoming.append((dt, m))

    upcoming.sort(key=lambda pair: pair[0])
    return [m for _, m in upcoming[: max(1, min(limit, 15))]]


def fetch_fixture_lineups(
    api_key: str,
    fixture_id: int,
    fetcher: FetcherFn | None = None,
) -> list[dict[str, Any]]:
    """Retourne les compositions d'équipes (titulaires, formation, coach) si déjà publiées."""
    if not api_key or not fixture_id:
        return []
    try:
        items = _cached_get(
            f"lineups_{fixture_id}",
            _TTL_LINEUPS_S,
            f"{API_FOOTBALL_BASE}/fixtures/lineups",
            {"fixture": str(fixture_id)},
            api_key,
            fetcher=fetcher,
        )
    except Exception as exc:
        logger.warning("API-Football lineups indisponible : %s", exc)
        return []

    result: list[dict[str, Any]] = []
    for entry in items[:2]:
        team = (entry.get("team") or {}).get("name") or ""
        coach = (entry.get("coach") or {}).get("name") or ""
        formation = str(entry.get("formation") or "")
        starters = [
            str((p.get("player") or {}).get("name") or "")
            for p in (entry.get("startXI") or [])
            if (p.get("player") or {}).get("name")
        ]
        result.append(
            {
                "team": team,
                "coach": coach,
                "formation": formation,
                "starters": starters[:11],
            }
        )
    return result


def get_live_football_context(
    api_key: str,
    question: str,
    history_text: str = "",
    now_utc: datetime | None = None,
    fetcher: FetcherFn | None = None,
) -> dict[str, Any] | None:
    """Charge uniquement les données API-Football utiles à la question (protège le quota)."""
    if not api_key:
        return None
    combined = f"{question}\n{history_text}".lower()
    wants_live = bool(
        re.search(
            r"\b(live|en direct|en cours|temps de jeu|temps restant|minute|score|remaining|playing right now)\b",
            combined,
        )
    )
    wants_next = bool(
        re.search(
            r"\b(prochain|next|aujourd'hui|today|journée|ce soir|tonight|horaire|quelle heure|when|upcoming)\b",
            combined,
        )
    )
    wants_lineups = bool(
        re.search(
            r"\b(joueur|joueurs sur le terrain|compo|composition|titulaire|lineup|lineups|xi|terrain|squad)\b",
            combined,
        )
    )
    wants_football = wants_live or wants_next or wants_lineups or ("foot" in combined) or ("match" in combined)
    if not wants_football:
        return None

    context: dict[str, Any] = {
        "source": "API-Football (temps réel)",
        "live_matches": [],
        "upcoming_today": [],
        "lineups": [],
        "lineups_note": "",
    }
    if wants_live or (wants_lineups and not wants_next):
        context["live_matches"] = fetch_live_football_matches(api_key, fetcher=fetcher, limit=6)
    if wants_next or not context["live_matches"]:
        context["upcoming_today"] = fetch_today_football_fixtures(
            api_key, now_utc=now_utc, fetcher=fetcher, limit=6
        )

    if wants_lineups:
        target_fx = (
            context["upcoming_today"][0]
            if (wants_next and context["upcoming_today"])
            else (context["live_matches"][0] if context["live_matches"] else (context["upcoming_today"][0] if context["upcoming_today"] else None))
        )
        if target_fx and target_fx.get("fixture_id"):
            lineups = fetch_fixture_lineups(api_key, int(target_fx["fixture_id"]), fetcher=fetcher)
            context["lineups"] = lineups
            if not lineups:
                context["lineups_note"] = (
                    f"Les compositions officielles de {target_fx['home']} vs {target_fx['away']} "
                    "ne sont pas encore publiées (généralement disponibles ~1h avant le coup d'envoi)."
                )
    return context
