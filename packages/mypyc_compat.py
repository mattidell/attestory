"""``mypyc_attr`` for modules that mypyc compiles, with no runtime dependency.

``packages/accel_guard.py`` lists the compiled modules. They mark a class with
``@mypyc_attr(...)`` (for example ``allow_interpreted_subclasses=True``) where
a test or caller subclasses it in Python. mypyc reads the decorator at build
time; ``mypy_extensions`` ships with mypy, so a plain interpreter without it
gets a no-op instead of an import error. This module is never compiled.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

try:
    from mypy_extensions import mypyc_attr as mypyc_attr
except ImportError:

    def mypyc_attr(*_attrs: object, **_options: object) -> Callable[[Any], Any]:  # type: ignore[misc]
        return lambda target: target
