"""Deterministic resource-aware selection for declared model manifests."""
from collections.abc import Iterable

from tiger_cloud.model_runtime import ModelManifest


def select_compatible_model(
    manifests: Iterable[ModelManifest],
    *,
    available_ram_mb: int,
    available_vram_mb: int,
    capability: str,
    reserve_ratio: float = 0.15,
) -> ModelManifest:
    """Choose the lightest compatible model while reserving host memory headroom.

    Resource numbers are operator-supplied measurements, not guessed from a
    hosting-provider plan. This selector never downloads or starts a model.
    """
    if available_ram_mb < 1 or available_vram_mb < 0:
        raise ValueError("available memory measurements are invalid")
    if not 0.0 <= reserve_ratio < 0.5:
        raise ValueError("reserve_ratio must be in [0, 0.5)")
    ram_budget = int(available_ram_mb * (1.0 - reserve_ratio))
    vram_budget = int(available_vram_mb * (1.0 - reserve_ratio))
    compatible = [
        model for model in manifests
        if capability in model.capabilities
        and model.required_ram_mb <= ram_budget
        and model.required_vram_mb <= vram_budget
    ]
    if not compatible:
        raise LookupError("no registered model fits the measured resource budget and capability")
    return min(
        compatible,
        key=lambda model: (
            model.required_ram_mb + model.required_vram_mb,
            model.required_ram_mb,
            model.model_id,
        ),
    )
