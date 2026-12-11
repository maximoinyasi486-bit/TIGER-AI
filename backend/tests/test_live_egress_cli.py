import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend/scripts/verify_live_egress.py"
BASE_ARGS = (
    "--proxy-url", "https://proxy.example",
    "--allowed-hosts", "www.example",
    "--allowed-url", "https://www.example/",
    "--redirect-url", "https://www.example/redirect",
)


def _run(*args, token=None):
    env = os.environ.copy()
    env.pop("TIGER_EGRESS_VERIFY_TOKEN", None)
    if token is not None:
        env["TIGER_EGRESS_VERIFY_TOKEN"] = token
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=ROOT, env=env,
        text=True, capture_output=True, timeout=5,
    )


def test_cli_rejects_token_argument():
    result = _run(*BASE_ARGS, "--token", "temporary-test-token-123456789012")
    assert result.returncode != 0
    assert "unrecognized arguments" in result.stderr
    assert "temporary-test-token" not in result.stderr


def test_missing_token_fails_safely_without_network():
    result = _run(*BASE_ARGS)
    assert result.returncode == 2
    assert "TIGER_EGRESS_VERIFY_TOKEN" in result.stderr
    assert "Traceback" not in result.stderr


def test_token_never_appears_in_help_or_validation_output():
    temporary = "temporary-test-token-12345678901234567890"
    result = _run("--help", token=temporary)
    assert result.returncode == 0
    assert temporary not in result.stdout + result.stderr
    assert "--token" not in result.stdout


def test_live_verifier_retains_security_requirements():
    source = SCRIPT.read_text()
    assert "trust_env=False" in source
    assert "follow_redirects=False" in source
    assert "external_firewall_verified\": False" in source
    assert "safe_addresses" in source and "ipaddress.ip_address(value).is_global" in source
    assert "hostname not in allowed" in source
    assert 'parsed.scheme != "https"' in source
    assert '"invalid_authentication"' in source
    assert '"redirect"' in source
