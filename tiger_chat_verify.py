import json
import urllib.request
import getpass
import sys

BASE = "http://127.0.0.1:8000"

def api(path, method="GET", payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, headers=headers, method=method
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        raw = r.read()
        return json.loads(raw) if raw else None

try:
    email = input("Account email: ").strip()
    password = getpass.getpass("Password (hidden): ")

    login = api("/auth/login", "POST", {
        "email": email, "password": password
    })
    token = login["access_token"]
    print("[PASS] Login")

    status = api("/system/providers/status", token=token)
    provider = status["model_provider"]

    conv = api("/conversations", "POST", {
        "title": "Qwen Integration Verification"
    }, token)
    cid = conv["conversation_id"]
    print("[PASS] Conversation created")

    result = api(
        f"/conversations/{cid}/messages",
        "POST",
        {"content": "Reply with exactly: TIGER_CHAT_API_OK"},
        token
    )
    assistant = result["assistant_message"]

    saved = api(f"/conversations/{cid}", token=token)
    persisted = any(
        m.get("message_id") == assistant.get("message_id")
        and m.get("role") == "assistant"
        for m in saved.get("messages", [])
    )

    checks = {
        "Provider configured": provider.get("configured") is True,
        "Provider connectivity": provider.get("connectivity") == "reachable",
        "Model listed": provider.get("configured_model_listed") is True,
        "Assistant response": bool(assistant.get("content")),
        "Provider ID recorded": bool(assistant.get("provider_id")),
        "Model ID recorded": bool(assistant.get("model_id")),
        "Response persisted": persisted,
    }

    print("\n===== CHAT RESPONSE =====")
    print("Response:", assistant.get("content"))
    print("Provider:", assistant.get("provider_id"))
    print("Model:", assistant.get("model_id"))

    print("\n===== ACCEPTANCE =====")
    for name, passed in checks.items():
        print(("PASS" if passed else "FAIL") + ": " + name)

    print("\nRESULT:", "DONE_VERIFIED" if all(checks.values())
          else "NOT_YET_VERIFIED")

except Exception as e:
    print("TEST FAILED:", type(e).__name__, str(e)[:250])
    sys.exit(1)
