"""TIGER CLOUD control-plane API (initial scaffold)."""

from fastapi import FastAPI

from tiger_cloud import __version__

app = FastAPI(
    title="TIGER CLOUD Control Plane",
    version=__version__,
    description="Independent cloud control plane for the TIGER platform.",
)


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Liveness endpoint; readiness checks will be added with persistent services."""
    return {"status": "ok", "service": "tiger-cloud", "version": __version__}


@app.get("/api/v1", tags=["operations"])
def api_root() -> dict[str, str]:
    return {"name": "TIGER CLOUD API", "version": __version__}
