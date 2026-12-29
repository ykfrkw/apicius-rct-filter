"""Purpose: Isolate HTTPS and distinguish failures before transmission.
Inputs: A fixed service host, encoded path, optional headers and body.
Outputs: Bounded responses without following redirects or exposing credentials.
Depends: Python standard library.
"""

import time
from contextlib import suppress
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection
from typing import Protocol

from . import __version__


@dataclass(frozen=True, slots=True)
class Request:
    host: str
    path: str = field(repr=False)
    body: bytes | None = field(default=None, repr=False)
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    limit: int = 1 << 20

    def __post_init__(self):
        headers = {**self.headers, "User-Agent": f"rct-filter/{__version__}"}
        object.__setattr__(self, "headers", headers)


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    body: bytes = field(default=b"", repr=False)
    retry_after: str | None = field(default=None, repr=False)


class BeforeSend(Exception):
    """No request bytes could have reached the service."""


class Transport(Protocol):
    def send(self, request: Request) -> Response: ...


@dataclass(frozen=True, slots=True)
class HttpsTransport:
    timeout: float = 60

    def send(self, request: Request) -> Response:
        connection = HTTPSConnection(request.host, timeout=self.timeout)
        connected = False
        try:
            connection.connect()
            connected = True
            method = "POST" if request.body is not None else "GET"
            connection.request(method, request.path, request.body, request.headers)
            response = connection.getresponse()
            if response.status != 200:
                return Response(
                    response.status, retry_after=response.getheader("Retry-After")
                )
            content = response.read(request.limit + 1)
            if len(content) <= request.limit and not response.length:
                return Response(response.status, content)
        except (HTTPException, OSError, ValueError, OverflowError):
            if not connected:
                raise BeforeSend() from None
            raise OSError("Request interrupted") from None
        finally:
            connection.close()
        raise OSError("Incomplete or invalid response")


def retry_delay(header: str | None, attempt: int) -> float:
    if header:
        try:
            if header.isdecimal():
                return float(int(header))
            return max(0, parsedate_to_datetime(header).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    return 2 ** (attempt + 1)


def exchange(transport: Transport, request: Request) -> Response | None:
    """Treat unknown transport failures as uncertain without exposing credentials."""
    response = None
    before_send = False
    # Even a custom transport's exception or its chained cause can contain headers.
    with suppress(Exception):
        try:
            response = transport.send(request)
        except BeforeSend:
            before_send = True
    if before_send:
        raise BeforeSend()
    if not isinstance(response, Response) or type(response.status) is not int:
        return None
    if not 200 <= response.status < 600 or not isinstance(response.body, bytes):
        return None
    if len(response.body) > request.limit:
        return None
    return response
