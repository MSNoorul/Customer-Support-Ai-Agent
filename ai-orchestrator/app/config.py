from decimal import Decimal
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm.pricing import PRICES


class Settings(BaseSettings):
    """Settings come from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr
    business_api_url: str = "http://localhost:8090"
    redis_url: str = "redis://localhost:56379/0"
    log_level: str = "INFO"

    # Access tokens are issued by business-api (docs/security.md §4).
    jwt_issuer: str = "business-api"
    jwt_audience: str = "ai-support"

    # LLM. "fake" lets the stack, CI and load tests run without a key or cost.
    # "gemini" is a stand-in for evals while Claude has no credit (ADR-0010).
    llm_provider: Literal["anthropic", "gemini", "fake"] = "fake"
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    router_model: str = "claude-haiku-5-5"
    reply_model: str = "claude-sonnet-5-5"

    # Embeddings for the knowledge base (ADR-0011). Changing the model means loading it again.
    embedding_provider: Literal["gemini", "fake"] = "fake"
    embedding_model: str = "gemini-embedding-2"

    # Run limits (NFR-11, NFR-20, ADR-0009). All LLM calls in a run share one deadline so the
    # fallback reply arrives within 10 s when the provider is down.
    llm_deadline_seconds: float = 8.0
    router_timeout_seconds: float = 3.0
    reply_first_token_seconds: float = 3.0
    run_timeout_seconds: float = 30.0
    stale_run_seconds: float = 45.0
    daily_llm_budget_usd: Decimal = Decimal("2.00")
    history_messages: int = 20

    @model_validator(mode="after")
    def embedding_provider_is_complete(self) -> "Settings":
        if self.embedding_provider == "gemini":
            if not self.gemini_api_key:
                raise ValueError("GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini")
            if not self.embedding_model.startswith("gemini-embedding-"):
                raise ValueError(
                    f"EMBEDDING_MODEL={self.embedding_model} is not a gemini-embedding-* model"
                )
        return self

    @model_validator(mode="after")
    def llm_provider_is_complete(self) -> "Settings":
        if self.llm_provider == "fake":
            return self
        key, prefix = {
            "anthropic": (self.anthropic_api_key, "claude-"),
            "gemini": (self.gemini_api_key, "gemini-"),
        }[self.llm_provider]
        name = self.llm_provider.upper()
        if not key:
            raise ValueError(f"{name}_API_KEY is required when LLM_PROVIDER={self.llm_provider}")
        # The defaults are Claude models, so switching provider without the models fails here
        # instead of on the first chat.
        for var, model in (("ROUTER_MODEL", self.router_model), ("REPLY_MODEL", self.reply_model)):
            if not model.startswith(prefix):
                raise ValueError(f"{var}={model} is not a {prefix}* model for {name}")
            # An unpriced model costs $0, which would switch off the daily budget (NFR-18).
            if model not in PRICES:
                raise ValueError(f"{var}={model} has no price in app/llm/pricing.py")
        return self
