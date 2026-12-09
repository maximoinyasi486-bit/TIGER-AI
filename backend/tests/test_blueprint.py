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
