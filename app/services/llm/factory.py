"""LLM service factory — the single dispatch point for provider selection.

Callers import only `get_llm_service` and `get_llm_chain`. They never import
concrete provider classes. This is the only file in the system that contains
`if provider == "..."` logic.

Singletons are keyed on (provider, model) so different model configurations
get separate cached instances while the common case reuses a single client.

Note on config.py:
  `llm_provider: str = "groq"` must be present in Settings. It controls
  which provider get_llm_service() returns when called with provider=None.
"""

import structlog

from app.core.config import settings
from app.services.llm.base import LLMService

log = structlog.stdlib.get_logger()

# Module-level registry: (provider, model) -> LLMService instance
_registry: dict[tuple[str, str], LLMService] = {}

_GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
_GEMINI_DEFAULT_MODEL = "gemini-2.0-flash-exp"


def get_llm_service(provider: str | None = None, model: str | None = None) -> LLMService:
    """Return a singleton LLMService for the requested provider.

    Args:
        provider: "groq" or "gemini". Defaults to settings.llm_provider when None.
        model:    Override the default model for the chosen provider.
                  Defaults to the provider's built-in default when None.

    Returns:
        A cached LLMService instance for the (provider, model) pair.

    Raises:
        ValueError: When provider is not a recognised string.

    Example::

        from app.services.llm import get_llm_service, LLMRequest

        service = get_llm_service()
        response = await service.generate(LLMRequest(user_prompt="Hello"))
    """
    resolved_provider = provider or settings.llm_provider

    if resolved_provider == "groq":
        resolved_model = model or _GROQ_DEFAULT_MODEL
    elif resolved_provider == "gemini":
        resolved_model = model or _GEMINI_DEFAULT_MODEL
    else:
        raise ValueError(
            f"Unknown LLM provider: {resolved_provider!r}. "
            "Valid options are: 'groq', 'gemini'."
        )

    cache_key = (resolved_provider, resolved_model)
    if cache_key not in _registry:
        _registry[cache_key] = _create_service(resolved_provider, resolved_model)
        log.info(
            "llm_service_created",
            provider=resolved_provider,
            model=resolved_model,
        )

    return _registry[cache_key]


def get_llm_chain() -> list[LLMService]:
    """Return [GroqService, GeminiService] for ordered fallback logic.

    The caller is responsible for trying them in sequence and catching
    LLMRateLimitError / LLMTimeoutError to trigger the fallback. Example::

        primary, fallback = get_llm_chain()
        try:
            return await primary.generate(request)
        except (LLMRateLimitError, LLMTimeoutError):
            return await fallback.generate(request)
    """
    return [get_llm_service("groq"), get_llm_service("gemini")]


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------


def _create_service(provider: str, model: str) -> LLMService:
    """Instantiate the concrete strategy for the given provider + model."""
    if provider == "groq":
        from app.services.llm.groq_service import GroqService

        return GroqService(model=model)
    elif provider == "gemini":
        from app.services.llm.gemini_service import GeminiService

        return GeminiService(model=model)
    else:
        # Should never reach here — get_llm_service validates the provider first.
        raise ValueError(f"Unknown LLM provider: {provider!r}")
