"""Moteur d'affiches publicitaires niveau agence (Gemini Image + HTML/CSS + Playwright).

Ce module remplace le dessin Pillow basique pour offrir un rendu type Betclic /
Winamax / DAZN 100 % **marque blanche** :
1. **Charte graphique 100 % paramétrée par partenaire** (`primary_color`, `secondary_color`,
   `accent_color`, `logo_path`, `name`/`domain`) — zéro couleur Kora codée en dur.
2. **Fonds atmosphériques sur-mesure via Gemini Native Image** (`gemini-3.1-flash-image` /
   `gemini-3.1-flash-lite-image` / `gemini-2.5-flash-image`) : stades propres, lumineux,
   sans texte ni personnages gênants au centre. Repli propre vers photo Unsplash floutée
   ou dégradé studio CSS teinté aux couleurs de la plateforme.
3. **4 mises en page agence** (`agency_gameweek_slate`, `agency_banner_crest`,
   `agency_broadcast_wide`, `agency_clash_square`) avec halos lumineux sous les blasons,
   symétrie stricte, glassmorphism (`backdrop-filter: blur`) et bloc CTA haute visibilité
   mentionnant explicitement le nom de la plateforme partenaire.
"""

from __future__ import annotations

import base64
import html
import io
import json
import logging
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from google import genai
from google.genai import types
from PIL import Image
from playwright.sync_api import sync_playwright

from app.ai.schemas import MarketingBriefV2
from app.core.config import PROJECT_ROOT, Settings, get_settings

logger = logging.getLogger(__name__)

AgencyLayout = Literal[
    "agency_gameweek_slate",
    "agency_banner_crest",
    "agency_broadcast_wide",
    "agency_clash_square",
]

AGENCY_LAYOUT_DIMENSIONS: dict[AgencyLayout, tuple[int, int]] = {
    "agency_gameweek_slate": (1080, 1350),  # Portrait 4:5 multi-matchs
    "agency_banner_crest": (1080, 1350),    # Portrait 4:5 affiche phare
    "agency_broadcast_wide": (1280, 720),   # Paysage 16:9 TV broadcast
    "agency_clash_square": (1080, 1080),    # Carré 1:1 réseaux sociaux
}

_LEGACY_TO_AGENCY_LAYOUT: dict[str, AgencyLayout] = {
    "gameweek_slate": "agency_gameweek_slate",
    "agency_gameweek_slate": "agency_gameweek_slate",
    "banner_crest": "agency_banner_crest",
    "center_hero": "agency_banner_crest",
    "agency_banner_crest": "agency_banner_crest",
    "stadium_hero": "agency_broadcast_wide",
    "matchday_stadium": "agency_broadcast_wide",
    "agency_broadcast_wide": "agency_broadcast_wide",
    "diagonal_clash": "agency_clash_square",
    "diagonal_split": "agency_clash_square",
    "vertical_split": "agency_clash_square",
    "diagonal_split_reverse": "agency_clash_square",
    "live_electric": "agency_clash_square",
    "agency_clash_square": "agency_clash_square",
}

_SYSTEM_BROWSER_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

_IMAGE_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
    "gemini-2.5-flash-image",
)

DEFAULT_AI_BACKDROP_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "ai_backdrops"
_RECENT_AI_FILE = "_recent_ai_ids.json"
_QUOTA_COOLDOWN_FILE = "_quota_cooldown.json"
_QUOTA_COOLDOWN_SECONDS = 3600.0  # 1 heure si le forfait Gemini Image renvoie 429.
_MAX_CACHED_AI_BACKDROPS = 60

_SPORT_SCENE_DESCRIPTIONS: dict[str, str] = {
    "football": "dramatic European football stadium at night seen from wide elevated angle, glowing manicured emerald pitch far below, sweeping atmospheric stadium floodlights and subtle volumetric haze",
    "american_football": "epic American football stadium under night floodlights, wide symmetrical angle, dramatic light beams cutting through subtle mist over distant turf",
    "basketball": "modern indoor basketball arena at night, sleek dark hardwood reflections, dramatic overhead spotlights and subtle volumetric smoke",
    "combat": "dramatic championship boxing and MMA arena, dark empty ring far back illuminated from above by crisp cinematic beams and light haze",
    "hockey": "sleek ice hockey arena under bright overhead spot beams, glistening dark blue ice reflections and dramatic mist",
    "rugby": "grand rugby stadium under night lights, wide elevated perspective, dramatic glowing turf and atmospheric stadium mist",
    "handball": "modern indoor championship handball arena, sleek court reflections and dramatic overhead spotlight beams",
    "cricket": "grand floodlit cricket stadium at twilight, lush manicured circular outfield seen from a wide high angle with dramatic sky glow",
    "tennis": "premium championship tennis court under dramatic night floodlights, crisp dark atmosphere with subtle lens haze",
    "baseball": "iconic floodlit baseball stadium at dusk, wide angle atmospheric field lights and deep dramatic sky",
    "casino": "ultra-luxury dark editorial studio with subtle blurred bokeh golden lights and abstract geometric reflections, sleek modern aesthetic",
    "vip": "prestigious dark championship arena bathed in dramatic warm gold and spotlight beams, clean atmospheric bokeh",
}

_FR_MONTHS = {
    1: "JANV.", 2: "FÉV.", 3: "MARS", 4: "AVR.", 5: "MAI", 6: "JUIN",
    7: "JUIL.", 8: "AOÛT", 9: "SEPT.", 10: "OCT.", 11: "NOV.", 12: "DÉC.",
}
_EN_MONTHS = {
    1: "JAN", 2: "FEB", 3: "MAR", 4: "APR", 5: "MAY", 6: "JUN",
    7: "JUL", 8: "AUG", 9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC",
}

_LAST_AGENCY_LAYOUT: str | None = None


def resolve_agency_layout(
    layout_override: str | None,
    multi_match_count: int,
    is_live: bool,
    theme_name: str,
) -> AgencyLayout:
    global _LAST_AGENCY_LAYOUT
    if layout_override:
        mapped = _LEGACY_TO_AGENCY_LAYOUT.get(layout_override.strip().lower())
        if mapped:
            _LAST_AGENCY_LAYOUT = mapped
            return mapped

    candidates: list[AgencyLayout] = [
        "agency_banner_crest",
        "agency_broadcast_wide",
        "agency_clash_square",
    ]
    if multi_match_count >= 2 and not is_live and theme_name not in ("casino", "vip"):
        candidates.insert(0, "agency_gameweek_slate")
    pool = [c for c in candidates if c != _LAST_AGENCY_LAYOUT] or candidates
    chosen = secrets.choice(pool)
    _LAST_AGENCY_LAYOUT = chosen
    return chosen


def _normalize_hex(raw: str | None, fallback: str) -> str:
    s = str(raw or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return f"#{s.upper()}"
    return fallback


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{max(0, min(255, rgb[0])):02X}{max(0, min(255, rgb[1])):02X}{max(0, min(255, rgb[2])):02X}"


def _luminance(rgb: tuple[int, int, int]) -> float:
    def _ch(v: int) -> float:
        x = v / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * _ch(rgb[0]) + 0.7152 * _ch(rgb[1]) + 0.0722 * _ch(rgb[2])


def _darken(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (
        max(6, int(rgb[0] * factor)),
        max(8, int(rgb[1] * factor)),
        max(12, int(rgb[2] * factor)),
    )


def _lighten(rgb: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return (
        min(255, int(rgb[0] + (255 - rgb[0]) * amount)),
        min(255, int(rgb[1] + (255 - rgb[1]) * amount)),
        min(255, int(rgb[2] + (255 - rgb[2]) * amount)),
    )


def _build_brand_tokens(brand_meta: dict[str, Any]) -> dict[str, str]:
    """Calcule la charte CSS 100 % dynamique à partir de la plateforme partenaire."""
    primary_hex = _normalize_hex(brand_meta.get("primary_color"), "#B10036")
    primary_rgb = _hex_to_rgb(primary_hex)

    raw_secondary = _normalize_hex(brand_meta.get("secondary_color"), "#0B0F19")
    secondary_rgb = _hex_to_rgb(raw_secondary)
    # Surface de fond sombre dérivée subtilement du primary si secondary est trop clair ou neutre pur.
    if _luminance(secondary_rgb) > 0.25:
        bg_base_rgb = _darken(primary_rgb, 0.14)
    else:
        bg_base_rgb = (
            min(255, int(secondary_rgb[0] * 0.72 + primary_rgb[0] * 0.12)),
            min(255, int(secondary_rgb[1] * 0.72 + primary_rgb[1] * 0.12)),
            min(255, int(secondary_rgb[2] * 0.72 + primary_rgb[2] * 0.12)),
        )

    raw_accent = brand_meta.get("accent_color")
    if raw_accent and re.fullmatch(r"#?[0-9a-fA-F]{6}", str(raw_accent).strip()):
        accent_hex = _normalize_hex(str(raw_accent), "#F59E0B")
        accent_rgb = _hex_to_rgb(accent_hex)
    else:
        # Contraste naturel harmonieux avec la couleur primaire de la plateforme.
        accent_rgb = _lighten(primary_rgb, 0.35) if _luminance(primary_rgb) < 0.12 else (245, 196, 81)
        accent_hex = _rgb_to_hex(accent_rgb)

    primary_dark_hex = _rgb_to_hex(_darken(primary_rgb, 0.72))
    primary_bright_hex = _rgb_to_hex(_lighten(primary_rgb, 0.18))
    on_primary = "#0B1120" if _luminance(primary_rgb) > 0.45 else "#FFFFFF"
    on_accent = "#0B1120" if _luminance(accent_rgb) > 0.40 else "#FFFFFF"

    return {
        "primary": primary_hex,
        "primary_rgb": f"{primary_rgb[0]}, {primary_rgb[1]}, {primary_rgb[2]}",
        "primary_dark": primary_dark_hex,
        "primary_bright": primary_bright_hex,
        "on_primary": on_primary,
        "accent": accent_hex,
        "accent_rgb": f"{accent_rgb[0]}, {accent_rgb[1]}, {accent_rgb[2]}",
        "on_accent": on_accent,
        "bg_base": _rgb_to_hex(bg_base_rgb),
        "bg_deep": _rgb_to_hex(_darken(bg_base_rgb, 0.55)),
    }


def _pil_to_data_uri(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    if fmt.upper() == "JPEG":
        img.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
        mime = "image/jpeg"
    else:
        img.convert("RGBA").save(buf, format="PNG", optimize=True)
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def _file_to_data_uri(path: Path) -> str:
    suffix = path.suffix.lower()
    mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else ("image/webp" if suffix == ".webp" else "image/png")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _find_browser_executable() -> str | None:
    for candidate in _SYSTEM_BROWSER_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def _load_recent_ai_files(cache_dir: Path) -> list[str]:
    p = cache_dir / _RECENT_AI_FILE
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x) for x in data[-20:]]
    except (OSError, ValueError):
        pass
    return []


def _record_recent_ai_file(cache_dir: Path, filename: str) -> None:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        recent = [x for x in _load_recent_ai_files(cache_dir) if x != filename]
        recent.append(filename)
        (cache_dir / _RECENT_AI_FILE).write_text(json.dumps(recent[-20:], ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _prune_ai_cache(cache_dir: Path) -> None:
    try:
        files = sorted(
            (p for p in cache_dir.glob("*.png") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in files[_MAX_CACHED_AI_BACKDROPS:]:
            stale.unlink(missing_ok=True)
    except OSError:
        pass


def generate_ai_sport_backdrop(
    theme_name: str,
    primary_hex: str,
    target_size: tuple[int, int],
    settings: Settings,
    cache_dir: Path | None = None,
) -> Path | None:
    """Génère un fond atmosphérique premium sans texte ni personnages gênants via Gemini Image."""
    resolved_cache = cache_dir or DEFAULT_AI_BACKDROP_CACHE_DIR
    api_key = (settings.gemini_api_key or "").strip()

    w, h = target_size
    aspect_ratio = "16:9" if w > h else ("4:5" if h > w else "1:1")
    tag_ratio = aspect_ratio.replace(":", "x")
    color_tag = primary_hex.lstrip("#").lower()

    def _pick_cached() -> Path | None:
        if not resolved_cache.exists():
            return None
        matches = sorted(resolved_cache.glob(f"{theme_name}_{tag_ratio}_{color_tag}_*.png"))
        if not matches:
            matches = sorted(resolved_cache.glob(f"{theme_name}_{tag_ratio}_*.png"))
        if not matches:
            return None
        recent = set(_load_recent_ai_files(resolved_cache))
        fresh = [f for f in matches if f.name not in recent]
        chosen = secrets.choice(fresh or matches)
        _record_recent_ai_file(resolved_cache, chosen.name)
        return chosen

    if not api_key:
        return _pick_cached()

    # Cooldown rapide : si l'API image a renvoyé 429 récemment, bascule instantanément
    # sur le fond Unsplash atmosphérique flouté / mesh CSS (zéro attente inutile).
    cooldown_path = resolved_cache / _QUOTA_COOLDOWN_FILE
    if cooldown_path.exists():
        try:
            cd_data = json.loads(cooldown_path.read_text(encoding="utf-8"))
            if (time.time() - float(cd_data.get("ts", 0))) < _QUOTA_COOLDOWN_SECONDS:
                return _pick_cached()
        except (OSError, ValueError, TypeError):
            pass

    scene = _SPORT_SCENE_DESCRIPTIONS.get(theme_name, _SPORT_SCENE_DESCRIPTIONS["football"])
    prompt = (
        f"Ultra-clean sports broadcast background photography for a premium betting campaign poster. "
        f"Scene: {scene}. Subtle moody lighting accents tinted with {primary_hex} and deep obsidian shadows. "
        f"COMPOSITION RULE: Leave clean, uncluttered dark atmospheric space across the center so team logos and "
        f"white typography remain razor-sharp and legible. Wide cinematic depth of field, soft bokeh. "
        f"STRICT NEGATIVE RULES: ABSOLUTELY NO text, NO letters, NO numbers, NO watermarks, NO logos, NO close-up people, "
        f"NO faces, NO hands, NO players in foreground, NO cartoon look, NO clutter."
    )

    try:
        resolved_cache.mkdir(parents=True, exist_ok=True)
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20000))
        for model_name in _IMAGE_MODELS:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                    ),
                )
                candidates = getattr(response, "candidates", None) or []
                for cand in candidates:
                    parts = getattr(getattr(cand, "content", None), "parts", None) or []
                    for part in parts:
                        inline = getattr(part, "inline_data", None)
                        data = getattr(inline, "data", None) if inline is not None else None
                        if data:
                            raw_bytes = base64.b64decode(data) if isinstance(data, str) else bytes(data)
                            with Image.open(io.BytesIO(raw_bytes)) as loaded:
                                out_img = loaded.convert("RGB")
                                filename = f"{theme_name}_{tag_ratio}_{color_tag}_{int(time.time())}_{secrets.token_hex(2)}.png"
                                out_path = resolved_cache / filename
                                out_img.save(out_path, format="PNG", optimize=True)
                                _record_recent_ai_file(resolved_cache, filename)
                                _prune_ai_cache(resolved_cache)
                                logger.info("Fond Gemini Image généré avec %s -> %s", model_name, filename)
                                return out_path
            except Exception as model_exc:
                err_str = str(model_exc).upper()
                logger.warning("Gemini Image (%s) indisponible : %s", model_name, model_exc)
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                    try:
                        cooldown_path.write_text(json.dumps({"ts": time.time(), "reason": "429"}), encoding="utf-8")
                    except OSError:
                        pass
                    break
                if "API_KEY" in err_str:
                    break
    except Exception as exc:
        logger.warning("Génération fond Gemini Image ignorée : %s", exc)

    return _pick_cached()


def _format_kickoff(kickoff_raw: str, is_en: bool) -> str:
    raw = (kickoff_raw or "").strip()
    if not raw or raw.upper() == "TBD":
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        months = _EN_MONTHS if is_en else _FR_MONTHS
        return f"{dt.day:02d} {months.get(dt.month, f'{dt.month:02d}')} · {dt.strftime('%H:%M')} UTC"
    except ValueError:
        return raw.replace("T", " ").replace("+00:00", " UTC").replace("Z", " UTC")[:18]


def _enrich_cta_with_partner(
    headline: str,
    subline: str,
    cta: str,
    platform_label: str,
    is_en: bool,
) -> tuple[str, str, str]:
    """Garantit que le bloc CTA mentionne clairement la plateforme partenaire."""
    plat = (platform_label or "").strip()
    if not plat:
        return headline, subline, cta

    sub_clean = (subline or "").strip()
    if plat.lower() not in sub_clean.lower():
        joiner = f" Exclusively on {plat}." if is_en else f" Exclusivement sur {plat}."
        sub_clean = (sub_clean.rstrip(".! ").strip() + "." + joiner).strip()

    cta_clean = (cta or ("BET NOW" if is_en else "PARIER MAINTENANT")).strip().upper()
    if plat.lower() not in cta_clean.lower():
        short_plat = plat.upper() if len(plat) <= 18 else plat[:17].upper().rstrip() + "."
        if "OFFRE" in cta_clean or "OFFER" in cta_clean:
            cta_clean = f"CLAIM ON {short_plat}" if is_en else f"OFFRE SUR {short_plat}"
        elif "LIVE" in cta_clean or "DIRECT" in cta_clean:
            cta_clean = f"BET LIVE ON {short_plat}" if is_en else f"PARIER EN DIRECT · {short_plat}"
        else:
            cta_clean = f"BET ON {short_plat}" if is_en else f"PARIER SUR {short_plat}"
    return headline, sub_clean, cta_clean


def _build_brand_header_html(brand_meta: dict[str, Any], platform_label: str) -> str:
    raw_logo = str(brand_meta.get("logo_path") or "").strip()
    if raw_logo:
        low_name = Path(raw_logo).name.lower()
        if "kora" not in low_name and "placeholder" not in low_name:
            resolved_p = Path(raw_logo) if Path(raw_logo).is_absolute() else (PROJECT_ROOT / raw_logo)
            if resolved_p.exists() and resolved_p.is_file():
                try:
                    uri = _file_to_data_uri(resolved_p)
                    return f'<div class="partner-logo-img"><img src="{uri}" alt="{html.escape(platform_label)}" /></div>'
                except OSError:
                    pass
    safe_name = html.escape(platform_label.upper()[:28])
    return (
        f'<div class="partner-brand">'
        f'  <span class="partner-bar"></span>'
        f'  <span class="partner-name">{safe_name}</span>'
        f'</div>'
    )


def _build_odds_html(odds_map: dict[str, Any], compact: bool = False) -> str:
    has_draw = isinstance(odds_map.get("X"), (int, float))
    entries = [("1", odds_map.get("1")), ("X", odds_map.get("X")), ("2", odds_map.get("2"))] if has_draw else [("1", odds_map.get("1")), ("2", odds_map.get("2"))]
    cls = "odds-row compact" if compact else "odds-row"
    pills = []
    for idx, (label, val) in enumerate(entries):
        val_txt = f"{float(val):.2f}" if isinstance(val, (int, float)) else "—"
        hi = " primary" if idx == 0 else ""
        pills.append(
            f'<div class="odd-pill{hi}"><span class="odd-k">{html.escape(label)}</span><span class="odd-v">{html.escape(val_txt)}</span></div>'
        )
    return f'<div class="{cls}">{"".join(pills)}</div>'


def _build_footer_html(payments: list[str], platform_label: str, is_en: bool) -> str:
    pay_text = " · ".join(str(p) for p in payments[:4]) if payments else ("Instant payouts" if is_en else "Paiements instantanés")
    return (
        f'<footer class="footer">'
        f'  <div class="footer-pay">{html.escape(pay_text)}</div>'
        f'  <div class="footer-brand">{html.escape(platform_label)}</div>'
        f'  <div class="age-badge">-18</div>'
        f'</footer>'
    )


def _build_cta_card_html(headline: str, subline: str, cta: str, platform_label: str) -> str:
    safe_h = html.escape(headline)
    safe_s = html.escape(subline)
    safe_c = html.escape(cta)
    safe_p = html.escape(platform_label.upper())
    return (
        f'<section class="cta-card">'
        f'  <div class="cta-kicker">{safe_p}</div>'
        f'  <h2 class="cta-headline">{safe_h}</h2>'
        f'  <p class="cta-subline">{safe_s}</p>'
        f'  <div class="cta-btn"><span>{safe_c}</span><span class="cta-arrow">&#x276F;</span></div>'
        f'</section>'
    )


def _render_agency_html(
    layout: AgencyLayout,
    width: int,
    height: int,
    tokens: dict[str, str],
    bg_uri: str | None,
    bg_is_fallback_photo: bool,
    brand_html: str,
    platform_label: str,
    competition: str,
    league_uri: str | None,
    kickoff_label: str,
    team_a: str,
    team_b: str,
    badge_a_uri: str | None,
    badge_b_uri: str | None,
    odds_map: dict[str, Any],
    slate_entries: list[dict[str, Any]],
    headline: str,
    subline: str,
    cta: str,
    payments: list[str],
    is_live: bool,
    live_score: dict[str, Any] | None,
    is_en: bool,
) -> str:
    if bg_uri:
        bg_filter = "blur(5px) brightness(0.42) saturate(1.1)" if bg_is_fallback_photo else "brightness(0.76) saturate(1.06)"
        bg_layer_html = f'<div class="bg-image" style="background-image:url(\'{bg_uri}\');filter:{bg_filter};transform:scale(1.05);"></div>'
    else:
        bg_layer_html = ""

    score_txt = ""
    if is_live and live_score and live_score.get("home") is not None and live_score.get("away") is not None:
        score_txt = f" {live_score['home']}-{live_score['away']}"
    live_pill_html = (
        f'<div class="live-pill"><span class="live-dot"></span>{"LIVE" if is_en else "EN DIRECT"}{html.escape(score_txt)}</div>'
        if is_live
        else ""
    )
    league_img_html = f'<img class="league-logo" src="{league_uri}" alt="" />' if league_uri else ""
    safe_comp = html.escape((competition or "SPORTS").upper())
    safe_kickoff = html.escape(kickoff_label)
    safe_a = html.escape(team_a.upper())
    safe_b = html.escape(team_b.upper())
    has_both = bool(badge_a_uri and badge_b_uri)
    footer_html = _build_footer_html(payments, platform_label, is_en)
    cta_html = _build_cta_card_html(headline, subline, cta, platform_label)
    matchday_label = ("LIVE MATCH" if is_live else "MATCH DAY") if is_en else ("MATCH EN DIRECT" if is_live else "JOUR DE MATCH")

    if layout == "agency_gameweek_slate":
        cards_html = []
        for entry in slate_entries[:3]:
            ea = html.escape(str(entry["team_a"]).upper())
            eb = html.escape(str(entry["team_b"]).upper())
            ua = entry.get("badge_a_uri")
            ub = entry.get("badge_b_uri")
            both_row = bool(ua and ub)
            odds_h = _build_odds_html(entry.get("odds") or {}, compact=True)
            if both_row:
                row_inner = (
                    f'<div class="gw-team left"><div class="crest-wrap sm"><img src="{ua}" alt="" /></div><span>{ea}</span></div>'
                    f'<div class="vs-circle sm">VS</div>'
                    f'<div class="gw-team right"><span>{eb}</span><div class="crest-wrap sm"><img src="{ub}" alt="" /></div></div>'
                )
            else:
                row_inner = (
                    f'<div class="gw-team left solo"><span>{ea}</span></div>'
                    f'<div class="vs-circle sm">VS</div>'
                    f'<div class="gw-team right solo"><span>{eb}</span></div>'
                )
            cards_html.append(f'<div class="gw-card"><div class="gw-top">{row_inner}</div>{odds_h}</div>')

        title_gw = "TOP FIXTURES" if is_en else "AFFICHE DE LA JOURNÉE"
        body_html = f"""
        <main class="layout-slate">
          <div class="top-bar">{brand_html}{live_pill_html}</div>
          <header class="slate-header">
            <h1 class="display-xl">{title_gw}</h1>
            <div class="comp-chip">{league_img_html}<span>{safe_comp}</span></div>
          </header>
          <section class="gw-stack">{"".join(cards_html)}</section>
          {cta_html}
        </main>
        {footer_html}
        """
    elif layout == "agency_banner_crest":
        if has_both:
            matchup_html = f"""
            <div class="crest-arena">
              <div class="crest-col">
                <div class="crest-wrap xl"><img src="{badge_a_uri}" alt="" /></div>
                <div class="team-label">{safe_a}</div>
              </div>
              <div class="vs-circle lg">VS</div>
              <div class="crest-col">
                <div class="crest-wrap xl"><img src="{badge_b_uri}" alt="" /></div>
                <div class="team-label">{safe_b}</div>
              </div>
            </div>
            """
        else:
            matchup_html = f"""
            <div class="typo-arena">
              <div class="team-xxl">{safe_a}</div>
              <div class="vs-circle md">VS</div>
              <div class="team-xxl">{safe_b}</div>
            </div>
            """
        body_html = f"""
        <main class="layout-banner">
          <div class="top-bar">{brand_html}{live_pill_html}</div>
          <div class="pennant-wrap">
            <div class="pennant">
              {league_img_html}
              <div class="pennant-comp">{safe_comp}</div>
              <h1 class="pennant-title">{matchday_label}</h1>
              {f'<div class="kickoff-accent">{safe_kickoff}</div>' if safe_kickoff else ''}
            </div>
          </div>
          {matchup_html}
          <section class="scoreboard-glass">
            <div class="odds-cap">{"OFFICIAL ODDS" if is_en else "COTES OFFICIELLES"}</div>
            {_build_odds_html(odds_map)}
          </section>
          {cta_html}
        </main>
        {footer_html}
        """
    elif layout == "agency_broadcast_wide":
        if has_both:
            left_matchup = f"""
            <div class="wide-crests">
              <div class="crest-col">
                <div class="crest-wrap lg"><img src="{badge_a_uri}" alt="" /></div>
                <div class="team-label sm">{safe_a}</div>
              </div>
              <div class="vs-circle md">VS</div>
              <div class="crest-col">
                <div class="crest-wrap lg"><img src="{badge_b_uri}" alt="" /></div>
                <div class="team-label sm">{safe_b}</div>
              </div>
            </div>
            """
        else:
            left_matchup = f"""
            <div class="typo-arena wide">
              <div class="team-xxl wide">{safe_a}</div>
              <div class="vs-circle sm">VS</div>
              <div class="team-xxl wide">{safe_b}</div>
            </div>
            """
        body_html = f"""
        <main class="layout-wide">
          <div class="top-bar">{brand_html}{live_pill_html}</div>
          <div class="wide-grid">
            <div class="wide-left">
              <div class="comp-chip">{league_img_html}<span>{safe_comp}</span></div>
              {left_matchup}
              {f'<div class="kickoff-pill">{safe_kickoff}</div>' if safe_kickoff else ''}
            </div>
            <div class="wide-right">
              <div class="broadcast-panel">
                <div class="broadcast-accent-bar"></div>
                <div class="panel-kicker">{matchday_label}</div>
                <div class="odds-cap">{"OFFICIAL ODDS" if is_en else "COTES OFFICIELLES"}</div>
                {_build_odds_html(odds_map)}
                <div class="panel-divider"></div>
                {cta_html}
              </div>
            </div>
          </div>
        </main>
        {footer_html}
        """
    else:  # agency_clash_square (1080x1080)
        if has_both:
            sq_matchup = f"""
            <div class="crest-arena sq">
              <div class="crest-col">
                <div class="crest-wrap lg"><img src="{badge_a_uri}" alt="" /></div>
                <div class="team-label">{safe_a}</div>
              </div>
              <div class="vs-circle md">VS</div>
              <div class="crest-col">
                <div class="crest-wrap lg"><img src="{badge_b_uri}" alt="" /></div>
                <div class="team-label">{safe_b}</div>
              </div>
            </div>
            """
        else:
            sq_matchup = f"""
            <div class="typo-arena sq">
              <div class="team-xxl">{safe_a}</div>
              <div class="vs-circle sm">VS</div>
              <div class="team-xxl">{safe_b}</div>
            </div>
            """
        body_html = f"""
        <main class="layout-square">
          <div class="top-bar">{brand_html}{live_pill_html}</div>
          <header class="sq-header">
            <div class="comp-chip">{league_img_html}<span>{safe_comp}</span></div>
            <h1 class="display-xl sq">{matchday_label}</h1>
            {f'<div class="kickoff-pill">{safe_kickoff}</div>' if safe_kickoff else ''}
          </header>
          {sq_matchup}
          <section class="sq-odds">{_build_odds_html(odds_map)}</section>
          {cta_html}
        </main>
        {footer_html}
        """

    return f"""<!DOCTYPE html>
<html lang="{'en' if is_en else 'fr'}">
<head>
<meta charset="utf-8" />
<style>
  :root {{
    --p: {tokens['primary']};
    --p-rgb: {tokens['primary_rgb']};
    --p-dark: {tokens['primary_dark']};
    --p-bright: {tokens['primary_bright']};
    --on-p: {tokens['on_primary']};
    --acc: {tokens['accent']};
    --acc-rgb: {tokens['accent_rgb']};
    --on-acc: {tokens['on_accent']};
    --bg: {tokens['bg_base']};
    --bg-deep: {tokens['bg_deep']};
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px; height: {height}px; overflow: hidden;
    background: var(--bg-deep);
    color: #FFFFFF;
    font-family: 'Segoe UI', 'Bahnschrift', 'Inter', Arial, sans-serif;
    position: relative;
  }}
  .bg-image {{
    position: absolute; inset: 0;
    background-size: cover; background-position: center;
    z-index: 0;
  }}
  .bg-mesh {{
    position: absolute; inset: 0; z-index: 1;
    background:
      radial-gradient(ellipse 72% 48% at 50% 18%, rgba(var(--p-rgb), 0.36) 0%, transparent 72%),
      radial-gradient(ellipse 65% 42% at 15% 88%, rgba(var(--acc-rgb), 0.16) 0%, transparent 70%),
      linear-gradient(180deg, rgba(8,11,18,0.58) 0%, rgba(8,11,18,0.44) 48%, rgba(8,11,18,0.88) 100%);
  }}
  .top-bar {{
    position: relative; z-index: 4;
    display: flex; align-items: center; justify-content: space-between;
    width: 100%;
  }}
  .partner-brand {{
    display: inline-flex; align-items: center; gap: 12px;
    padding: 9px 18px 9px 12px;
    border-radius: 999px;
    background: rgba(10, 14, 22, 0.72);
    border: 1px solid rgba(255,255,255,0.16);
    backdrop-filter: blur(12px);
  }}
  .partner-bar {{
    width: 6px; height: 24px; border-radius: 4px;
    background: linear-gradient(180deg, var(--p-bright), var(--p));
    box-shadow: 0 0 12px rgba(var(--p-rgb), 0.8);
  }}
  .partner-name {{
    font-size: 20px; font-weight: 900; letter-spacing: 0.08em;
    color: #FFFFFF;
  }}
  .partner-logo-img img {{
    max-height: 46px; max-width: 210px; object-fit: contain;
    filter: drop-shadow(0 4px 10px rgba(0,0,0,0.45));
  }}
  .live-pill {{
    display: inline-flex; align-items: center; gap: 9px;
    padding: 8px 18px; border-radius: 999px;
    background: #DC2626; color: #FFFFFF;
    font-size: 14px; font-weight: 800; letter-spacing: 0.06em;
    border: 1.5px solid rgba(255,255,255,0.45);
    box-shadow: 0 4px 18px rgba(220,38,38,0.45);
  }}
  .live-dot {{
    width: 9px; height: 9px; border-radius: 50%; background: #FFFFFF;
  }}
  .comp-chip {{
    display: inline-flex; align-items: center; gap: 10px;
    padding: 8px 20px; border-radius: 999px;
    background: linear-gradient(135deg, var(--p), var(--p-dark));
    color: var(--on-p);
    font-size: 16px; font-weight: 800; letter-spacing: 0.1em;
    box-shadow: 0 8px 24px rgba(var(--p-rgb), 0.35);
  }}
  .league-logo {{
    width: 34px; height: 34px; object-fit: contain;
    background: rgba(255,255,255,0.92); border-radius: 50%; padding: 3px;
  }}
  .pennant .league-logo {{
    width: 78px; height: 78px; padding: 8px;
    background: rgba(255,255,255,0.96);
    box-shadow: 0 10px 26px rgba(0,0,0,0.35);
    margin-bottom: 10px;
  }}
  .display-xl {{
    font-family: 'Segoe UI Black', 'Bahnschrift', 'Segoe UI', Arial, sans-serif;
    font-size: 62px; font-weight: 900; letter-spacing: 0.02em;
    text-transform: uppercase; line-height: 1.02;
    text-shadow: 0 8px 28px rgba(0,0,0,0.62);
  }}
  .display-xl.sq {{ font-size: 68px; margin-top: 12px; }}
  .crest-wrap {{
    position: relative; display: flex; align-items: center; justify-content: center;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0.06) 52%, transparent 74%);
  }}
  .crest-wrap::after {{
    content: ''; position: absolute; inset: 8%; border-radius: 50%;
    box-shadow: 0 0 42px rgba(var(--p-rgb), 0.32);
    pointer-events: none;
  }}
  .crest-wrap.xl {{ width: 224px; height: 224px; }}
  .crest-wrap.xl img {{ width: 178px; height: 178px; object-fit: contain; filter: drop-shadow(0 12px 24px rgba(0,0,0,0.6)); }}
  .crest-wrap.lg {{ width: 176px; height: 176px; }}
  .crest-wrap.lg img {{ width: 142px; height: 142px; object-fit: contain; filter: drop-shadow(0 10px 20px rgba(0,0,0,0.55)); }}
  .crest-wrap.sm {{ width: 88px; height: 88px; flex-shrink: 0; }}
  .crest-wrap.sm img {{ width: 68px; height: 68px; object-fit: contain; filter: drop-shadow(0 5px 12px rgba(0,0,0,0.5)); }}
  .vs-circle {{
    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
    border-radius: 50%;
    background: linear-gradient(135deg, var(--p-bright), var(--p));
    color: var(--on-p);
    font-weight: 900; letter-spacing: 0.04em;
    border: 2px solid rgba(255,255,255,0.75);
    box-shadow: 0 8px 24px rgba(var(--p-rgb), 0.48);
  }}
  .vs-circle.lg {{ width: 72px; height: 72px; font-size: 24px; }}
  .vs-circle.md {{ width: 62px; height: 62px; font-size: 20px; }}
  .vs-circle.sm {{ width: 52px; height: 52px; font-size: 16px; }}
  .crest-col {{
    display: flex; flex-direction: column; align-items: center; gap: 14px;
    flex: 1; min-width: 0;
  }}
  .team-label {{
    font-size: 25px; font-weight: 900; letter-spacing: 0.03em;
    text-align: center; line-height: 1.1;
    text-shadow: 0 4px 16px rgba(0,0,0,0.7);
    max-width: 340px;
  }}
  .team-label.sm {{ font-size: 21px; max-width: 240px; }}
  .typo-arena {{
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 16px; width: 100%; padding: 14px 20px;
  }}
  .team-xxl {{
    font-family: 'Segoe UI Black', 'Bahnschrift', Arial, sans-serif;
    font-size: 48px; font-weight: 900; text-align: center; line-height: 1.05;
    text-shadow: 0 6px 22px rgba(0,0,0,0.68);
  }}
  .team-xxl.wide {{ font-size: 40px; }}
  .odds-cap {{
    font-size: 12px; font-weight: 800; letter-spacing: 0.16em;
    color: rgba(255,255,255,0.72); text-transform: uppercase; margin-bottom: 10px;
    text-align: center;
  }}
  .odds-row {{
    display: flex; align-items: stretch; justify-content: center; gap: 14px;
  }}
  .odd-pill {{
    min-width: 126px; padding: 10px 18px; border-radius: 14px;
    background: rgba(255,255,255,0.96); color: #0F172A;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    box-shadow: 0 8px 20px rgba(0,0,0,0.32);
  }}
  .odd-pill.primary {{
    background: linear-gradient(135deg, var(--p-bright), var(--p));
    color: var(--on-p);
    box-shadow: 0 8px 22px rgba(var(--p-rgb), 0.45);
  }}
  .odd-k {{ font-size: 12px; font-weight: 800; opacity: 0.78; letter-spacing: 0.08em; }}
  .odd-v {{ font-size: 28px; font-weight: 900; line-height: 1.1; }}
  .odds-row.compact .odd-pill {{ min-width: 108px; padding: 7px 14px; border-radius: 12px; }}
  .odds-row.compact .odd-k {{ font-size: 11px; }}
  .odds-row.compact .odd-v {{ font-size: 22px; }}
  .cta-card {{
    position: relative; width: 100%;
    padding: 24px 32px; border-radius: 24px;
    background: linear-gradient(180deg, rgba(16,22,34,0.88) 0%, rgba(10,14,22,0.94) 100%);
    border: 1.5px solid rgba(var(--p-rgb), 0.65);
    box-shadow: 0 18px 42px rgba(0,0,0,0.52), 0 0 36px rgba(var(--p-rgb), 0.22);
    backdrop-filter: blur(18px);
    display: flex; flex-direction: column; align-items: center; text-align: center; gap: 10px;
  }}
  .cta-card::before {{
    content: ''; position: absolute; top: 0; left: 16%; right: 16%; height: 4px;
    border-radius: 0 0 4px 4px;
    background: linear-gradient(90deg, transparent, var(--acc), var(--p-bright), transparent);
  }}
  .cta-kicker {{
    font-size: 12px; font-weight: 900; letter-spacing: 0.18em;
    color: var(--acc); text-transform: uppercase;
  }}
  .cta-headline {{
    font-family: 'Segoe UI Black', 'Bahnschrift', Arial, sans-serif;
    font-size: 29px; font-weight: 900; letter-spacing: 0.02em;
    color: #FFFFFF; text-transform: uppercase; line-height: 1.1;
  }}
  .cta-subline {{
    font-size: 19px; font-weight: 600; line-height: 1.32;
    color: rgba(255,255,255,0.94); max-width: 780px;
  }}
  .cta-btn {{
    margin-top: 6px;
    display: inline-flex; align-items: center; justify-content: center; gap: 14px;
    padding: 15px 36px; border-radius: 999px;
    background: linear-gradient(135deg, var(--p-bright), var(--p));
    color: var(--on-p);
    font-size: 19px; font-weight: 900; letter-spacing: 0.06em; text-transform: uppercase;
    box-shadow: 0 10px 28px rgba(var(--p-rgb), 0.55);
  }}
  .cta-arrow {{ font-size: 16px; }}
  .kickoff-pill {{
    margin-top: 12px;
    padding: 8px 22px; border-radius: 999px;
    background: rgba(12,16,24,0.8);
    border: 1px solid rgba(var(--acc-rgb), 0.55);
    color: var(--acc); font-size: 18px; font-weight: 800; letter-spacing: 0.08em;
  }}
  .kickoff-accent {{
    margin-top: 10px;
    font-size: 24px; font-weight: 900; letter-spacing: 0.06em;
    color: var(--acc);
  }}
  .footer {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 64px; z-index: 5;
    padding: 0 38px;
    background: rgba(7, 10, 16, 0.94);
    border-top: 1px solid rgba(255,255,255,0.1);
    display: flex; align-items: center; justify-content: space-between;
  }}
  .footer-pay {{ font-size: 14px; font-weight: 700; color: rgba(255,255,255,0.82); }}
  .footer-brand {{ font-size: 16px; font-weight: 900; color: #FFFFFF; letter-spacing: 0.04em; }}
  .age-badge {{
    width: 36px; height: 36px; border-radius: 50%;
    background: #DC2626; color: #FFFFFF;
    border: 2px solid #FFFFFF;
    display: flex; align-items: center; justify-content: center;
    font-size: 13px; font-weight: 900;
  }}

  /* Layout 1: Gameweek Slate (1080x1350) */
  .layout-slate {{
    position: relative; z-index: 3; height: calc(100% - 64px);
    padding: 34px 44px 32px;
    display: flex; flex-direction: column; justify-content: space-between; align-items: center;
  }}
  .slate-header {{ display: flex; flex-direction: column; align-items: center; gap: 14px; text-align: center; }}
  .gw-stack {{ width: 100%; display: flex; flex-direction: column; gap: 22px; }}
  .gw-card {{
    position: relative; width: 100%; padding: 20px 28px 18px;
    border-radius: 22px;
    background: rgba(14, 19, 30, 0.80);
    border: 1px solid rgba(255,255,255,0.14);
    backdrop-filter: blur(20px);
    box-shadow: 0 14px 34px rgba(0,0,0,0.44);
    display: flex; flex-direction: column; gap: 14px;
    overflow: hidden;
  }}
  .gw-card::before {{
    content: ''; position: absolute; left: 0; top: 18%; bottom: 18%; width: 6px;
    border-radius: 0 6px 6px 0;
    background: linear-gradient(180deg, var(--acc), var(--p));
  }}
  .gw-top {{
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
  }}
  .gw-team {{
    flex: 1; display: flex; align-items: center; gap: 16px; min-width: 0;
    font-size: 26px; font-weight: 900; letter-spacing: 0.02em;
    color: #FFFFFF; line-height: 1.08;
  }}
  .gw-team.left {{ justify-content: flex-start; text-align: left; }}
  .gw-team.right {{ justify-content: flex-end; text-align: right; }}
  .gw-team.solo.left {{ justify-content: center; text-align: center; }}
  .gw-team.solo.right {{ justify-content: center; text-align: center; }}

  /* Layout 2: Banner Crest (1080x1350) */
  .layout-banner {{
    position: relative; z-index: 3; height: calc(100% - 64px);
    padding: 0 44px 34px;
    display: flex; flex-direction: column; justify-content: space-between; align-items: center;
  }}
  .layout-banner .top-bar {{ position: absolute; top: 30px; left: 38px; right: 38px; width: auto; }}
  .pennant-wrap {{ width: 580px; margin: 0 auto; filter: drop-shadow(0 18px 34px rgba(0,0,0,0.58)); }}
  .pennant {{
    padding: 40px 36px 68px;
    background: linear-gradient(180deg, rgba(16,22,34,0.96) 0%, rgba(var(--p-rgb), 0.28) 100%);
    clip-path: polygon(0 0, 100% 0, 100% 80%, 50% 100%, 0 80%);
    border-top: 5px solid var(--p);
    display: flex; flex-direction: column; align-items: center; text-align: center;
  }}
  .pennant-comp {{ font-size: 16px; font-weight: 800; letter-spacing: 0.16em; color: rgba(255,255,255,0.86); }}
  .pennant-title {{
    margin-top: 8px;
    font-family: 'Segoe UI Black', 'Bahnschrift', Arial, sans-serif;
    font-size: 56px; font-weight: 900; color: #FFFFFF; line-height: 1.02;
  }}
  .crest-arena {{
    width: 100%; display: flex; align-items: center; justify-content: space-around; gap: 20px;
    padding: 8px 10px;
  }}
  .scoreboard-glass {{
    width: 100%; padding: 20px 28px;
    border-radius: 22px;
    background: rgba(14, 19, 30, 0.78);
    border: 1px solid rgba(255,255,255,0.14);
    backdrop-filter: blur(16px);
  }}

  /* Layout 3: Broadcast Wide (1280x720) */
  .layout-wide {{
    position: relative; z-index: 3; height: calc(100% - 64px);
    padding: 28px 46px 26px;
    display: flex; flex-direction: column; gap: 18px;
  }}
  .wide-grid {{
    flex: 1; display: grid; grid-template-columns: 1.15fr 0.95fr; gap: 36px; align-items: center;
  }}
  .wide-left {{
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 22px;
    text-align: center;
  }}
  .wide-crests {{
    width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 14px;
  }}
  .broadcast-panel {{
    position: relative; width: 100%; padding: 26px 28px 24px;
    border-radius: 24px;
    background: rgba(12, 16, 26, 0.84);
    border: 1px solid rgba(255,255,255,0.14);
    backdrop-filter: blur(20px);
    box-shadow: 0 20px 44px rgba(0,0,0,0.52);
    display: flex; flex-direction: column; align-items: center;
  }}
  .broadcast-accent-bar {{
    position: absolute; top: 0; left: 20%; right: 20%; height: 4px;
    border-radius: 0 0 4px 4px; background: var(--p);
  }}
  .panel-kicker {{
    font-size: 16px; font-weight: 900; letter-spacing: 0.16em; color: var(--acc); margin-bottom: 10px;
  }}
  .panel-divider {{ width: 80%; height: 1px; background: rgba(255,255,255,0.12); margin: 18px 0 14px; }}
  .broadcast-panel .cta-card {{
    background: transparent; border: none; box-shadow: none; padding: 0; backdrop-filter: none;
  }}
  .broadcast-panel .cta-card::before {{ display: none; }}
  .broadcast-panel .cta-kicker {{ display: none; }}
  .broadcast-panel .cta-headline {{ font-size: 24px; }}
  .broadcast-panel .cta-subline {{ font-size: 16px; }}
  .broadcast-panel .cta-btn {{ padding: 13px 28px; font-size: 16px; }}

  /* Layout 4: Clash Square (1080x1080) */
  .layout-square {{
    position: relative; z-index: 3; height: calc(100% - 64px);
    padding: 32px 44px 28px;
    display: flex; flex-direction: column; justify-content: space-between; align-items: center;
  }}
  .sq-header {{ display: flex; flex-direction: column; align-items: center; text-align: center; }}
  .sq-odds {{ width: 100%; }}
</style>
</head>
<body>
  {bg_layer_html}
  <div class="bg-mesh"></div>
  {body_html}
</body>
</html>"""


def render_html_to_png(html_doc: str, width: int, height: int, output_path: Path) -> Path:
    """Rend une page HTML/CSS autonome en PNG haute netteté via Playwright/Chromium."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    exec_path = _find_browser_executable()
    with sync_playwright() as p:
        launch_kwargs: dict[str, Any] = {"headless": True}
        if exec_path:
            launch_kwargs["executable_path"] = exec_path
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.set_content(html_doc, wait_until="load")
            page.screenshot(path=str(output_path), full_page=False, type="png")
        finally:
            browser.close()
    return output_path


def export_agency_poster(
    *,
    brief: MarketingBriefV2,
    output_path: Path,
    brand_meta: dict[str, Any],
    competition: str,
    team_a: str,
    team_b: str,
    badge_a: Image.Image | None,
    badge_b: Image.Image | None,
    league_badge: Image.Image | None,
    slate_matches: list[dict[str, Any]],
    odds_map: dict[str, Any],
    kickoff_raw: str,
    headline: str,
    subline: str,
    cta: str,
    payments: list[str],
    platform_label: str,
    theme_name: str,
    is_live: bool,
    live_score: dict[str, Any] | None,
    is_en: bool,
    enable_ai_backdrop: bool,
    settings: Settings,
    layout_override: str | None = None,
    fallback_photo: Image.Image | None = None,
    ai_cache_dir: Path | None = None,
) -> Path:
    layout = resolve_agency_layout(layout_override, len(slate_matches), is_live, theme_name)
    width, height = AGENCY_LAYOUT_DIMENSIONS[layout]
    tokens = _build_brand_tokens(brand_meta)

    bg_uri: str | None = None
    bg_is_fallback_photo = False
    if enable_ai_backdrop:
        ai_path = generate_ai_sport_backdrop(
            theme_name=theme_name,
            primary_hex=tokens["primary"],
            target_size=(width, height),
            settings=settings,
            cache_dir=ai_cache_dir,
        )
        if ai_path is not None and ai_path.exists():
            bg_uri = _file_to_data_uri(ai_path)
    if bg_uri is None and fallback_photo is not None:
        bg_uri = _pil_to_data_uri(fallback_photo, fmt="JPEG")
        bg_is_fallback_photo = True

    headline_e, subline_e, cta_e = _enrich_cta_with_partner(headline, subline, cta, platform_label, is_en)
    brand_html = _build_brand_header_html(brand_meta, platform_label)
    league_uri = _pil_to_data_uri(league_badge) if league_badge is not None else None
    badge_a_uri = _pil_to_data_uri(badge_a) if badge_a is not None else None
    badge_b_uri = _pil_to_data_uri(badge_b) if badge_b is not None else None

    slate_entries: list[dict[str, Any]] = []
    for entry in slate_matches[:3]:
        ba = entry.get("badge_a")
        bb = entry.get("badge_b")
        slate_entries.append(
            {
                "team_a": entry.get("team_a") or team_a,
                "team_b": entry.get("team_b") or team_b,
                "badge_a_uri": _pil_to_data_uri(ba) if ba is not None else None,
                "badge_b_uri": _pil_to_data_uri(bb) if bb is not None else None,
                "odds": entry.get("odds") or {},
            }
        )
    if not slate_entries:
        slate_entries = [
            {
                "team_a": team_a,
                "team_b": team_b,
                "badge_a_uri": badge_a_uri,
                "badge_b_uri": badge_b_uri,
                "odds": odds_map,
            }
        ]

    html_doc = _render_agency_html(
        layout=layout,
        width=width,
        height=height,
        tokens=tokens,
        bg_uri=bg_uri,
        bg_is_fallback_photo=bg_is_fallback_photo,
        brand_html=brand_html,
        platform_label=platform_label,
        competition=competition,
        league_uri=league_uri,
        kickoff_label=_format_kickoff(kickoff_raw, is_en),
        team_a=team_a,
        team_b=team_b,
        badge_a_uri=badge_a_uri,
        badge_b_uri=badge_b_uri,
        odds_map=odds_map,
        slate_entries=slate_entries,
        headline=headline_e,
        subline=subline_e,
        cta=cta_e,
        payments=payments,
        is_live=is_live,
        live_score=live_score,
        is_en=is_en,
    )
    return render_html_to_png(html_doc, width, height, output_path)
