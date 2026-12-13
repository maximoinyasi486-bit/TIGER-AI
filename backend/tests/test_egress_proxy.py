import asyncio
import socket

import pytest

from backend.app.egress_proxy import EgressDenied, EgressProxy, address_is_public, normalize_allowlist, resolve_public


@pytest.mark.parametrize("address,allowed", [
    ("8.8.8.8", True), ("2606:4700:4700::1111", True),
    ("127.0.0.1", False), ("10.1.2.3", False), ("169.254.169.254", False),
    ("192.0.2.1", False), ("224.0.0.1", False), ("0.0.0.0", False),
    ("::1", False), ("fc00::1", False), ("fe80::1", False), ("ff02::1", False),
    ("::ffff:127.0.0.1", False), ("::ffff:8.8.8.8", True),
    ("2001:db8::1", False), ("not-an-address", False),
])
def test_public_address_classification(address, allowed):
    assert address_is_public(address) is allowed


def _answer(address):
    ip = socket.inet_pton(socket.AF_INET6 if ":" in address else socket.AF_INET, address)
    return (socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443, 0, 0) if ":" in address else (address, 443))


@pytest.mark.asyncio
async def test_all_dns_answers_are_validated_and_mixed_answer_fails_closed():
    async def mixed(host, port, **kwargs):
        return [_answer("8.8.8.8"), _answer("10.0.0.4")]
    with pytest.raises(EgressDenied):
        await resolve_public("research.example", resolver=mixed)


@pytest.mark.asyncio
async def test_each_request_resolves_again_and_changed_private_answer_is_denied():
    answers = [[_answer("8.8.8.8")], [_answer("169.254.169.254")]]
    async def changing(host, port, **kwargs):
        return answers.pop(0)
    first = await resolve_public("research.example", resolver=changing)
    assert first[0][1][0] == "8.8.8.8"
    with pytest.raises(EgressDenied):
        await resolve_public("research.example", resolver=changing)


def test_exact_hostname_allowlist_and_deceptive_suffixes():
    allowlist = normalize_allowlist("Research.Example., example.net")
    assert "research.example" in allowlist
    assert "research.example.evil" not in allowlist
    assert "sub.research.example" not in allowlist
    with pytest.raises(ValueError):
        normalize_allowlist("127.0.0.1")


@pytest.mark.asyncio
async def test_dns_failure_is_redacted_and_does_not_return_answers():
    async def broken(host, port, **kwargs):
        raise OSError("sensitive resolver detail")
    with pytest.raises(EgressDenied, match="destination unavailable"):
        await resolve_public("research.example", resolver=broken)


@pytest.mark.asyncio
async def test_prohibited_answer_never_reaches_socket_connect(monkeypatch):
    import backend.app.egress_proxy as module

    async def denied(host, **kwargs):
        raise EgressDenied("destination denied")
    monkeypatch.setattr(module, "resolve_public", denied)

    class Reader:
        async def readuntil(self, marker):
            return (b"CONNECT research.example:443 HTTP/1.1\r\n"
                    b"Proxy-Authorization: Bearer " + b"x" * 32 + b"\r\n\r\n")

    class Writer:
        def __init__(self): self.data = bytearray()
        def write(self, data): self.data.extend(data)
        async def drain(self): pass
        def close(self): pass
        async def wait_closed(self): pass

    class NoSocket:
        def __init__(self, *args, **kwargs):
            raise AssertionError("socket created after DNS validation failed")
    monkeypatch.setattr(module.socket, "socket", NoSocket)
    writer = Writer()
    await EgressProxy(frozenset({"research.example"}), "x" * 32).handle(Reader(), writer)
    assert b"403 Forbidden" in writer.data


@pytest.mark.asyncio
async def test_cancelled_connection_setup_closes_created_socket(monkeypatch):
    import backend.app.egress_proxy as module

    async def resolved(_host):
        return [(socket.AF_INET, ("8.8.8.8", 443))]
    monkeypatch.setattr(module, "resolve_public", resolved)

    class Reader:
        async def readuntil(self, marker):
            return b"CONNECT research.example:443 HTTP/1.1\r\nProxy-Authorization: Bearer " + b"x" * 32 + b"\r\n\r\n"

    class Writer:
        def write(self, _data): pass
        async def drain(self): pass
        def close(self): pass
        async def wait_closed(self): pass

    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    never = asyncio.Event()
    original_socket = socket.socket
    opened = []

    def track_socket(*args, **kwargs):
        item = original_socket(*args, **kwargs)
        opened.append(item)
        return item

    async def pending_connect(_sock, _address):
        started.set()
        await never.wait()

    monkeypatch.setattr(module.socket, "socket", track_socket)
    monkeypatch.setattr(loop, "sock_connect", pending_connect)
    task = asyncio.create_task(EgressProxy(frozenset({"research.example"}), "x" * 32).handle(Reader(), Writer()))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(opened) == 1
    assert opened[0].fileno() == -1


@pytest.mark.asyncio
async def test_tunnel_relay_enforces_directional_byte_limit():
    source = asyncio.StreamReader()
    opposite = asyncio.StreamReader()
    source.feed_data(b"a" * (1024 * 1024))
    source.feed_data(b"b" * (1024 * 1024))
    source.feed_data(b"overflow")

    class Writer:
        def __init__(self): self.parts = []
        def write(self, data): self.parts.append(data)
        async def drain(self): pass

    to_remote, to_client = Writer(), Writer()
    await EgressProxy._relay(source, to_client, opposite, to_remote, idle_timeout=0.2)
    assert sum(map(len, to_remote.parts)) == 2 * 1024 * 1024
    assert not to_client.parts


@pytest.mark.asyncio
async def test_tunnel_relay_enforces_byte_limit_in_both_directions():
    client, remote = asyncio.StreamReader(), asyncio.StreamReader()
    client.feed_data(b"c" * (2 * 1024 * 1024 + 1))
    remote.feed_data(b"r" * (2 * 1024 * 1024 + 1))

    class Writer:
        def __init__(self): self.count = 0
        def write(self, data): self.count += len(data)
        async def drain(self): pass

    to_remote, to_client = Writer(), Writer()
    await EgressProxy._relay(client, to_client, remote, to_remote, idle_timeout=0.2)
    assert to_remote.count == 2 * 1024 * 1024
    assert to_client.count == 2 * 1024 * 1024


@pytest.mark.asyncio
async def test_tunnel_relay_closes_idle_tunnel():
    client_reader, remote_reader = asyncio.StreamReader(), asyncio.StreamReader()

    class Writer:
        def write(self, _data): pass
        async def drain(self): pass

    await asyncio.wait_for(
        EgressProxy._relay(client_reader, Writer(), remote_reader, Writer(), idle_timeout=0.02),
        timeout=0.5,
    )


class _RequestReader:
    def __init__(self, token="x" * 40):
        self.token = token

    async def readuntil(self, _marker):
        return (b"CONNECT research.example:443 HTTP/1.1\r\nProxy-Authorization: Bearer "
                + self.token.encode() + b"\r\n\r\n")


class _RequestWriter:
    def __init__(self):
        self.data = bytearray()
        self.closed = False

    def write(self, data): self.data.extend(data)
    async def drain(self): pass
    def close(self): self.closed = True
    async def wait_closed(self): pass


@pytest.mark.asyncio
async def test_capacity_rejects_excess_tunnel_and_recovers(monkeypatch):
    import backend.app.egress_proxy as module

    async def resolved(_host):
        return [(socket.AF_INET, ("127.0.0.1", 443))]
    monkeypatch.setattr(module, "resolve_public", resolved)
    entered, release = asyncio.Event(), asyncio.Event()

    async def relay(*_args, **_kwargs):
        entered.set()
        await release.wait()
    monkeypatch.setattr(EgressProxy, "_relay", relay)
    origin = await asyncio.start_server(lambda _r, w: None, "127.0.0.1", 0)
    port = origin.sockets[0].getsockname()[1]
    async def resolved_local(_host):
        return [(socket.AF_INET, ("127.0.0.1", port))]
    monkeypatch.setattr(module, "resolve_public", resolved_local)
    proxy = EgressProxy(frozenset({"research.example"}), "x" * 40, max_connections=1)
    first_writer = _RequestWriter()
    first = asyncio.create_task(proxy.handle(_RequestReader(), first_writer))
    await asyncio.wait_for(entered.wait(), 1)
    rejected = _RequestWriter()
    await proxy.handle(_RequestReader(), rejected)
    assert b"503 Proxy Capacity Unavailable" in rejected.data
    assert proxy.active_tunnels == 1
    release.set()
    await first
    assert proxy.active_tunnels == 0
    recovered = _RequestWriter()
    await proxy.handle(_RequestReader(), recovered)
    assert b"503 Proxy Capacity Unavailable" not in recovered.data
    origin.close()
    await origin.wait_closed()


@pytest.mark.asyncio
async def test_shutdown_drains_active_tunnel_and_rejects_new_requests(monkeypatch):
    import backend.app.egress_proxy as module

    origin = await asyncio.start_server(lambda _r, w: None, "127.0.0.1", 0)
    port = origin.sockets[0].getsockname()[1]
    async def resolved(_host): return [(socket.AF_INET, ("127.0.0.1", port))]
    monkeypatch.setattr(module, "resolve_public", resolved)
    entered, release = asyncio.Event(), asyncio.Event()
    async def relay(*_args, **_kwargs):
        entered.set()
        await release.wait()
    monkeypatch.setattr(EgressProxy, "_relay", relay)
    proxy = EgressProxy(frozenset({"research.example"}), "x" * 40, max_connections=1)
    active = asyncio.create_task(proxy.handle(_RequestReader(), _RequestWriter()))
    await asyncio.wait_for(entered.wait(), 1)
    drain = asyncio.create_task(proxy.shutdown(timeout=1))
    await asyncio.sleep(0)
    denied = _RequestWriter()
    await proxy.handle(_RequestReader(), denied)
    assert b"503 Proxy Capacity Unavailable" in denied.data
    release.set()
    await asyncio.gather(active, drain)
    assert proxy.active_tunnels == 0
    assert not proxy._handlers
    origin.close()
    await origin.wait_closed()


@pytest.mark.asyncio
async def test_concurrent_authentication_failures_do_not_leak_handlers():
    proxy = EgressProxy(frozenset({"research.example"}), "x" * 40)
    writers = [_RequestWriter() for _ in range(40)]
    await asyncio.gather(*(proxy.handle(_RequestReader("wrong"), writer) for writer in writers))
    assert all(b"407 Proxy Authentication Required" in writer.data for writer in writers)
    assert not proxy._handlers
    assert proxy.active_tunnels == 0


@pytest.mark.asyncio
async def test_shutdown_timeout_cancels_connection_setup(monkeypatch):
    import backend.app.egress_proxy as module

    async def resolved(_host): return [(socket.AF_INET, ("8.8.8.8", 443))]
    monkeypatch.setattr(module, "resolve_public", resolved)
    loop = asyncio.get_running_loop()
    connecting = asyncio.Event()
    async def never_connect(_sock, _address):
        connecting.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(loop, "sock_connect", never_connect)
    proxy = EgressProxy(frozenset({"research.example"}), "x" * 40, max_connections=1)
    task = asyncio.create_task(proxy.handle(_RequestReader(), _RequestWriter()))
    await asyncio.wait_for(connecting.wait(), 1)
    await proxy.shutdown(timeout=0.01)
    assert task.cancelled()
    assert proxy.active_tunnels == 0
    assert not proxy._handlers


@pytest.mark.asyncio
async def test_repeated_listener_startup_shutdown_closes_sockets_and_tasks():
    for _ in range(5):
        proxy = EgressProxy(frozenset({"research.example"}), "x" * 40)
        server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
        sockets = tuple(server.sockets or ())
        server.close()
        await server.wait_closed()
        await proxy.shutdown(timeout=0.1)
        assert all(sock.fileno() == -1 for sock in sockets)
        assert proxy.active_tunnels == 0
        assert not proxy._handlers


@pytest.mark.asyncio
async def test_proxy_service_fails_clearly_when_mandatory_settings_are_missing(monkeypatch):
    import backend.app.egress_proxy as module

    for name in (
        "TIGER_EGRESS_TLS_CERT", "TIGER_EGRESS_TLS_KEY", "TIGER_EGRESS_ALLOWED_HOSTS",
        "TIGER_EGRESS_AUTH_TOKEN", "TIGER_EGRESS_MAX_CONNECTIONS", "TIGER_EGRESS_IDLE_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="mandatory egress proxy settings"):
        await module.serve()
