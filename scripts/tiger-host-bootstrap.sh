#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DOMAIN=""
EMAIL=""

while (($#)); do
    case "$1" in
        --domain) DOMAIN="${2:?Missing domain}"; shift 2 ;;
        --email) EMAIL="${2:?Missing email}"; shift 2 ;;
        *) echo "Usage: $0 --domain example.com --email admin@example.com"; exit 2 ;;
    esac
done

die() { echo "[FAIL] $*" >&2; exit 1; }
pass() { echo "[PASS] $*"; }

[[ ! -e /data/data/com.termux/files/usr/bin/bash ]] ||
    die "Termux is not a production Linux server"

[[ "$(uname -s)" == Linux ]] || die "Linux server required"
command -v openssl >/dev/null || die "OpenSSL is required"
command -v python3 >/dev/null || die "Python 3 is required"

[[ "$DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$ ]] ||
    die "Provide a valid public DNS domain using --domain"
[[ "$EMAIL" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] ||
    die "Provide a valid TLS contact email using --email"

mkdir -p secrets
chmod 700 secrets

# Refuse incomplete certificate sets; never overwrite existing keys.
cert_count=0
for f in secrets/egress-ca.key secrets/egress-ca.crt secrets/egress.key secrets/egress.crt; do
    [[ -e "$f" ]] && ((cert_count+=1))
done
if (( cert_count != 0 && cert_count != 4 )); then
    die "Partial TLS files detected. No files changed; inspect secrets/ and recover manually."
fi


if (( cert_count == 0 )); then
    tmp="$(mktemp -d secrets/.bootstrap.XXXXXX)"
    trap 'rm -rf "$tmp"' EXIT

    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
        -out "$tmp/egress-ca.key" >/dev/null 2>&1
    openssl req -x509 -new -sha256 -days 3650 \
        -key "$tmp/egress-ca.key" \
        -out "$tmp/egress-ca.crt" \
        -subj "/CN=TIGER HOST Egress Private CA" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash"

    openssl x509 -in "$tmp/egress-ca.crt" -noout -ext basicConstraints |
        grep -q "CA:TRUE" || die "Generated CA is not marked CA:TRUE"

    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
        -out "$tmp/egress.key" >/dev/null 2>&1
    openssl req -new -key "$tmp/egress.key" \
        -out "$tmp/egress.csr" -subj "/CN=egress-proxy"

    cat > "$tmp/extensions.cnf" <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:egress-proxy
EOF

    openssl x509 -req -sha256 -days 825 \
        -in "$tmp/egress.csr" \
        -CA "$tmp/egress-ca.crt" -CAkey "$tmp/egress-ca.key" \
        -CAcreateserial -out "$tmp/egress.crt" \
        -extfile "$tmp/extensions.cnf"

    openssl verify -CAfile "$tmp/egress-ca.crt" "$tmp/egress.crt" >/dev/null
    for f in egress-ca.key egress-ca.crt egress.key egress.crt; do
        install -m 600 "$tmp/$f" "secrets/$f"
    done
    rm -f secrets/egress-ca.srl
    rm -rf "$tmp"
    trap - EXIT
else
    openssl x509 -in secrets/egress-ca.crt -noout -ext basicConstraints |
        grep -q "CA:TRUE" ||
        die "Existing CA certificate is not marked CA:TRUE"
    openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt >/dev/null ||
        die "Existing proxy certificate does not verify against existing CA"
    openssl x509 -in secrets/egress.crt -noout -checkhost egress-proxy >/dev/null ||
        die "Existing proxy certificate lacks egress-proxy SAN"
fi

# Apply the same security checks to newly generated and existing certificates.
for cert in secrets/egress-ca.crt secrets/egress.crt; do
    openssl x509 -in "$cert" -noout -checkend 2592000 >/dev/null ||
        die "Certificate expires within 30 days or is invalid: $cert"
done

openssl x509 -in secrets/egress-ca.crt -noout -ext basicConstraints |
    grep -q "CA:TRUE" || die "CA certificate must have CA:TRUE"
openssl x509 -in secrets/egress-ca.crt -noout -ext keyUsage |
    grep -q "Certificate Sign" || die "CA certificate lacks keyCertSign"
openssl x509 -in secrets/egress-ca.crt -noout -ext keyUsage |
    grep -q "CRL Sign" || die "CA certificate lacks cRLSign"

openssl x509 -in secrets/egress.crt -noout -ext basicConstraints |
    grep -q "CA:FALSE" || die "Proxy certificate must have CA:FALSE"
openssl x509 -in secrets/egress.crt -noout -ext extendedKeyUsage |
    grep -q "TLS Web Server Authentication" ||
    die "Proxy certificate lacks serverAuth"
openssl x509 -in secrets/egress.crt -noout -checkhost egress-proxy >/dev/null ||
    die "Proxy certificate lacks egress-proxy SAN"
openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt >/dev/null ||
    die "Proxy certificate chain verification failed"

for pair in "egress-ca.key:egress-ca.crt" "egress.key:egress.crt"; do
    key="${pair%%:*}"
    cert="${pair##*:}"
    a="$(openssl pkey -in "secrets/$key" -pubout 2>/dev/null | openssl sha256)"
    b="$(openssl x509 -in "secrets/$cert" -pubkey -noout | openssl sha256)"
    [[ "$a" == "$b" ]] || die "Private key/certificate mismatch: $key"
done

# Update only named settings; preserve every other existing .env value.
python3 - "$DOMAIN" "$EMAIL" <<'PY'
import os, pathlib, secrets, sys, tempfile

path = pathlib.Path(".env")
domain, email = sys.argv[1:3]
source_path = path if path.is_file() else pathlib.Path(".env.example")
if not source_path.is_file():
    raise SystemExit("Missing both .env and .env.example")
lines = source_path.read_text().splitlines()
updates = {
    "TIGER_PUBLIC_DOMAIN": domain,
    "TIGER_TLS_EMAIL": email,
}
for key in ("TIGER_AI_AUTH_SECRET", "TIGER_EGRESS_AUTH_TOKEN"):
    matches = [x for x in lines if x.startswith(key + "=")]
    value = matches[0].split("=", 1)[1].strip() if matches else ""
    if not value or value.startswith("REPLACE_WITH_"):
        updates[key] = secrets.token_urlsafe(48)

for key, value in updates.items():
    indexes = [i for i, line in enumerate(lines) if line.startswith(key + "=")]
    replacement = f"{key}={value}"
    if indexes:
        lines[indexes[0]] = replacement
        for i in reversed(indexes[1:]):
            del lines[i]
    else:
        lines.append(replacement)

content = "\n".join(lines) + "\n"
temporary = None
try:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=".env.bootstrap.",
        delete=False,
    ) as handle:
        temporary = pathlib.Path(handle.name)
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())

    temporary.chmod(0o600)
    os.replace(temporary, path)
    temporary = None
finally:
    if temporary is not None:
        temporary.unlink(missing_ok=True)
PY



chmod 600 .env secrets/egress-ca.key secrets/egress.key
chmod 644 secrets/egress-ca.crt secrets/egress.crt

pass "TIGER HOST bootstrap files prepared"
pass "Existing .env values preserved except required domain/email and missing secrets"
pass "TLS certificate chain and proxy hostname verified"
echo "Next: run scripts/tiger-host-server-preflight.sh on the Linux server."
echo "No containers were started."
