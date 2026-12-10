#!/usr/bin/env python3
"""Authenticated live smoke test for TIGER CLOUD model inference.

Set TIGER_CLOUD_API_URL and TIGER_CLOUD_BEARER_TOKEN before running.
This utility sends harmless chat/coding prompts, checks JSON inference and SSE,
and never executes generated code or prints credentials/response bodies.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def request(url: str, token: str, *, payload: dict | None = None, stream: bool = False):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream" if stream else "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    return urllib.request.urlopen(req, timeout=180)


def main() -> int:
    base_url = os.environ.get("TIGER_CLOUD_API_URL", "http://127.0.0.1:8001").rstrip("/")
    token = os.environ.get("TIGER_CLOUD_BEARER_TOKEN", "")
    if not token:
        print("FAIL: TIGER_CLOUD_BEARER_TOKEN is required", file=sys.stderr)
        return 2

    try:
        with request(f"{base_url}/api/v1/models/health", token) as response:
            health = json.loads(response.read().decode("utf-8"))
        if health.get("configured") is not True or health.get("reachable") is not True:
            print("FAIL: model runtime is not configured and reachable")
            return 1
        print("PASS: authenticated model health")

        prompts = [
            ("chat", "Reply with exactly: TIGER CLOUD inference is working."),
            ("coding", "Write a Python function named add_numbers(a, b) that returns a + b. Include only the function."),
        ]
        for label, prompt in prompts:
            with request(
                f"{base_url}/api/v1/models/infer", token,
                payload={"prompt": prompt, "max_tokens": 160, "temperature": 0.0},
            ) as response:
                result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result.get("text"), str) or not result["text"].strip():
                print(f"FAIL: {label} inference returned no text")
                return 1
            print(f"PASS: {label} inference (model={result.get('model_id', 'unknown')}, latency_ms={result.get('latency_ms', 'unknown')})")

        with request(
            f"{base_url}/api/v1/models/infer/stream", token,
            payload={"prompt": "Reply with the word STREAM_OK.", "max_tokens": 64, "temperature": 0.0},
            stream=True,
        ) as response:
            saw_text = False
            saw_done = False
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                value = line[5:].strip()
                if value == "[DONE]":
                    saw_done = True
                    break
                try:
                    event = json.loads(value)
                except json.JSONDecodeError:
                    continue
                if isinstance(event.get("text"), str) and event["text"]:
                    saw_text = True
        if not saw_text or not saw_done:
            print("FAIL: streaming response did not contain text and [DONE]")
            return 1
        print("PASS: SSE streaming")
        print("TIGER CLOUD live model smoke test passed.")
        return 0
    except urllib.error.HTTPError as exc:
        print(f"FAIL: TIGER CLOUD returned HTTP {exc.code}; check service logs and model configuration", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        print("FAIL: TIGER CLOUD smoke test could not complete; check API reachability and configuration", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
