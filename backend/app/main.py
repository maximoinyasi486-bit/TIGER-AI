"""Minimal API foundation for TIGER AI.

Only the health endpoint is exposed at this stage. Agent execution, model
providers, and user data APIs will be added behind explicit security and
policy boundaries in later milestones.
"""
from fastapi import FastAPI

app = FastAPI(
    title="TIGER AI API",
    description="Foundation API for the Manus + Codex autonomous agent platform.",
    version="0.1.0",
)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Return process health without exposing secrets or environment data."""
    return {"status": "ok", "service": "tiger-ai-api", "version": "0.1.0"}
