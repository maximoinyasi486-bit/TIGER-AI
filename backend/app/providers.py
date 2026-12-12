"""Provider-neutral model interfaces and deterministic routing.

No network client or API credential is assumed here. Concrete providers can
be registered later; when none are usable, the router fails explicitly rather
than pretending that inference succeeded.
"""
from enum import StrEnum
from typing import Literal, Protocol, Sequence

from pydantic import BaseModel, ConfigDict, Field


class ModelCapability(StrEnum):
    TEXT_GENERATION = "text_generation"
    TOOL_CALLING = "tool_calling"
    VISION = "vision"


class ChatMessage(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


class ModelRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    prompt: str = Field(min_length=1, max_length=100_000)
    messages: tuple[ChatMessage, ...] | None = None
    system_instruction: str | None = Field(default=None, max_length=20_000)
    capability: ModelCapability = ModelCapability.TEXT_GENERATION
    max_output_tokens: int = Field(default=2048, ge=1, le=16_384)


class ModelResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    provider_id: str = Field(min_length=1, max_length=100)
    model_id: str = Field(min_length=1, max_length=200)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ModelProvider(Protocol):
    """Contract implemented by local, hosted-free-tier, or paid providers."""

    @property
    def provider_id(self) -> str: ...

    @property
    def is_available(self) -> bool: ...

    def supports(self, capability: ModelCapability) -> bool: ...

    async def generate(self, request: ModelRequest) -> ModelResponse: ...


class NoModelProviderError(RuntimeError):
    """Raised when no configured provider can satisfy a model request."""


class ModelRouter:
    """Select the first available provider supporting the requested capability."""

    def __init__(self, providers: Sequence[ModelProvider] = ()) -> None:
        self._providers = tuple(providers)

    async def generate(self, request: ModelRequest) -> ModelResponse:
        for provider in self._providers:
            if provider.is_available and provider.supports(request.capability):
                response = await provider.generate(request)
                if response.provider_id != provider.provider_id:
                    raise ValueError("Provider response identity does not match selected provider")
                return response
        raise NoModelProviderError(
            f"No available model provider supports '{request.capability.value}'. "
            "Configure a provider or choose a supported local inference runtime."
        )
