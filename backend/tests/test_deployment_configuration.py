from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_compose_egress_secret_mounts_and_paths_are_consistent():
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    services = compose["services"]
    api = services["api"]
    proxy = services["egress-proxy"]
    ca_target = "/run/secrets/egress-ca.crt"

    for service in (api, proxy):
        mounts = service["secrets"]
        assert {item["source"]: item["target"] for item in mounts} == {"egress-ca": ca_target}
    assert api["environment"]["TIGER_AI_RESEARCH_PROXY_CA_FILE"] == ca_target
    assert proxy["environment"]["SSL_CERT_FILE"] == ca_target

    proxy_volumes = {item.split(":", 2)[1] for item in proxy["volumes"]}
    assert proxy["environment"]["TIGER_EGRESS_TLS_CERT"] in proxy_volumes
    assert proxy["environment"]["TIGER_EGRESS_TLS_KEY"] in proxy_volumes


def test_compose_keeps_proxy_private_and_shared_credentials_external():
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    api = compose["services"]["api"]
    proxy = compose["services"]["egress-proxy"]
    assert "ports" not in proxy
    assert proxy["environment"]["TIGER_EGRESS_AUTH_TOKEN"] == api["environment"]["TIGER_AI_RESEARCH_PROXY_TOKEN"]
    assert "TIGER_AI_RESEARCH_PROXY_URL" in api["environment"]
    assert "direct" not in str(api["environment"].get("TIGER_AI_RESEARCH_PROXY_URL", "")).lower()

    # Tokens and certificate contents are sourced externally; neither image
    # build context receives a literal secret value.
    for dockerfile in ("Dockerfile", "Egress.Dockerfile"):
        contents = (ROOT / dockerfile).read_text()
        assert "TIGER_EGRESS_AUTH_TOKEN=" not in contents
        assert "TIGER_AI_RESEARCH_PROXY_TOKEN=" not in contents
        assert "egress.key" not in contents
        assert "egress-ca.crt" not in contents


def test_compose_has_no_direct_research_network_fallback():
    source = (ROOT / "backend/app/research.py").read_text()
    assert "trust_env=False" in source
    assert "follow_redirects=False" in source
    assert "proxy=" in source
    assert "httpx.AsyncClient(" in source


def test_deployment_ci_builds_both_compose_images_with_temporary_fixtures():
    workflow = yaml.safe_load((ROOT / ".github/workflows/deployment-stack-ci.yml").read_text())
    steps = workflow["jobs"]["validate-compose-and-build"]["steps"]
    build_step = next(step for step in steps if step.get("name", "").startswith("Validate Compose and build"))
    script = build_step["run"]
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())

    assert "docker compose config --quiet" in script
    assert "docker compose build api egress-proxy" in script
    assert compose["services"]["api"]["build"]["dockerfile"] == "Dockerfile"
    assert compose["services"]["egress-proxy"]["build"]["dockerfile"] == "Egress.Dockerfile"
    assert "token_urlsafe(48)" in script
    assert "TIGER_EGRESS_ALLOWED_HOSTS=www.wikipedia.org,en.wikipedia.org" in script
    assert "TIGER_AI_AUTH_SECRET=" in script
    assert "subjectAltName=DNS:egress-proxy" in script
    assert "trap cleanup EXIT" in script
    assert "cat .env" not in script
    assert "echo $TIGER_EGRESS_AUTH_TOKEN" not in script


def test_compose_tls_authentication_and_private_proxy_settings_remain_enabled():
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    proxy = (ROOT / "backend/app/egress_proxy.py").read_text()
    research = (ROOT / "backend/app/research.py").read_text()

    assert "ports" not in compose["services"]["egress-proxy"]
    assert compose["secrets"]["egress-ca"]["file"] == "./secrets/egress-ca.crt"
    assert "ssl.create_default_context()" in research
    assert 'headers.get("proxy-authorization", "")' in proxy
    assert "hmac.compare_digest" in proxy
    assert "ssl.TLSVersion.TLSv1_2" in proxy


def test_render_manifest_points_to_manually_provisioned_secret_files():
    manifest = yaml.safe_load((ROOT / "render.yaml").read_text())
    services = {service["name"]: service for service in manifest["services"]}
    api = {item["key"]: item.get("value") for item in services["tiger-ai-api"]["envVars"]}
    proxy = {item["key"]: item.get("value") for item in services["tiger-ai-egress-proxy"]["envVars"]}
    assert api["TIGER_AI_RESEARCH_PROXY_CA_FILE"] == "/etc/secrets/egress-ca.crt"
    assert proxy["SSL_CERT_FILE"] == "/etc/secrets/egress-ca.crt"
    assert proxy["TIGER_EGRESS_TLS_CERT"] == "/etc/secrets/egress.crt"
    assert proxy["TIGER_EGRESS_TLS_KEY"] == "/etc/secrets/egress.key"
    assert services["tiger-ai-api"]["plan"] == "starter"
    assert services["tiger-ai-egress-proxy"]["plan"] == "starter"


def test_api_container_uses_host_port_with_local_default():
    dockerfile = (ROOT / "Dockerfile").read_text()
    manifest = yaml.safe_load((ROOT / "render.yaml").read_text())
    api = next(service for service in manifest["services"] if service["name"] == "tiger-ai-api")
    assert "--port ${PORT:-8000}" in dockerfile
    assert api["healthCheckPath"] == "/health"


def test_tiger_host_bootstrap_refuses_termux_before_modifying_files():
    script = (ROOT / "scripts/tiger-host-bootstrap.sh").read_text()

    termux_guard = script.index(
        '[[ ! -e /data/data/com.termux/files/usr/bin/bash ]]'
    )
    create_secrets = script.index('mkdir -p secrets')
    env_write = script.index('os.replace(temporary, path)')

    assert termux_guard < create_secrets
    assert termux_guard < env_write
    assert "Termux is not a production Linux server" in script


def test_tiger_host_bootstrap_refuses_partial_certificate_sets():
    script = (ROOT / "scripts/tiger-host-bootstrap.sh").read_text()

    required_files = (
        "secrets/egress-ca.key",
        "secrets/egress-ca.crt",
        "secrets/egress.key",
        "secrets/egress.crt",
    )

    for filename in required_files:
        assert filename in script

    assert "cert_count != 0 && cert_count != 4" in script
    assert "Partial TLS files detected" in script


def test_tiger_host_bootstrap_validates_existing_certificate_identity():
    script = (ROOT / "scripts/tiger-host-bootstrap.sh").read_text()

    assert "CA:TRUE" in script
    assert "openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt" in script
    assert "-checkhost egress-proxy" in script
    assert "openssl pkey" in script
    assert "openssl x509" in script
    assert "chmod 600 .env secrets/egress-ca.key secrets/egress.key" in script


def test_tiger_host_preflight_checks_private_api_and_ollama_ports():
    script = (ROOT / "scripts/tiger-host-server-preflight.sh").read_text()

    assert "docker compose version" in script
    assert "docker compose -f compose.yaml -f infra/tiger-host/gateway.compose.yaml config -q" in script
    assert "127\\.0\\.0\\.1:8000:8000" in script
    assert "11434:11434" in script
    assert "reverse_proxy api:8000" in script
    assert "PREFLIGHT: FAILED" in script
    assert "do not deploy" in script


def test_tiger_host_bootstrap_validates_certificate_expiry_extensions_and_keys():
    script = (ROOT / "scripts/tiger-host-bootstrap.sh").read_text()

    assert "-checkend 2592000" in script
    assert 'grep -q "CA:TRUE"' in script
    assert 'grep -q "Certificate Sign"' in script
    assert 'grep -q "CRL Sign"' in script
    assert 'grep -q "CA:FALSE"' in script
    assert 'grep -q "TLS Web Server Authentication"' in script
    assert "-checkhost egress-proxy" in script
    assert "openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt" in script
    assert 'egress-ca.key:egress-ca.crt' in script
    assert 'egress.key:egress.crt' in script
    assert "Private key/certificate mismatch" in script


def test_tiger_host_preflight_validates_tls_certificates_and_private_keys():
    script = (ROOT / "scripts/tiger-host-server-preflight.sh").read_text()

    assert "secrets/egress-ca.key" in script
    assert "secrets/egress.key" in script
    assert "-checkend 2592000" in script
    assert "CA:TRUE" in script
    assert "Certificate Sign" in script
    assert "CRL Sign" in script
    assert "CA:FALSE" in script
    assert "TLS Web Server Authentication" in script
    assert "-checkhost egress-proxy" in script
    assert "openssl verify -CAfile secrets/egress-ca.crt secrets/egress.crt" in script
    assert "Private key/certificate mismatch" in script
    assert "Private key permissions must be 600" in script


def test_deployment_ci_runs_tiger_host_preflight_with_valid_temporary_tls():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/deployment-stack-ci.yml").read_text()
    )
    steps = workflow["jobs"]["validate-compose-and-build"]["steps"]
    build_step = next(
        step for step in steps
        if step.get("name", "").startswith("Validate Compose and build")
    )
    script = build_step["run"]

    assert "TIGER_PUBLIC_DOMAIN=ci.example.invalid" in script
    assert "TIGER_TLS_EMAIL=ci@example.invalid" in script
    assert "-days 90" in script
    assert "chmod 600 .env" in script
    assert script.count("\nPY\n") == 1
    assert "chmod 600 secrets/egress-ca.key secrets/egress.key" in script
    assert "bash scripts/tiger-host-server-preflight.sh" in script
    assert script.index("bash scripts/tiger-host-server-preflight.sh") < script.index(
        "docker compose build api egress-proxy"
    )
