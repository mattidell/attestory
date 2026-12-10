"""A test seam for the loopback servers: lose or replace one API response.

The correction session and entry loop servers take an optional
``alter_response(path, status, body)``. It returns ``None`` to send the
answer as usual, :data:`LOSE` to close the connection before any byte of the
answer (the request itself was handled in full), or bytes to send as the body
in place of the answer. Production servers never take one.
"""

from __future__ import annotations

import socket
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable, Final, Mapping


class LostResponse:
    """The type of :data:`LOSE`."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "LOSE"


LOSE: Final = LostResponse()

ResponseAlteration = Callable[[str, int, Mapping[str, Any]], "bytes | LostResponse | None"]


def send_altered(
    handler: BaseHTTPRequestHandler,
    alter: ResponseAlteration | None,
    status: int,
    body: Mapping[str, Any],
) -> bool:
    """Apply ``alter`` to this response. True when it was lost or replaced."""
    if alter is None:
        return False
    altered = alter(handler.path, status, body)
    if altered is None:
        return False
    if isinstance(altered, LostResponse):
        handler.close_connection = True
        try:
            handler.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        return True
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(altered)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(altered)
    return True
