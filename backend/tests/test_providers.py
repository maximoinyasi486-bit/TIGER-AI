import pytest

from backend.app.providers import (
    ModelCapability,
    ModelRequest,
    ModelResponse,
    ModelRouter,
    NoModelProviderError,
)


class FakeProvider:
    def __init__(self, provider_id: str, *, available: bool = True, capabilities=None):
        self._provider_id = provider_id
        self._available = available
        self._capabilities = set(capabilities or {ModelCapability.TEXT_GENERATION})
        self.calls = 0

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def is_available(self) -> bool:
        return self._available

    def supports(self, capability: ModelCapability) -> bool:
        return capability in self._capabilities

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        return ModelResponse(
            text=f"response to: {request.prompt}",
            provider_id=self.provider_id,
            model_id="fake-model",
        )


@pytest.mark.asyncio
async def test_router_uses_first_available_compatible_provider() -> None:
    unavailable = FakeProvider("offline", available=False)
    compatible = FakeProvider("local-test")
    router = ModelRouter([unavailable, compatible])

    response = await router.generate(ModelRequest(prompt="hello"))

    assert response.provider_id == "local-test"
    assert unavailable.calls == 0
    assert compatible.calls == 1


@pytest.mark.asyncio
async def test_router_reports_missing_provider_instead_of_faking_output() -> None:
    router = ModelRouter([])

    with pytest.raises(NoModelProviderError, match="No available model provider"):
        await router.generate(ModelRequest(prompt="hello"))


@pytest.mark.asyncio
async def test_router_skips_provider_without_required_capability() -> None:
    text_only = FakeProvider("text-only")
    vision = FakeProvider("vision-ready", capabilities={ModelCapability.VISION})
    router = ModelRouter([text_only, vision])

    response = await router.generate(
        ModelRequest(prompt="describe image", capability=ModelCapability.VISION)
    )

    assert response.provider_id == "vision-ready"
    assert text_only.calls == 0


@pytest.mark.asyncio
async def test_router_rejects_mismatched_provider_identity() -> None:
    class MismatchedProvider(FakeProvider):
        async def generate(self, request: ModelRequest) -> ModelResponse:
            return ModelResponse(text="bad", provider_id="another", model_id="fake")

    with pytest.raises(ValueError, match="identity"):
        await ModelRouter([MismatchedProvider("selected")]).generate(
            ModelRequest(prompt="hello")
        )
