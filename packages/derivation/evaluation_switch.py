"""``ATTESTORY_EVAL``: which evaluator implementation ``evaluate`` is.

``evaluation/core.py`` reads it once, at import. Unset, empty or ``tree`` is
the tree walker; ``bytecode`` is the VM (``evaluation/vm.py``); ``check`` runs
both and raises on the first difference. ``native`` runs the Rust VM of the
native lab (``lab/native/src/vm.rs``) and ``native-check`` compares it with
the walker the way ``check`` does. Any other value fails the import.

The native lab's own switch, ``ATTESTORY_NATIVE`` (``packages/kernel/native.py``),
turns the ``vm`` experiment on too: ``1`` or ``vm`` means ``native``, and
``check`` or ``vm-check`` means ``native-check``. Set both, and they must
agree.

It lives outside ``evaluation/`` because evaluation modules read no ambient
state (``tests/derivation/test_portability.py``, ``SealedExecution``). The
switch picks an implementation, never a result: ``check`` proves the VM
returns what the walker returns.
"""

from __future__ import annotations

import os
from typing import Final, Mapping

from packages.kernel import native

ENV_VAR: Final = "ATTESTORY_EVAL"
MODES: Final = ("tree", "bytecode", "check", "native", "native-check")
_FROM_NATIVE: Final = {"off": None, "native": "native", "check": "native-check"}


def eval_mode(environ: Mapping[str, str] = os.environ) -> str:
    """The mode ``environ`` names."""
    mode = environ.get(ENV_VAR, "")
    if mode and mode not in MODES:
        raise ValueError(f"{ENV_VAR} must be unset or one of {', '.join(MODES)}")
    implied = _FROM_NATIVE[native.parse_switch(environ.get(native.ENV_VAR))[0]["vm"]]
    if implied is not None and mode and mode != implied:
        raise ValueError(
            f"{ENV_VAR}={mode} conflicts with {native.ENV_VAR}={environ[native.ENV_VAR]}, which means {implied}"
        )
    return mode or implied or "tree"
