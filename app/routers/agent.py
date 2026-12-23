"""Routeur FastAPI V3 : déclenchement et suivi temps réel de l'Agent Autonome Kora."""

from __future__ import annotations

from fastapi import APIRouter, Cookie, Header, Query
from fastapi.concurrency import run_in_threadpool

from app.agent.contracts import AgentRunRequest
from app.agent.supervisor import (
    get_agent_global_status,
    get_agent_run_detail,
    list_agent_runs,
    run_autonomous_agent_cycle,
)
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime


def build_agent_router(runtime: AppRuntime) -> APIRouter:
    """Construit les routes de suivi et pilotage `/api/v1/agent/*` et `/workspace/{slug}/agent/*`."""
    router = APIRouter(tags=["Agent Autonome V3"])

    @router.get("/api/v1/agent/status")
    async def agent_live_status(limit: int = Query(default=5, ge=1, le=20)):
        status_data = get_agent_global_status(runtime.active_db_url, limit=limit)
        return {
            **status_data,
            "autonomous_scheduler_enabled": bool(
                runtime.settings.enable_scheduler and runtime.settings.enable_autonomous_agent
            ),
            "interval_minutes": runtime.settings.autonomous_agent_interval_minutes,
        }

    @router.post("/api/v1/workspace/{slug}/agent/run")
    async def trigger_agent_run(
        slug: str,
        payload: AgentRunRequest,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        result = await run_in_threadpool(
            run_autonomous_agent_cycle,
            runtime.active_db_url,
            clean_slug,
            payload,
            settings=runtime.settings,
            scraper_override=runtime.scraper_override,
            dataset_path_override=runtime.dataset_path_override,
            models_dir_override=runtime.models_dir_override,
            strategy_generator_override=runtime.strategy_generator_override,
            exports_root=runtime.exports_dir_override,
        )
        return result.model_dump()

    @router.get("/api/v1/workspace/{slug}/agent/runs")
    async def get_runs_history(
        slug: str,
        limit: int = Query(default=20, ge=1, le=100),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        return list_agent_runs(runtime.active_db_url, clean_slug, limit=limit)

    @router.get("/api/v1/workspace/{slug}/agent/runs/{run_id}")
    async def get_run_detail(
        slug: str,
        run_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, _ = runtime.authorize_workspace(slug, authorization, cookie_token)
        return get_agent_run_detail(runtime.active_db_url, clean_slug, run_id)

    return router
