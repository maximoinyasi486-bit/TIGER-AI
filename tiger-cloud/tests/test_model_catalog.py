import pytest

from tiger_cloud.model_catalog import select_compatible_model
from tiger_cloud.model_runtime import ModelManifest


def model(model_id, ram, vram=0, capabilities=("chat", "code")):
    return ModelManifest(
        model_id=model_id, revision="pinned", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256="b" * 64, required_ram_mb=ram,
        required_vram_mb=vram, runtime="llama.cpp",
        capabilities=capabilities,
    )


def test_selector_chooses_lightest_model_with_headroom():
    selected = select_compatible_model(
        [model("large", 7000), model("small", 2500), model("mid", 4000)],
        available_ram_mb=5000, available_vram_mb=0, capability="code",
    )
    assert selected.model_id == "small"


def test_selector_excludes_models_that_exceed_measured_vram():
    selected = select_compatible_model(
        [model("gpu", 2000, 6000), model("cpu", 3000, 0)],
        available_ram_mb=5000, available_vram_mb=1000, capability="chat",
    )
    assert selected.model_id == "cpu"


def test_selector_requires_requested_capability():
    with pytest.raises(LookupError):
        select_compatible_model(
            [model("chat-only", 1000, capabilities=("chat",))],
            available_ram_mb=4096, available_vram_mb=0, capability="code",
        )


def test_selector_rejects_invalid_resource_measurements():
    with pytest.raises(ValueError):
        select_compatible_model([], available_ram_mb=0, available_vram_mb=0, capability="chat")
