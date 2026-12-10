"""Live, authenticated smoke test for an already-running TIGER CLOUD model stack.

This script sends one chat prompt and one small coding prompt. It never executes
model-generated code and never prints credentials.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def request_json(base_url: str, token: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=190) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not print response bodies: upstream diagnostics may contain private data.
        raise RuntimeError(f"{path} returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"{path} could not be reached: {type(exc).__name__}") from None


def main() -> int:
    base_url = os.getenv("TIGER_CLOUD_API_URL", "http://127.0.0.1:8001")
    token = os.getenv("TIGER_CLOUD_BEARER_TOKEN")
    if not token:
        print("Set TIGER_CLOUD_BEARER_TOKEN; the token is never displayed.", file=sys.stderr)
        return 2

    health = request_json(base_url, token, "/api/v1/models/health")
    if not health.get("configured") or not health.get("reachable"):
        print(f"Model runtime is not ready: {health.get('status', 'unknown')}", file=sys.stderr)
        return 1
    print("PASS: authenticated model readiness")

    chat = request_json(base_url, token, "/api/v1/models/infer", {
        "prompt": "Reply with exactly this text and nothing else: TIGER_MODEL_READY",
        "max_tokens": 32,
        "temperature": 0,
    })
    answer = chat.get("text", "").strip()
    if not answer:
        print("FAIL: chat inference returned an empty response", file=sys.stderr)
        return 1
    print(f"PASS: chat inference returned {len(answer)} characters")

    coding = request_json(base_url, token, "/api/v1/models/infer", {
        "system_prompt": "You are a coding assistant. Return Python source code only.",
        "prompt": "Write a Python function named add_numbers(a, b) that returns a + b.",
        "max_tokens": 128,
        "temperature": 0,
    })
    code = coding.get("text", "").strip()
    if "def add_numbers" not in code:
        print("FAIL: coding prompt did not return the requested function", file=sys.stderr)
        return 1
    print("PASS: coding prompt returned the requested function (not executed)")

    stream_request = urllib.request.Request(
        base_url.rstrip("/") + "/api/v1/models/infer/stream",
        data=json.dumps({
            "prompt": "Say the word stream.",
            "max_tokens": 24,
            "temperature": 0,
        }).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(stream_request, timeout=190) as response:
            stream = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"stream endpoint returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"stream endpoint could not be reached: {type(exc).__name__}") from None
    if "data: [DONE]" not in stream or "data: " not in stream:
        print("FAIL: streaming response did not complete correctly", file=sys.stderr)
        return 1
    print("PASS: SSE streaming completed")
    print("LIVE MODEL SMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
