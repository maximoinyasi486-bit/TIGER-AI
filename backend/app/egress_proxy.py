"""Small HTTPS CONNECT egress proxy with DNS-pinned outbound sockets.

TLS terminates at this proxy. Destination TLS remains end-to-end with the
client, which verifies the original hostname inside the CONNECT tunnel.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import signal
import socket
import ssl
from urllib.parse import urlsplit

LOG = logging.getLogger("tiger.egress")
HEADER_LIMIT = 16 * 1024
CONNECT_TIMEOUT = 10.0
MAX_CONNECTIONS = 64
MAX_TUNNEL_BYTES = 2 * 1024 * 1024


class EgressDenied(Exception):
    pass


def normalize_allowlist(raw: str) -> frozenset[str]:
    hosts = set()
    for item in raw.split(","):
        if not item.strip():
            continue
        try:
            host = item.strip().rstrip(".").encode("idna").decode("ascii").lower()
            ipaddress.ip_address(host.strip("[]"))
        except (ValueError, UnicodeError):
            if not host or "/" in host or "@" in host:
                raise ValueError("invalid hostname allowlist")
        else:
            raise ValueError("IP literals are not allowed in the hostname allowlist")
        hosts.add(host)
    if not hosts:
        raise ValueError("at least one destination hostname is required")
    return frozenset(hosts)


def address_is_public(value: str) -> bool:
    """Accept only globally routable addresses, normalizing mapped IPv4."""
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return bool(address.is_global and not (
        address.is_loopback or address.is_private or address.is_link_local
        or address.is_multicast or address.is_reserved or address.is_unspecified
    ))


async def resolve_public(host: str, *, resolver=None, address_policy=None) -> list[tuple[int, tuple]]:
    """Resolve once, reject the whole answer set if any address is unsafe."""
    loop = asyncio.get_running_loop()
    resolve = resolver or loop.getaddrinfo
    try:
        answers = await asyncio.wait_for(resolve(host, 443, type=socket.SOCK_STREAM), timeout=CONNECT_TIMEOUT)
    except Exception as exc:
        raise EgressDenied("destination unavailable") from exc
    endpoints: list[tuple[int, tuple]] = []
    for family, socktype, proto, _canonname, sockaddr in answers:
        check_address = address_policy or address_is_public
        if family not in (socket.AF_INET, socket.AF_INET6) or not check_address(sockaddr[0]):
            raise EgressDenied("destination denied")
        endpoints.append((family, sockaddr))
    if not endpoints:
        raise EgressDenied("destination unavailable")
    return endpoints


class EgressProxy:
    def __init__(self, allowed_hosts: frozenset[str], auth_token: str, *, max_connections: int = MAX_CONNECTIONS,
                 idle_timeout: float = 60.0):
        if len(auth_token) < 32 or len(auth_token) > 512 or any(not char.isprintable() or char.isspace() for char in auth_token):
            raise ValueError("proxy authentication token must be 32-512 printable non-whitespace characters")
        if not 1 <= max_connections <= MAX_CONNECTIONS:
            raise ValueError("connection limit must be between 1 and 64")
        self.allowed_hosts = allowed_hosts
        self.auth_token = auth_token
        self.max_connections = max_connections
        self.active_tunnels = 0
        self._capacity_lock = asyncio.Lock()
        self._handlers: set[asyncio.Task] = set()
        self._drained = asyncio.Event()
        self._drained.set()
        self._stopping = False
        if idle_timeout <= 0:
            raise ValueError("idle timeout must be positive")
        self.idle_timeout = idle_timeout

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._handlers.add(task)
            self._drained.clear()
        claimed = False
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                request = await reader.readuntil(b"\r\n\r\n")
            if len(request) > HEADER_LIMIT:
                raise EgressDenied("request denied")
            lines = request.decode("ascii").split("\r\n")
            method, target, version = lines[0].split(" ")
            headers = {}
            for line in lines[1:]:
                if ":" in line:
                    name, value = line.split(":", 1)
                    headers[name.strip().lower()] = value.strip()
            if method != "CONNECT" or version not in {"HTTP/1.0", "HTTP/1.1"}:
                raise EgressDenied("request denied")
            import hmac
            if not hmac.compare_digest(headers.get("proxy-authorization", ""), f"Bearer {self.auth_token}"):
                await self._reply(writer, 407, "Proxy Authentication Required")
                return
            parsed = urlsplit("//" + target)
            host = (parsed.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
            try:
                port = parsed.port
            except ValueError as exc:
                raise EgressDenied("destination denied") from exc
            if (not host or port != 443 or host not in self.allowed_hosts or parsed.username
                    or parsed.password or parsed.path or parsed.query or parsed.fragment):
                raise EgressDenied("destination denied")
            async with self._capacity_lock:
                capacity_rejected = self._stopping or self.active_tunnels >= self.max_connections
                if not capacity_rejected:
                    self.active_tunnels += 1
                    claimed = True
            if capacity_rejected:
                await self._reply(writer, 503, "Proxy Capacity Unavailable")
                return
            try:
                endpoints = await resolve_public(host)
                remote_reader = remote_writer = None
                for family, sockaddr in endpoints:
                    sock = socket.socket(family, socket.SOCK_STREAM)
                    sock.setblocking(False)
                    try:
                        await asyncio.wait_for(asyncio.get_running_loop().sock_connect(sock, sockaddr), CONNECT_TIMEOUT)
                        remote_reader, remote_writer = await asyncio.open_connection(sock=sock)
                        break
                    except (OSError, asyncio.TimeoutError):
                        sock.close()
                    except BaseException:
                        sock.close()
                        raise
                if remote_writer is None or remote_reader is None:
                    raise EgressDenied("destination unavailable")
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                try:
                    await self._relay(reader, writer, remote_reader, remote_writer, idle_timeout=self.idle_timeout)
                finally:
                    remote_writer.close()
                    try:
                        await remote_writer.wait_closed()
                    except OSError:
                        pass
                self._log("connected")
            finally:
                if claimed:
                    async with self._capacity_lock:
                        self.active_tunnels -= 1
                    claimed = False
        except (EgressDenied, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, UnicodeError, ValueError, OSError):
            self._log("denied")
            try:
                await self._reply(writer, 403, "Forbidden")
            except OSError:
                pass
        finally:
            if claimed:
                async with self._capacity_lock:
                    self.active_tunnels -= 1
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
            if task is not None:
                self._handlers.discard(task)
                if not self._handlers:
                    self._drained.set()

    async def shutdown(self, timeout: float = 30.0) -> None:
        """Reject new tunnels and drain active handlers, then cancel on deadline."""
        self._stopping = True
        try:
            await asyncio.wait_for(self._drained.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            handlers = tuple(self._handlers)
            for task in handlers:
                task.cancel()
            await asyncio.gather(*handlers, return_exceptions=True)

    @staticmethod
    async def _reply(writer: asyncio.StreamWriter, status: int, reason: str) -> None:
        writer.write(f"HTTP/1.1 {status} {reason}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode())
        await writer.drain()

    @staticmethod
    async def _relay(client_reader, client_writer, remote_reader, remote_writer, *, idle_timeout: float = 60.0) -> None:
        async def pipe(reader, writer):
            total = 0
            while True:
                data = await asyncio.wait_for(reader.read(65536), timeout=idle_timeout)
                if not data:
                    break
                total += len(data)
                if total > MAX_TUNNEL_BYTES:
                    break
                writer.write(data)
                await writer.drain()
        tasks = [asyncio.create_task(pipe(client_reader, remote_writer)), asyncio.create_task(pipe(remote_reader, client_writer))]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.gather(*done, return_exceptions=True)

    @staticmethod
    def _log(event: str) -> None:
        LOG.info(json.dumps({"event": event, "component": "https_egress_proxy"}, separators=(",", ":")))


async def serve() -> None:
    listen = os.environ.get("TIGER_EGRESS_LISTEN", "0.0.0.0:8443")
    try:
        host, port_text = listen.rsplit(":", 1)
        port = int(port_text)
        if not host or not 1 <= port <= 65535:
            raise ValueError
        tls_cert = os.environ["TIGER_EGRESS_TLS_CERT"]
        tls_key = os.environ["TIGER_EGRESS_TLS_KEY"]
        allowlist = normalize_allowlist(os.environ.get("TIGER_EGRESS_ALLOWED_HOSTS", ""))
        token = os.environ["TIGER_EGRESS_AUTH_TOKEN"]
        proxy = EgressProxy(allowlist, token, max_connections=int(os.getenv("TIGER_EGRESS_MAX_CONNECTIONS", "64")),
                            idle_timeout=float(os.getenv("TIGER_EGRESS_IDLE_TIMEOUT", "60")))
    except (KeyError, ValueError) as exc:
        raise RuntimeError("mandatory egress proxy settings are absent or invalid") from exc
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(tls_cert, tls_key)
    server = await asyncio.start_server(proxy.handle, host, port, ssl=context, limit=HEADER_LIMIT)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed_signals = []
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop_event.set)
            installed_signals.append(signum)
        except NotImplementedError:
            pass
    try:
        await stop_event.wait()
    finally:
        server.close()
        await server.wait_closed()
        await proxy.shutdown()
        for signum in installed_signals:
            loop.remove_signal_handler(signum)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(serve())
