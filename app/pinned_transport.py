
import ipaddress
import socket

import httpcore
import httpx
from httpx._config import create_ssl_context


class UnsafeResolvedAddress(httpcore.ConnectError):
    """Raised when DNS returns an address that must not be accessed."""


class PinnedNetworkBackend(httpcore.NetworkBackend):
    """
    Resolve a hostname, validate every returned IP, and connect using
    a numeric IP address so the TCP connection does not resolve the
    original hostname again.
    """

    def __init__(self):
        self._backend = httpcore.SyncBackend()

    def connect_tcp(
        self,
        host,
        port,
        timeout=None,
        local_address=None,
        socket_options=None,
    ):
        try:
            records = socket.getaddrinfo(
                host,
                port,
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise httpcore.ConnectError(
                f"DNS resolution failed for {host}"
            ) from exc

        addresses = []
        seen = set()

        for record in records:
            try:
                ip_text = record[4][0].split("%", 1)[0]
                address = ipaddress.ip_address(ip_text)
            except (ValueError, IndexError, TypeError) as exc:
                raise UnsafeResolvedAddress(
                    f"Invalid DNS address returned for {host}"
                ) from exc

            if not address.is_global:
                raise UnsafeResolvedAddress(
                    f"DNS returned a non-public address for {host}"
                )

            key = (record[0], str(address))
            if key not in seen:
                seen.add(key)
                addresses.append((record[0], str(address)))

        if not addresses:
            raise httpcore.ConnectError(
                f"DNS returned no usable addresses for {host}"
            )

        last_error = None

        for family, address in addresses:
            try:
                return self._backend.connect_tcp(
                    host=address,
                    port=port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_error = exc

        if last_error is not None:
            raise last_error

        raise httpcore.ConnectError(
            f"Could not connect to {host}"
        )

    def connect_unix_socket(
        self,
        path,
        timeout=None,
        socket_options=None,
    ):
        raise NotImplementedError(
            "Unix domain sockets are not supported by this transport."
        )

    def sleep(self, seconds):
        self._backend.sleep(seconds)


class PinnedHTTPTransport(httpx.HTTPTransport):
    """
    HTTPX transport backed by a DNS-pinned HTTP Core connection pool.

    HTTPX still handles HTTP requests and TLS hostname verification.
    """
    dns_pinning_enabled = True
    
    def __init__(
        self,
        verify=True,
        cert=None,
        trust_env=False,
        http1=True,
        http2=False,
        limits=None,
        retries=0,
        local_address=None,
        socket_options=None,
    ):
        if limits is None:
            limits = httpx.Limits()

        ssl_context = create_ssl_context(
            verify=verify,
            cert=cert,
            trust_env=trust_env,
        )

        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context,
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            http1=http1,
            http2=http2,
            retries=retries,
            local_address=local_address,
            network_backend=PinnedNetworkBackend(),
            socket_options=socket_options,
        )
