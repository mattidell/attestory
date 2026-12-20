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

Under ``ATTESTORY_NATIVE`` (``packages/kernel/native.py``) the ``canonical``
experiment serializes plain values in Rust and hands anything else back here.
The switch is read once, when this module is imported. Native runs first:
it reads only exact built-in values and runs none of their code. When it
declines, ``json.dumps`` runs once, alone; check mode compares the two only
when native answered, so a value whose own code has side effects (a stateful
``__iter__`` on a subclass) is never serialized twice.
"""

from __future__ import annotations

import hashlib
import json
from typing import Final

from packages.kernel import native

_SEPARATORS: Final = (",", ":")


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=_SEPARATORS)


def _sha256(value: object) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


_MODE, _MODULE = native.experiment("canonical")


def canonical_json(value: object) -> str:
    """``json.dumps(value, sort_keys=True, separators=(",", ":"))``."""
    module = _MODULE
    if module is None:
        return json.dumps(value, sort_keys=True, separators=_SEPARATORS)
    text: str | None = module.canonical_json(value)
    if text is None:
        return _json(value)
    if _MODE == "check":
        native.dispatch("canonical", "canonical.canonical_json", lambda: _json(value), lambda _module: text)
    return text


def canonical_sha256(value: object) -> str:
    """The SHA-256 hex digest of ``canonical_json(value)`` as UTF-8."""
    module = _MODULE
    if module is None:
        return hashlib.sha256(
            json.dumps(value, sort_keys=True, separators=_SEPARATORS).encode("utf-8")
        ).hexdigest()
    digest: str | None = module.canonical_sha256(value)
    if digest is None:
        return _sha256(value)
    if _MODE == "check":
        native.dispatch("canonical", "canonical.canonical_sha256", lambda: _sha256(value), lambda _module: digest)
    return digest
