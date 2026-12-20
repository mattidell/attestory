"""``ATTESTORY_EVAL``: which evaluator implementation ``evaluate`` is.

``evaluation/core.py`` reads it once, at import. Unset, empty or ``tree`` is
the tree walker; ``bytecode`` is the VM (``evaluation/vm.py``); ``check`` runs
both and raises on the first difference. Any other value fails the import.

It lives outside ``evaluation/`` because evaluation modules read no ambient
state (``tests/derivation/test_portability.py``, ``SealedExecution``). The
switch picks an implementation, never a result: ``check`` proves the VM
returns what the walker returns.
"""

from __future__ import annotations

import os
from typing import Final, Mapping

ENV_VAR: Final = "ATTESTORY_EVAL"
MODES: Final = ("tree", "bytecode", "check")


def eval_mode(environ: Mapping[str, str] = os.environ) -> str:
    """The mode ``environ`` names."""
    mode = environ.get(ENV_VAR, "") or "tree"
    if mode not in MODES:
        raise ValueError(f"{ENV_VAR} must be unset or one of {', '.join(MODES)}")
    return mode
