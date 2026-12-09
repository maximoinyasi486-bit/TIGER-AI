"""Minimal API foundation for TIGER AI.

The project blueprint is the machine-readable source of product goals,
phase gates, verified deliverables, and the next required work.
"""
import json
from pathlib import Path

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


@app.get("/project/blueprint", tags=["project"])
async def project_blueprint() -> dict:
    """Expose the canonical product mission, phases, gates and next work."""
    blueprint_path = Path(__file__).with_name("project_blueprint.json")
    with blueprint_path.open("r", encoding="utf-8") as blueprint_file:
        return json.load(blueprint_file)
