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
