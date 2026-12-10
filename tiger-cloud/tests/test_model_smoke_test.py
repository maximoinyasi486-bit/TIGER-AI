import importlib.util
import json
from pathlib import Path
from urllib.error import HTTPError
from io import BytesIO

import pytest


SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "model_smoke_test.py"
SPEC = importlib.util.spec_from_file_location("model_smoke_test", SCRIPT_PATH)
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class FakeResponse:
    def __init__(self, body=b"", lines=None):
        self.body = body
        self.lines = lines or []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body

    def __iter__(self):
        return iter(self.lines)


def test_live_smoke_test_checks_health_chat_coding_and_sse(monkeypatch, capsys):
    monkeypatch.setenv("TIGER_CLOUD_API_URL", "http://localhost:8001/")
    monkeypatch.setenv("TIGER_CLOUD_BEARER_TOKEN", "do-not-print-this-token")
    responses = iter([
        FakeResponse(json.dumps({"configured": True, "reachable": True}).encode()),
        FakeResponse(json.dumps({"text": "chat ok", "model_id": "tiny", "latency_ms": 4}).encode()),
        FakeResponse(json.dumps({"text": "def add_numbers(a, b): return a + b", "model_id": "tiny", "latency_ms": 5}).encode()),
        FakeResponse(lines=[
            b'data: {"text": "STREAM_OK"}\\n',
            b"data: [DONE]\\n",
        ]),
    ])
    requests = []

    def fake_urlopen(req, timeout):
        requests.append((req, timeout))
        return next(responses)

    monkeypatch.setattr(smoke.urllib.request, "urlopen", fake_urlopen)
    assert smoke.main() == 0
    output = capsys.readouterr().out
    assert "PASS: authenticated model health" in output
    assert "PASS: chat inference" in output
    assert "PASS: coding inference" in output
    assert "PASS: SSE streaming" in output
    assert "do-not-print-this-token" not in output
    assert len(requests) == 4
    assert requests[0][0].full_url == "http://localhost:8001/api/v1/models/health"
    assert requests[0][0].get_header("Authorization") == "Bearer do-not-print-this-token"
    assert json.loads(requests[1][0].data)["prompt"].startswith("Reply with exactly")
    assert json.loads(requests[2][0].data)["prompt"].startswith("Write a Python function")
    assert json.loads(requests[3][0].data)["prompt"].startswith("Reply with the word STREAM_OK")


def test_live_smoke_test_requires_token_without_making_requests(monkeypatch, capsys):
    monkeypatch.delenv("TIGER_CLOUD_BEARER_TOKEN", raising=False)

    def unexpected_request(*_args, **_kwargs):
        pytest.fail("network request must not be made without a token")

    monkeypatch.setattr(smoke.urllib.request, "urlopen", unexpected_request)
    assert smoke.main() == 2
    assert "TIGER_CLOUD_BEARER_TOKEN is required" in capsys.readouterr().err


def test_live_smoke_test_fails_when_runtime_is_not_ready(monkeypatch, capsys):
    monkeypatch.setenv("TIGER_CLOUD_BEARER_TOKEN", "test-token")
    monkeypatch.setattr(
        smoke.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            json.dumps({"configured": True, "reachable": False}).encode()
        ),
    )
    assert smoke.main() == 1
    assert "model runtime is not configured and reachable" in capsys.readouterr().out


def test_live_smoke_test_redacts_upstream_http_error(monkeypatch, capsys):
    monkeypatch.setenv("TIGER_CLOUD_BEARER_TOKEN", "test-token")

    def fail_request(*_args, **_kwargs):
        raise HTTPError("https://private.invalid", 502, "private", {}, BytesIO(b"secret upstream body"))

    monkeypatch.setattr(smoke.urllib.request, "urlopen", fail_request)
    assert smoke.main() == 1
    output = capsys.readouterr().err
    assert "HTTP 502" in output
    assert "secret upstream body" not in output
