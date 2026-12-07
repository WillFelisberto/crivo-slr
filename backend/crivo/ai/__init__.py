"""ResearchPilot AI provider abstraction, prompt-injection guards, and local/API engines."""

from crivo.ai.provider import (
    AiProvider,
    AiProviderError,
    AiProviderTimeoutError,
    LocalHeuristicAiProvider,
    OpenAICompatibleAiProvider,
    ProviderRuntimeConfig,
    build_ai_provider,
    sanitize_untrusted_text,
    verify_quote_in_sources,
)

__all__ = [
    "AiProvider",
    "AiProviderError",
    "AiProviderTimeoutError",
    "LocalHeuristicAiProvider",
    "OpenAICompatibleAiProvider",
    "ProviderRuntimeConfig",
    "build_ai_provider",
    "sanitize_untrusted_text",
    "verify_quote_in_sources",
]
