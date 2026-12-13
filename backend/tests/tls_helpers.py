"""OpenSSL CLI helpers for isolated local TLS integration tests."""
from __future__ import annotations

import shutil
import subprocess
import ipaddress
from pathlib import Path


def _openssl(*args: str) -> None:
    binary = shutil.which("openssl")
    if binary is None:
        raise RuntimeError(
            "OpenSSL CLI is required for proxy TLS integration tests; install openssl"
        )
    result = subprocess.run(
        [binary, *args], capture_output=True, text=True, timeout=30, check=False
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-2000:]
        raise RuntimeError(f"OpenSSL certificate setup failed ({' '.join(args[:2])}): {detail}")


def make_ca(directory: Path, name: str) -> Path:
    key = directory / f"{name}-ca-key.pem"
    cert = directory / f"{name}-ca.pem"
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
             "-days", "2", "-subj", f"/CN={name} test CA", "-keyout", str(key),
             "-out", str(cert), "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    return cert


def make_server_certificate(directory: Path, name: str, ca_cert: Path, sans: list[str]) -> tuple[Path, Path]:
    key = directory / f"{name}-key.pem"
    csr = directory / f"{name}.csr"
    cert = directory / f"{name}.pem"
    ext = directory / f"{name}.ext"
    san_entries_list = []
    for value in sans:
        try:
            ipaddress.ip_address(value)
        except ValueError:
            san_entries_list.append(f"DNS:{value}")
        else:
            san_entries_list.append(f"IP:{value}")
    san_entries = ",".join(san_entries_list)
    ext.write_text(
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        f"subjectAltName={san_entries}\n",
        encoding="ascii",
    )
    _openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256",
             "-subj", f"/CN={sans[0]}", "-keyout", str(key), "-out", str(csr))
    _openssl("x509", "-req", "-in", str(csr), "-CA", str(ca_cert),
             "-CAkey", str(ca_cert.with_name(ca_cert.stem.replace("-ca", "-ca-key") + ".pem")),
             "-CAcreateserial", "-days", "2", "-sha256", "-extfile", str(ext), "-out", str(cert))
    return cert, key


def make_test_certificates(directory: Path) -> dict[str, Path]:
    """Create independent trusted and untrusted CAs and origin identities."""
    trusted_ca = make_ca(directory, "trusted")
    untrusted_ca = make_ca(directory, "untrusted")
    trusted_cert, trusted_key = make_server_certificate(
        directory, "trusted-origin", trusted_ca, ["origin.test"]
    )
    proxy_cert, proxy_key = make_server_certificate(
        directory, "trusted-proxy", trusted_ca, ["127.0.0.1"]
    )
    untrusted_cert, untrusted_key = make_server_certificate(
        directory, "untrusted-origin", untrusted_ca, ["origin.test"]
    )
    wrong_cert, wrong_key = make_server_certificate(
        directory, "wrong-host-origin", trusted_ca, ["other.test"]
    )
    return {
        "trusted_ca": trusted_ca, "untrusted_ca": untrusted_ca,
        "proxy_cert": proxy_cert, "proxy_key": proxy_key,
        "trusted_cert": trusted_cert, "trusted_key": trusted_key,
        "untrusted_cert": untrusted_cert, "untrusted_key": untrusted_key,
        "wrong_cert": wrong_cert, "wrong_key": wrong_key,
    }
