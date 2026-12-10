"""Lose a server's response, through the servers' ``alter_response`` option."""

from __future__ import annotations

from threading import Lock
from typing import Any, Mapping

from packages.derivation.response_seam import LOSE, LostResponse, ResponseAlteration


def lose_first(path_suffix: str) -> ResponseAlteration:
    """Lose only the first response to a request whose path ends with ``path_suffix``.

    The request itself is handled in full; the client sees the connection
    close before any byte of the answer.
    """
    lock = Lock()
    lost = False

    def alter(path: str, _status: int, _body: Mapping[str, Any]) -> LostResponse | None:
        nonlocal lost
        with lock:
            if lost or not path.split("?", 1)[0].endswith(path_suffix):
                return None
            lost = True
            return LOSE

    return alter
