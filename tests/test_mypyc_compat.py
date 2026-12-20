"""``packages.mypyc_compat.mypyc_attr`` marks classes without a runtime dependency."""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from unittest import mock

from packages import mypyc_compat


class MypycAttrFallbackTests(unittest.TestCase):
    def test_the_marker_returns_the_class_unchanged(self) -> None:
        @mypyc_compat.mypyc_attr(allow_interpreted_subclasses=True)
        class Marked:
            pass

        self.assertIs(type(Marked), type)
        self.assertEqual(Marked.__name__, "Marked")

    def test_a_mypy_extensions_without_the_marker_still_imports(self) -> None:
        self.addCleanup(importlib.reload, mypyc_compat)  # runs after the patch is undone
        with mock.patch.dict(sys.modules, {"mypy_extensions": types.ModuleType("mypy_extensions")}):
            fallback = importlib.reload(mypyc_compat)
            marked = fallback.mypyc_attr(native_class=False)(int)
        self.assertIs(marked, int)
