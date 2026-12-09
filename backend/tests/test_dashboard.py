from fastapi.testclient import TestClient

from backend.app.main import app


def test_mobile_dashboard_is_served_without_authentication():
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'name="viewport"' in response.text
    assert 'id="task-form"' in response.text
    assert 'id="approval-list"' in response.text
    assert "TIGER AI" in response.text


def test_dashboard_exposes_project_memory_controls():
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert 'id="memory-form"' in response.text
    assert 'id="memory-key"' in response.text
    assert 'id="memory-value"' in response.text
    assert 'id="memory-retention"' in response.text
    assert 'id="clear-memory-btn"' in response.text
    assert 'api("/memory?limit=100")' in response.text
    assert "Do not store passwords, API keys or secrets." in response.text


def test_dashboard_exposes_workspace_artifact_upload_and_download_controls():
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert 'id="artifact-form"' in response.text
    assert 'id="artifact-file"' in response.text
    assert 'id="artifact-list"' in response.text
    assert 'api("/artifacts?limit=100")' in response.text
    assert 'method:"POST"' in response.text
    assert 'download_url' in response.text
