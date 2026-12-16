"""ASGI entry point. Run with: uvicorn app.main:create_app --factory"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2
from fastapi import FastAPI

from app import errors
from app.api import health
from app.auth.dependency import TokenVerifier
from app.auth.jwks import JwksCache, KeySource
from app.config import Settings
from app.conversations import routes as conversations
from app.conversations.repository import ConversationRepository
from app.db import Database, PostgresDatabase
from app.graphs.chat import ChatAgent
from app.llm.anthropic import AnthropicLLM
from app.llm.base import LLMClient
from app.llm.fake import FakeLLM
from app.llm.gemini import GeminiLLM
from app.runs.runner import RunManager

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    db: Database | None = None,
    *,
    llm: LLMClient | None = None,
    keys: KeySource | None = None,
) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level)
    database = db or PostgresDatabase(settings.database_url.get_secret_value())
    llm = llm or _build_llm(settings)
    http = httpx2.AsyncClient()
    keys = keys or JwksCache(f"{settings.business_api_url}/.well-known/jwks.json", http)

    repo: ConversationRepository | None = None
    runs: RunManager | None = None
    pool = getattr(database, "pool", None)
    if pool is not None:
        repo = ConversationRepository(
            pool, stale_after=timedelta(seconds=settings.stale_run_seconds)
        )
        agent = ChatAgent(
            llm,
            spent_today=repo.spent_today_usd,
            daily_budget=settings.daily_llm_budget_usd,
            llm_deadline=settings.llm_deadline_seconds,
            router_timeout=settings.router_timeout_seconds,
            first_token_timeout=settings.reply_first_token_seconds,
        )
        model = settings.reply_model if settings.llm_provider != "fake" else "fake"
        runs = RunManager(
            repo, agent, model, settings.history_messages, settings.run_timeout_seconds
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await database.open()
        if repo is not None:
            try:
                if taken := await repo.sweep_stale():
                    logger.warning("took over %d stale runs at startup", taken)
            except Exception:
                logger.warning("startup sweep skipped: database not ready", exc_info=True)
        try:
            yield
        finally:
            if runs is not None:
                await runs.shutdown()
            await llm.close()
            await http.aclose()
            await database.close()

    app = FastAPI(title="ai-orchestrator", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = database
    app.state.repo = repo
    app.state.runs = runs
    app.state.verifier = TokenVerifier(keys, settings.jwt_issuer, settings.jwt_audience)
    errors.install(app)
    app.include_router(health.router)
    app.include_router(conversations.router)
    return app


def _build_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider == "anthropic":
        assert settings.anthropic_api_key is not None  # noqa: S101 - enforced by Settings
        return AnthropicLLM(
            settings.anthropic_api_key.get_secret_value(),
            settings.router_model,
            settings.reply_model,
        )
    if settings.llm_provider == "gemini":
        assert settings.gemini_api_key is not None  # noqa: S101 - enforced by Settings
        return GeminiLLM(
            settings.gemini_api_key.get_secret_value(),
            settings.router_model,
            settings.reply_model,
        )
    return FakeLLM()
