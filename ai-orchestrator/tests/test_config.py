"""Settings fail fast on an LLM setup that would only break at the first chat (ADR-0010)."""

import pytest
from pydantic import ValidationError

from app.config import Settings

GEMINI_MODELS = {"router_model": "gemini-3.5-flash-lite", "reply_model": "gemini-3.8-flash"}


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, database_url="postgresql://unused", **overrides)


def test_gemini_provider_requires_gemini_key():
    with pytest.raises(ValidationError, match="GEMINI_API_KEY"):
        settings(llm_provider="gemini", **GEMINI_MODELS)


def test_gemini_provider_rejects_claude_model_names():
    with pytest.raises(ValidationError, match="REPLY_MODEL"):
        settings(
            llm_provider="gemini",
            gemini_api_key="k",
            router_model="gemini-3.5-flash-lite",
            reply_model="claude-sonnet-5-5",
        )


def test_anthropic_provider_rejects_gemini_model_names():
    with pytest.raises(ValidationError, match="ROUTER_MODEL"):
        settings(llm_provider="anthropic", anthropic_api_key="k", router_model="gemini-x")


def test_model_without_a_price_is_rejected_so_the_budget_cannot_go_blind():
    # cost_usd() records $0 for an unknown model, which would switch off the daily cap (NFR-18).
    with pytest.raises(ValidationError, match="no price"):
        settings(
            llm_provider="gemini",
            gemini_api_key="k",
            router_model="gemini-3.5-flash-lite",
            reply_model="gemini-3.8-pro",
        )


def test_gemini_provider_with_key_and_priced_gemini_models_is_valid():
    s = settings(llm_provider="gemini", gemini_api_key="k", **GEMINI_MODELS)
    assert s.llm_provider == "gemini"


def test_gemini_embeddings_require_a_key_even_with_the_fake_llm():
    with pytest.raises(ValidationError, match="GEMINI_API_KEY"):
        settings(embedding_provider="gemini")


def test_gemini_embeddings_reject_another_providers_model():
    with pytest.raises(ValidationError, match="EMBEDDING_MODEL"):
        settings(embedding_provider="gemini", gemini_api_key="k", embedding_model="voyage-4-lite")


def test_embeddings_default_to_the_fake_so_the_stack_starts_without_a_key():
    assert settings().embedding_provider == "fake"
