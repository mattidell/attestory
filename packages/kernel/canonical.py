"""Canonical JSON text and its SHA-256.

``canonical_json(value)`` is exactly
``json.dumps(value, sort_keys=True, separators=(",", ":"))``, defaults and
all: tuples serialize as arrays, ``str``/``int``/``float`` subclasses are
accepted, NaN and the infinities become ``NaN``/``Infinity``, and a key
``json.dumps`` would coerce or refuse is coerced or refused the same way, with
the same exception. ``canonical_sha256(value)`` is the SHA-256 hex digest of
that text's UTF-8 bytes.

A caller whose ``json.dumps`` options are exactly these goes through here, so
every content checksum has one definition. Options that differ (``indent``,
``ensure_ascii=False``, ``allow_nan=False``) stay ``json.dumps`` at the call
site.
"""

from __future__ import annotations

import hashlib
import json
from typing import Final

_SEPARATORS: Final = (",", ":")


def canonical_json(value: object) -> str:
    """``json.dumps(value, sort_keys=True, separators=(",", ":"))``."""
    return json.dumps(value, sort_keys=True, separators=_SEPARATORS)


def canonical_sha256(value: object) -> str:
    """The SHA-256 hex digest of ``canonical_json(value)`` as UTF-8."""
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=_SEPARATORS).encode("utf-8")
    ).hexdigest()
