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

TLS_FILES=(
    secrets/egress-ca.crt
    secrets/egress-ca.key
    secrets/egress.crt
    secrets/egress.key
)

TLS_READY=1
for file in "${TLS_FILES[@]}"; do
    if [[ ! -s "$file" ]]; then
        fail "Missing or empty TLS file: $file"
        TLS_READY=0
    fi
done

if [[ "$TLS_READY" -eq 1 ]]; then
    pass "All Egress TLS files exist"

    if command -v openssl >/dev/null 2>&1; then
        pass "OpenSSL available"

        for cert in secrets/egress-ca.crt secrets/egress.crt; do
            if openssl x509 -in "$cert" -noout -checkend 2592000 >/dev/null 2>&1; then
                pass "Certificate valid for at least 30 days: $cert"
            else
                fail "Certificate invalid or expires within 30 days: $cert"
            fi
        done

        if openssl x509 -in secrets/egress-ca.crt -noout -ext basicConstraints 2>/dev/null |
            grep -q "CA:TRUE"; then
            pass "CA basic constraints valid"
        else
            fail "CA certificate must have CA:TRUE"
        fi

        if openssl x509 -in secrets/egress-ca.crt -noout -ext keyUsage 2>/dev/null |
            grep -q "Certificate Sign" &&
            openssl x509 -in secrets/egress-ca.crt -noout -ext keyUsage 2>/dev/null |
            grep -q "CRL Sign"; then
            pass "CA key usage valid"
        else
            fail "CA certificate requires keyCertSign and cRLSign"
        fi

        if openssl x509 -in secrets/egress.crt -noout -ext basicConstraints 2>/dev/null |
            grep -q "CA:FALSE"; then
            pass "Proxy certificate is not a CA"
        else
            fail "Proxy certificate must have CA:FALSE"
        fi

        if openssl x509 -in secrets/egress.crt -noout -ext extendedKeyUsage 2>/dev/null |
            grep -q "TLS Web Server Authentication"; then
            pass "Proxy server authentication usage valid"
        else
            fail "Proxy certificate requires serverAuth"
        fi

        if openssl x509 -in secrets/egress.crt -noout -checkhost egress-proxy >/dev/null 2>&1; then
            pass "Proxy certificate hostname valid"
        else
            fail "Proxy certificate SAN must include egress-proxy"
        fi

        if openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt >/dev/null 2>&1; then
            pass "Proxy certificate chain valid"
        else
            fail "Proxy certificate chain verification failed"
        fi

        for pair in "secrets/egress-ca.key:secrets/egress-ca.crt" "secrets/egress.key:secrets/egress.crt"; do
            key="${pair%%:*}"
            cert="${pair##*:}"
            key_hash="$(openssl pkey -in "$key" -pubout 2>/dev/null | openssl sha256 2>/dev/null)" || key_hash=""
            cert_hash="$(openssl x509 -in "$cert" -pubkey -noout 2>/dev/null | openssl sha256 2>/dev/null)" || cert_hash=""

            if [[ -n "$key_hash" && "$key_hash" == "$cert_hash" ]]; then
                pass "Private key matches certificate: $key"
            else
                fail "Private key/certificate mismatch: $key"
            fi
        done

        for key in secrets/egress-ca.key secrets/egress.key; do
            if [[ "$(stat -c '%a' "$key" 2>/dev/null || echo unknown)" == "600" ]]; then
                pass "Private key permissions are 600: $key"
            else
                fail "Private key permissions must be 600: $key"
            fi
        done
    else
        fail "OpenSSL is required for TLS validation"
    fi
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
