"""Tests for the machine-readable product roadmap endpoint."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_project_blueprint_exposes_all_phases_and_current_work():
    response = client.get("/project/blueprint")

    assert response.status_code == 200
    blueprint = response.json()
    assert blueprint["product"] == "TIGER AI"
    assert [phase["id"] for phase in blueprint["phases"]] == [
        "phase_0", "phase_1", "phase_2", "phase_3",
        "phase_4", "phase_5", "phase_6", "phase_7",
    ]
    assert blueprint["phases"][0]["status"] == "completed"
    assert blueprint["phases"][1]["status"] == "in_progress"
    assert blueprint["phases"][2]["status"] == "in_progress"
    assert blueprint["next_required_work"]


def test_blueprint_tracks_manus_and_codex_feature_families():
    response = client.get("/project/blueprint")
    blueprint = response.json()
    coverage = blueprint["feature_coverage"]

    assert len(coverage["manus"]) >= 10
    assert len(coverage["codex"]) >= 10
    assert all(item["id"].startswith("M") for item in coverage["manus"])
    assert all(item["id"].startswith("C") for item in coverage["codex"])
    assert all(item["status"] in {"planned", "in_progress", "implemented", "verified"}
               for group in (coverage["manus"], coverage["codex"])
               for item in group)
