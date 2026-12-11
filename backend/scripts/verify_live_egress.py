#!/usr/bin/env python3
"""Opt-in deployed proxy check. Never prints credentials or requests unsafe hosts."""
from __future__ import annotations

import argparse
import ipaddress
import json
import socket
import ssl
import sys
import os
from urllib.parse import urlsplit

import httpx


def safe_addresses(host: str) -> list[str]:
    try:
        rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        values = sorted({row[4][0].split("%", 1)[0] for row in rows})
        if not values or any(not ipaddress.ip_address(value).is_global for value in values):
            raise ValueError("host resolves to a non-public or empty address set")
        return values
    except (OSError, ValueError) as exc:
        raise ValueError("hostname DNS safety check failed") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy-url", required=True)
    parser.add_argument("--allowed-hosts", required=True, help="comma-separated exact hostnames")
    parser.add_argument("--allowed-url", required=True, help="HTTPS URL on an allowed host")
    parser.add_argument("--redirect-url", required=True, help="Known redirecting HTTPS URL on an allowed host")
    parser.add_argument("--ca-file", help="Optional CA bundle for the HTTPS proxy certificate")
    args, unknown = parser.parse_known_args()
    if unknown:
        # argparse normally echoes unknown argument values, which could expose
        # a credential supplied accidentally via the rejected --token option.
        parser.error("unrecognized arguments (values omitted)")
    token = os.environ.get("TIGER_EGRESS_VERIFY_TOKEN", "")
    if not token:
        parser.error("set TIGER_EGRESS_VERIFY_TOKEN in the environment")
    allowed = {item.strip().rstrip(".").encode("idna").decode("ascii").lower() for item in args.allowed_hosts.split(",") if item.strip()}
    proxy = urlsplit(args.proxy_url)
    if proxy.scheme != "https" or not proxy.hostname or proxy.username or proxy.password or proxy.port not in (None, 443) or proxy.query or proxy.fragment:
        parser.error("proxy URL must be an HTTPS origin without credentials, query or fragment")
    if len(token) < 32 or not allowed:
        parser.error("a 32-character token and non-empty exact hostname allowlist are required")
    denied_host = "tiger-ai-egress-denied.invalid"
    if denied_host in allowed:
        parser.error("the fixed reserved denial-test hostname must not appear in the allowlist")
    parsed_urls = []
    for label, raw in (("allowed", args.allowed_url), ("redirect", args.redirect_url)):
        parsed = urlsplit(raw)
        hostname = (parsed.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        if parsed.scheme != "https" or hostname not in allowed or parsed.port not in (None, 443) or parsed.username or parsed.password:
            parser.error(f"{label} URL must be HTTPS on an exact allowlisted hostname")
        parsed_urls.append((label, raw, hostname))
    try:
        dns = {host: safe_addresses(host) for host in sorted({item[2] for item in parsed_urls})}
    except ValueError as exc:
        parser.error(str(exc))

    proxy_context = ssl.create_default_context(cafile=args.ca_file)
    proxy_config = httpx.Proxy(args.proxy_url, headers={"Proxy-Authorization": f"Bearer {token}"}, ssl_context=proxy_context)
    output: dict[str, object] = {"proxy_host": proxy.hostname, "dns": dns, "external_firewall_verified": False}
    try:
        with httpx.Client(proxy=proxy_config, trust_env=False, follow_redirects=False, timeout=15) as client:
            response = client.get(args.allowed_url)
            if response.status_code != 200:
                raise RuntimeError(f"allowed HTTPS endpoint returned HTTP {response.status_code}")
            output["allowed_https"] = {"status": response.status_code, "connected": True}
            try:
                denied = client.get(f"https://{denied_host}/", follow_redirects=False)
                raise RuntimeError(f"proxy did not deny the fixed reserved test hostname (HTTP {denied.status_code})")
            except httpx.ProxyError as exc:
                if "403" not in str(exc):
                    raise RuntimeError("proxy did not return an explicit denial for the reserved hostname") from exc
                output["disallowed_hostname"] = "rejected"
            invalid_config = httpx.Proxy(args.proxy_url, headers={"Proxy-Authorization": "Bearer invalid"}, ssl_context=proxy_context)
            try:
                with httpx.Client(proxy=invalid_config, trust_env=False, follow_redirects=False, timeout=10) as invalid_client:
                    invalid_client.get(args.allowed_url)
                raise RuntimeError("proxy accepted invalid authentication")
            except httpx.ProxyError as exc:
                if "407" not in str(exc):
                    raise RuntimeError("proxy did not return an explicit authentication denial") from exc
                output["invalid_authentication"] = "rejected"
            redirect = client.get(args.redirect_url, follow_redirects=False)
            output["redirect"] = {"status": redirect.status_code, "followed": False}
            if not 300 <= redirect.status_code < 400:
                raise RuntimeError("redirect URL did not return a redirect; refusal could not be verified")
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": type(exc).__name__, **output}, sort_keys=True))
        return 1
    output["status"] = "passed"
    print(json.dumps(output, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
