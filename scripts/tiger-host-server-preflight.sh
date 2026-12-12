#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

FAIL=0
pass() { echo "[PASS] $1"; }
fail() { echo "[FAIL] $1"; FAIL=1; }
warn() { echo "[WARN] $1"; }

echo "========== TIGER HOST SERVER PREFLIGHT =========="

if [[ -f /data/data/com.termux/files/usr/bin/bash ]]; then
    fail "Termux detected: use a supported Linux server for production"
else
    pass "Non-Termux environment"
fi

if command -v docker >/dev/null 2>&1; then
    pass "Docker executable found"
else
    fail "Docker Engine is not installed"
fi

if docker compose version >/dev/null 2>&1; then
    pass "Docker Compose available"
else
    fail "Docker Compose plugin unavailable"
fi

if [[ -f .env ]]; then
    pass "Private .env file exists"
    if [[ "$(stat -c '%a' .env 2>/dev/null || echo unknown)" == "600" ]]; then
        pass ".env permissions are 600"
    else
        warn ".env permissions should be restricted to 600"
    fi
else
    fail "Missing .env file"
fi

if [[ -f secrets/egress.crt && -f secrets/egress.key && -f secrets/egress-ca.crt ]]; then
    pass "Egress TLS files exist"
else
    fail "Egress TLS files are incomplete"
fi

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    if docker compose -f compose.yaml -f infra/tiger-host/gateway.compose.yaml config -q; then
        pass "Merged Docker Compose configuration valid"
    else
        fail "Merged Docker Compose configuration invalid"
    fi
fi

echo
echo "===== STATIC SECURITY CHECKS ====="

if grep -q 'reverse_proxy api:8000' infra/tiger-host/Caddyfile; then
    pass "Gateway routes to internal API"
else
    fail "Gateway route missing"
fi

if grep -Eq '127\.0\.0\.1:8000:8000' compose.yaml; then
    pass "API host binding is loopback-only"
else
    fail "API is not explicitly loopback-bound"
fi

if ! grep -Eq '"?0\.0\.0\.0:11434|"?11434:11434' compose.yaml; then
    pass "No explicit public Ollama port mapping"
else
    fail "Ollama appears publicly published"
fi

echo
if [[ "$FAIL" -eq 0 ]]; then
    echo "PREFLIGHT: PASSED"
else
    echo "PREFLIGHT: FAILED — do not deploy"
    exit 1
fi
