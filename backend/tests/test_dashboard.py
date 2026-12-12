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


def test_dashboard_has_keyboard_focus_and_live_status_accessibility():
    with TestClient(app) as client:
        html = client.get("/").text
    assert "button:focus-visible" in html
    assert "prefers-reduced-motion: reduce" in html
    assert 'id="artifact-count" aria-live="polite"' in html
    assert 'id="detail-status" aria-live="polite"' in html
    assert 'id="sidebar-toggle"' in html
    assert 'id="sidebar-backdrop"' in html
    assert "@media(max-width:760px)" in html
    assert 'body.sidebar-open .app-sidebar {transform:translateX(0)}' in html
    assert 'aria-expanded", String(opening)' in html


def test_dashboard_exposes_functional_workspace_views_and_honest_project_scope():
    with TestClient(app) as client:
        html = client.get("/").text
    for panel in (
        "chat-panel", "chat-history-panel", "projects-panel", "new-task-panel",
        "task-history-panel", "task-detail-panel", "files-panel", "approvals-panel",
        "memory-settings-panel", "provider-settings-panel", "connectors-panel", "failure-panel",
    ):
        assert f'id="{panel}"' in html
    assert 'data-target="projects-panel"' in html
    assert 'api("/memory?limit=100")' in html
    assert 'api("/conversations/" + encodeURIComponent(id), {method:"PATCH"' in html
    assert 'api("/conversations/" + encodeURIComponent(id), {method:"DELETE"' in html
    assert 'pending.textContent = "TIGER AI is responding…"' in html
    assert "Dedicated project records and project task grouping are not available yet." in html
    assert 'for="artifact-file"' in html


def test_dashboard_has_mobile_cloud_sections_connected_to_authenticated_endpoints():
    with TestClient(app) as client:
        html = client.get("/").text
    expected = {
        "Cloud Overview": "/cloud/overview",
        "Infrastructure": "/cloud/infrastructure",
        "Services": "/cloud/services",
        "AI Models": "/cloud/models/status",
        "Compute": "/cloud/infrastructure",
        "Databases": "/cloud/database/status",
        "Storage": "/cloud/storage/status",
        "Deployments": "/cloud/models/deployments",
        "Workers & Queues": "/cloud/gpu/workers",
        "Networking": "/cloud/networking",
        "Monitoring": "/cloud/monitoring",
        "Security": "/cloud/security",
        "Usage & Limits": "/cloud/usage",
        "Cloud Settings": "/cloud/settings",
    }
    for label, path in expected.items():
        assert label in html
        assert f'data-cloud-path="{path}"' in html
    assert 'id="cloud-view-data"' in html
    assert 'api(path)' in html
    assert '$("cloud-view-data").textContent = JSON.stringify(result, null, 2)' in html
    assert 'function openCloudRoute(path, updateAddress = false)' in html
    assert 'if (!cloudAccess) return false' in html
    assert 'api("/auth/me")' in html
    assert 'class="cloud-nav hidden"' in html
    assert 'window.addEventListener("hashchange"' in html
    assert 'if (token && location.hash) openCloudRoute(location.hash.slice(1))' in html
    assert 'api("/settings/general")' in html
