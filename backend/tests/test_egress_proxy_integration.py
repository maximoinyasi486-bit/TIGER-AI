"""Loopback-only CONNECT/TLS integration checks with ephemeral certificates.

The injected resolver and address policy are test-only and map an allowlisted
synthetic hostname to a local TLS origin. No external network is contacted.
"""
import asyncio
import contextlib
import socket
import ssl

import httpx
import pytest

from backend.app.egress_proxy import EgressProxy
from backend.tests.tls_helpers import make_test_certificates


async def start_origin(cert, key, body=b"hello"):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)

    async def origin(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode()
                         + b"\r\nConnection: close\r\n\r\n" + body)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(origin, "127.0.0.1", 0, ssl=context)
    return server, server.sockets[0].getsockname()[1]


async def start_proxy(monkeypatch, port, allowed_hosts, cert, key):
    from backend.app import egress_proxy

    async def test_only_resolution(host):
        assert host in allowed_hosts
        return [(socket.AF_INET, ("127.0.0.1", port))]

    monkeypatch.setattr(egress_proxy, "resolve_public", test_only_resolution)
    token = "proxy-test-token-" + "x" * 32
    proxy = EgressProxy(frozenset(allowed_hosts), token)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0, ssl=context)
    return server, token, f"https://127.0.0.1:{server.sockets[0].getsockname()[1]}"


def proxy_config(proxy_url, token, ca):
    context = ssl.create_default_context(cafile=str(ca))
    return httpx.Proxy(proxy_url, headers={"Proxy-Authorization": f"Bearer {token}"}, ssl_context=context)


def origin_verify(ca):
    return ssl.create_default_context(cafile=str(ca))


@pytest.mark.asyncio
async def test_connect_preserves_tls_hostname_and_enforces_proxy_auth(tmp_path, monkeypatch):
    certs = make_test_certificates(tmp_path)
    origin_server, origin_port = await start_origin(certs["trusted_cert"], certs["trusted_key"])
    proxy_server, token, proxy_url = await start_proxy(
        monkeypatch, origin_port, {"origin.test", "wrong-san.test"}, certs["proxy_cert"], certs["proxy_key"]
    )
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    proxy = proxy_config(proxy_url, token, certs["trusted_ca"])
    try:
        async with httpx.AsyncClient(proxy=proxy, verify=origin_verify(certs["trusted_ca"]), trust_env=False) as client:
            assert (await client.get("https://origin.test/")).text == "hello"
        async with httpx.AsyncClient(proxy=proxy_config(proxy_url, token, certs["trusted_ca"]), verify=origin_verify(certs["trusted_ca"]), trust_env=False) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("https://wrong-san.test/")
        for auth in (None, "Bearer " + "z" * 40):
            proxy_headers = {} if auth is None else {"Proxy-Authorization": auth}
            proxy_options = httpx.Proxy(proxy_url, headers=proxy_headers, ssl_context=ssl.create_default_context(cafile=str(certs["trusted_ca"])))
            async with httpx.AsyncClient(proxy=proxy_options, verify=origin_verify(certs["trusted_ca"]), trust_env=False) as client:
                with pytest.raises(httpx.ProxyError):
                    await client.get("https://origin.test/")
        async with httpx.AsyncClient(proxy=proxy_config(proxy_url, token, certs["trusted_ca"]), verify=origin_verify(certs["trusted_ca"]), trust_env=False) as client:
            with pytest.raises(httpx.ProxyError):
                await client.get("https://disallowed.test/")
    finally:
        proxy_server.close()
        origin_server.close()
        await proxy_server.wait_closed()
        await origin_server.wait_closed()


@pytest.mark.asyncio
async def test_untrusted_origin_certificate_is_rejected(tmp_path, monkeypatch):
    certs = make_test_certificates(tmp_path)
    origin_server, port = await start_origin(certs["untrusted_cert"], certs["untrusted_key"])
    server, token, proxy_url = await start_proxy(
        monkeypatch, port, {"origin.test"}, certs["proxy_cert"], certs["proxy_key"]
    )
    try:
        async with httpx.AsyncClient(proxy=proxy_config(proxy_url, token, certs["trusted_ca"]), verify=origin_verify(certs["trusted_ca"]), trust_env=False) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("https://origin.test/")
    finally:
        server.close()
        origin_server.close()
        await server.wait_closed(); await origin_server.wait_closed()


@pytest.mark.asyncio
async def test_cancelled_active_tunnel_closes_origin_socket(tmp_path, monkeypatch):
    certs = make_test_certificates(tmp_path)
    request_received = asyncio.Event()
    origin_disconnected = asyncio.Event()

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certs["trusted_cert"], certs["trusted_key"])

    async def origin(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            request_received.set()
            await reader.read()
            origin_disconnected.set()
        finally:
            writer.close()
            await writer.wait_closed()

    origin_server = await asyncio.start_server(origin, "127.0.0.1", 0, ssl=context)
    port = origin_server.sockets[0].getsockname()[1]
    proxy_server, token, proxy_url = await start_proxy(
        monkeypatch, port, {"origin.test"}, certs["proxy_cert"], certs["proxy_key"]
    )
    request = None
    try:
        async with httpx.AsyncClient(
            proxy=proxy_config(proxy_url, token, certs["trusted_ca"]),
            verify=origin_verify(certs["trusted_ca"]),
            trust_env=False,
        ) as client:
            request = asyncio.create_task(client.get("https://origin.test/"))
            await asyncio.wait_for(request_received.wait(), timeout=2)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            await asyncio.wait_for(origin_disconnected.wait(), timeout=2)
    finally:
        if request is not None and not request.done():
            request.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await request
        proxy_server.close()
        origin_server.close()
        await proxy_server.wait_closed()
        await origin_server.wait_closed()
