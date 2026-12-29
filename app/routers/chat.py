"""Routeur FastAPI V3 : discussions libres avec Kora (Chat + Data Analyst SQL + Packs dry-run)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Cookie, Header, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.agent.chat_orchestrator import (
    delete_chat_thread,
    get_chat_thread_detail,
    handle_chat_message,
    list_chat_threads,
)
from app.routers.deps import AUTH_COOKIE_NAME, AppRuntime


class ChatMessageRequest(BaseModel):
    """Message envoyé par le marketeur dans le chat Kora V3."""

    message: str = Field(..., min_length=1, max_length=1500)
    thread_id: str | None = Field(default=None, max_length=80)
    language: Literal["fr", "en"] = "fr"
    use_cached_campaign: bool = False


def build_chat_router(runtime: AppRuntime) -> APIRouter:
    """Construit les routes `/api/v1/workspace/{slug}/chat/*` isolées par plateforme et utilisateur."""
    router = APIRouter(tags=["Chat Kora V3"])

    @router.get("/api/v1/workspace/{slug}/chat/threads")
    def chat_threads_list(
        slug: str,
        limit: int = Query(default=30, ge=1, le=100),
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        return {
            "threads": list_chat_threads(
                runtime.active_db_url,
                clean_slug,
                limit=limit,
                user_id=connected_user.id,
            )
        }

    @router.get("/api/v1/workspace/{slug}/chat/threads/{thread_id}")
    def chat_thread_detail(
        slug: str,
        thread_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        return get_chat_thread_detail(
            runtime.active_db_url,
            clean_slug,
            thread_id,
            user_id=connected_user.id,
        )

    @router.delete("/api/v1/workspace/{slug}/chat/threads/{thread_id}")
    def chat_thread_delete(
        slug: str,
        thread_id: str,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        return delete_chat_thread(
            runtime.active_db_url,
            clean_slug,
            thread_id,
            user_id=connected_user.id,
        )

    @router.post("/api/v1/workspace/{slug}/chat/message")
    async def chat_send_message(
        slug: str,
        payload: ChatMessageRequest,
        authorization: str | None = Header(default=None),
        cookie_token: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
    ):
        clean_slug, _, connected_user = runtime.authorize_workspace(slug, authorization, cookie_token)
        return await run_in_threadpool(
            handle_chat_message,
            runtime.active_db_url,
            clean_slug,
            connected_user.id,
            payload.message,
            thread_id=payload.thread_id,
            language=payload.language,
            settings=runtime.settings,
            scraper_override=runtime.scraper_override,
            dataset_path_override=runtime.dataset_path_override,
            models_dir_override=runtime.models_dir_override,
            strategy_generator_override=runtime.strategy_generator_override,
            exports_root=runtime.exports_dir_override,
            use_cached_campaign=payload.use_cached_campaign,
        )

    return router
