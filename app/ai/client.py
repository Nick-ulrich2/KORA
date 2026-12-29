"""Client chargé d'appeler Google Gemini et de vérifier la réponse reçue.

Inclut une mémoire de refroidissement (cooldown 3 min) par modèle : si
`gemini-4-hydrogen` ou `gemini-3.8-flash` renvoie un `503` ou un timeout, il
est placé temporairement en fin de file afin d'éviter de perdre 20–60 secondes
à chaque message.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

if TYPE_CHECKING:
    from google import genai

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# Mémoire locale des modèles temporairement instables (nom -> timestamp monotonic fin de pause).
_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}
_COOLDOWN_SECONDS = 300.0
_FAST_FALLBACK_TIMEOUT_MS = 12000  # Minimum imposé par Google Gemini API = 10s.
_COOLDOWN_ERROR_MARKERS = (
    "503",
    "UNAVAILABLE",
    "429",
    "RESOURCE_EXHAUSTED",
    "TIMEOUT",
    "TIMED OUT",
    "DEADLINE",
    "CONNECTERROR",
    "GETADDRINFO",
)


def reset_model_cooldowns() -> None:
    """Vide la mémoire de refroidissement (utile pour les tests unitaires)."""
    _MODEL_COOLDOWN_UNTIL.clear()


def _should_cooldown(error: Exception) -> bool:
    combined = f"{type(error).__name__} {error}".upper()
    return any(marker in combined for marker in _COOLDOWN_ERROR_MARKERS)


def _mark_model_cooldown(model_name: str, seconds: float = _COOLDOWN_SECONDS) -> None:
    _MODEL_COOLDOWN_UNTIL[model_name] = time.monotonic() + max(1.0, seconds)


def _order_candidates_by_health(candidates: list[str]) -> list[str]:
    """Place les modèles sains en premier et ceux en pause (cooldown) en dernier."""
    now = time.monotonic()
    unique: list[str] = []
    for name in candidates:
        clean = (name or "").strip()
        if clean and clean not in unique:
            unique.append(clean)
        if len(unique) == 3:
            break

    healthy = [m for m in unique if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
    cooling = [m for m in unique if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) > now]
    return healthy + cooling


def _build_client(api_key: str, timeout_ms: int) -> genai.Client:
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )


def generate_structured_output(
    user_prompt: str,
    system_prompt: str,
    response_schema: type[T],
    temperature: float = 0.2,
    use_prod_fallback: bool = False,
    settings: Settings | None = None,
    max_models: int = 3,
) -> tuple[T, str]:
    """Envoie une demande à Gemini, valide la réponse et renvoie `(resultat_propre, nom_du_modele)`."""
    app_settings = settings or get_settings()
    if not app_settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY manquante dans .env.")

    requested_models: list[str] = []
    if use_prod_fallback:
        requested_models.extend(app_settings.gemini_prod_models)
        requested_models.append(app_settings.gemini_dev_model)
    else:
        requested_models.append(app_settings.gemini_dev_model)
        requested_models.extend(app_settings.gemini_prod_models)

    requested_models.append("gemini-3.5-flash-lite")
    requested_models.append("gemini-3.5-flash")

    from google.genai import types

    models_to_try = _order_candidates_by_health(requested_models)[: max(1, int(max_models))]

    generation_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=response_schema,
    )

    last_error: Exception | None = None
    for attempt_index, current_model_name in enumerate(models_to_try):
        has_another_model = attempt_index < len(models_to_try) - 1
        attempt_timeout = (
            min(app_settings.gemini_timeout_ms, _FAST_FALLBACK_TIMEOUT_MS)
            if has_another_model
            else app_settings.gemini_timeout_ms
        )
        try:
            gemini_client = _build_client(app_settings.gemini_api_key, attempt_timeout)
            api_response = gemini_client.models.generate_content(
                model=current_model_name,
                contents=user_prompt,
                config=generation_config,
            )
            if not api_response.text:
                raise RuntimeError("Réponse vide renvoyée par l'API Gemini.")

            validated_result = response_schema.model_validate_json(api_response.text)
            # Modèle revenu sain : on enlève une éventuelle pause précédente.
            _MODEL_COOLDOWN_UNTIL.pop(current_model_name, None)
            return validated_result, current_model_name

        except ValidationError as error:
            last_error = error
            logger.warning("Format invalide renvoyé par %s : %s", current_model_name, error)
            if has_another_model:
                continue

        except (ValueError, RuntimeError, OSError) as error:
            last_error = error
            if _should_cooldown(error):
                _mark_model_cooldown(current_model_name)
            logger.warning("Échec Gemini sur %s : %s", current_model_name, error)
            if has_another_model:
                time.sleep(0.2)

        except Exception as error:
            last_error = error
            if _should_cooldown(error):
                _mark_model_cooldown(current_model_name)
            logger.warning("Erreur API Gemini (%s) sur %s : %s", type(error).__name__, current_model_name, error)
            error_message = str(error).upper()
            if "API_KEY" in error_message or "INVALID_ARGUMENT" in error_message:
                break
            if has_another_model:
                time.sleep(0.2)

    raise RuntimeError(f"Échec Gemini ({models_to_try}) : {last_error}")


def analyze_image_structured(
    image_path: Path,
    user_prompt: str,
    system_prompt: str,
    response_schema: type[T],
    temperature: float = 0.1,
    settings: Settings | None = None,
) -> tuple[T, str]:
    """Analyse une image PNG (ex: affiche marketing) avec Gemini Vision et retourne un JSON validé."""
    app_settings = settings or get_settings()
    if not app_settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY manquante dans .env.")
    if not image_path.exists():
        raise FileNotFoundError(f"Image introuvable pour l'audit visuel : {image_path}")

    from google.genai import types

    image_bytes = image_path.read_bytes()
    image_part = types.Part.from_bytes(data=image_bytes, mime_type="image/png")

    models_to_try = _order_candidates_by_health(
        [
            app_settings.gemini_dev_model,
            *app_settings.gemini_prod_models,
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
        ]
    )

    generation_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=response_schema,
    )

    last_error: Exception | None = None
    for idx, model_name in enumerate(models_to_try):
        has_another = idx < len(models_to_try) - 1
        attempt_timeout = (
            min(app_settings.gemini_timeout_ms, _FAST_FALLBACK_TIMEOUT_MS)
            if has_another
            else app_settings.gemini_timeout_ms
        )
        try:
            gemini_client = _build_client(app_settings.gemini_api_key, attempt_timeout)
            api_response = gemini_client.models.generate_content(
                model=model_name,
                contents=[image_part, user_prompt],
                config=generation_config,
            )
            if not api_response.text:
                raise RuntimeError("Réponse vide de Gemini Vision.")
            validated = response_schema.model_validate_json(api_response.text)
            _MODEL_COOLDOWN_UNTIL.pop(model_name, None)
            return validated, model_name
        except Exception as exc:
            last_error = exc
            if _should_cooldown(exc):
                _mark_model_cooldown(model_name)
            logger.warning("Échec Gemini Vision sur %s : %s", model_name, exc)
            if "API_KEY" in str(exc).upper() or "INVALID_ARGUMENT" in str(exc).upper():
                break
            if has_another:
                time.sleep(0.2)

    raise RuntimeError(f"Échec Gemini Vision ({models_to_try}) : {last_error}")
