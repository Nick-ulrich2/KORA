"""Contrats Pydantic V2 stricts entre le Supervisor et les agents spécialisés Kora V3.

Garantit des passages de relais structurés (`Structured Handoffs`) : aucun chat
libre entre agents, et isolation `multi-tenant` imposée uniquement par le code.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentRunRequest(BaseModel):
    """Demande d'exécution d'un cycle autonome pour UNE plateforme précise."""

    trigger_source: Literal["manual", "scheduler", "churn_spike", "cli", "api"] = "manual"
    language: Literal["fr", "en"] = "fr"
    risk_scope: Literal["Critique", "Modéré", "at_risk"] = "at_risk"
    target_persona: str = Field(default="ALL", min_length=2, max_length=120)
    lever: str = Field(default="Réactivation Match Phare & Rétention", min_length=2, max_length=120)
    promo_note: str | None = Field(default=None, max_length=200)
    recipient_email: str | None = Field(default=None, max_length=160)
    dry_run: bool = False
    idempotency_key: str | None = Field(default=None, max_length=160)
    max_qa_retries: int = Field(default=2, ge=0, le=2)
    refresh_sports: bool = True
    use_vision_qa: bool = True


class ChurnIntelReport(BaseModel):
    """Rapport produit par l'Agent Data/Churn."""

    tenant_slug: str
    has_model: bool
    auto_trained: bool = False
    total_players: int = 0
    critical_count: int = 0
    moderate_count: int = 0
    excluded_rg_count: int = 0
    churn_spike_detected: bool = False
    recommended_persona: str = "ALL"
    top_drivers: list[str] = Field(default_factory=list)


class SportsScoutReport(BaseModel):
    """Rapport produit par l'Agent Veille Sportive."""

    tenant_slug: str
    refreshed: bool = False
    refresh_error: str | None = None
    total_matches: int = 0
    live_count: int = 0
    featured_match_id: str | None = None
    featured_match_label: str = ""
    competition: str = ""
    top_matches: list[dict[str, Any]] = Field(default_factory=list)


class CreativePackReport(BaseModel):
    """Pack complet de 4 pièces généré par l'Agent Stratège + Directeur Artistique."""

    campaign_id: str
    title: str
    model_used: str
    exported_targets_count: int
    pdf_path: str
    excel_path: str
    poster_path: str
    sms_text: str
    poster_layout: str | None = None
    poster_palette: str | None = None
    brief: dict[str, Any] = Field(default_factory=dict)


class CriticQAVerdict(BaseModel):
    """Verdict strict du `Critic QA Gate` avant toute livraison e-mail."""

    passed: bool
    score: int = Field(..., ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    correction_instructions: str = ""
    vision_used: bool = False
    vision_model: str | None = None
    deterministic_checks: dict[str, bool] = Field(default_factory=dict)


class VisionPosterAudit(BaseModel):
    """Schéma retourné par Gemini Vision lors de la relecture visuelle de l'affiche PNG."""

    readable: bool = Field(..., description="Textes, cotes et CTA parfaitement lisibles")
    has_overlap_or_clipping: bool = Field(..., description="Présence de texte coupé ou chevauché")
    matches_sport_theme: bool = Field(..., description="Visuel cohérent avec le sport annoncé")
    has_marketing_cta: bool = Field(..., description="Texte marketing incitatif + bouton CTA visibles")
    score: int = Field(..., ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    fix_hint: str = ""


class AgentStepRecord(BaseModel):
    """Trace horodatée d'une étape exécutée par un agent."""

    agent_name: str
    status: Literal["completed", "failed", "skipped", "retried"]
    duration_ms: float = 0.0
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at_utc: str


class AgentRunResult(BaseModel):
    """Résultat global d'un cycle autonome V3 retourné par le Supervisor."""

    run_id: str
    tenant_slug: str
    idempotency_key: str
    trigger_source: str
    status: Literal[
        "completed",
        "dry_run_completed",
        "skipped_duplicate",
        "failed_qa",
        "failed",
    ]
    resumed_from_checkpoint: bool = False
    attempt_count: int = 0
    campaign_id: str | None = None
    qa_verdict: CriticQAVerdict | None = None
    deliverables: dict[str, Any] = Field(default_factory=dict)
    email_result: dict[str, Any] | None = None
    error_message: str | None = None
    steps: list[AgentStepRecord] = Field(default_factory=list)
    started_at_utc: str
    completed_at_utc: str | None = None
