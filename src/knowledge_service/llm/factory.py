from ..config.settings import Settings
from .anthropic import AnthropicLLMClient
from .azure import AzureOpenAILLMClient
from .client import LLMClient
from .fake import FakeLLMClient
from .openai import OpenAILLMClient
from .openrouter import OpenRouterLLMClient


def build_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "openrouter":
        if not settings.openrouter_api_key:
            raise RuntimeError("OPENROUTER_API_KEY is required when LLM_PROVIDER=openrouter")
        return OpenRouterLLMClient(settings.openrouter_api_key, settings.openrouter_llm_model)
    if settings.llm_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return OpenAILLMClient(settings.openai_api_key, settings.openai_llm_model)
    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic")
        return AnthropicLLMClient(settings.anthropic_api_key, settings.anthropic_llm_model)
    if settings.llm_provider == "azure":
        if not (
            settings.azure_openai_api_key
            and settings.azure_openai_endpoint
            and settings.azure_openai_deployment
        ):
            raise RuntimeError(
                "AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, and AZURE_OPENAI_DEPLOYMENT "
                "are all required when LLM_PROVIDER=azure"
            )
        return AzureOpenAILLMClient(
            settings.azure_openai_api_key,
            settings.azure_openai_endpoint,
            settings.azure_openai_deployment,
            settings.azure_openai_api_version,
        )
    return FakeLLMClient()
