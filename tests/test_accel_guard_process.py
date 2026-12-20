"""The guard in a fresh interpreter, and one real mypyc round trip.

``tests/test_accel_guard.py`` covers the checks in-process. These tests start
ordinary child interpreters that import an allowlisted module, as any
application, tool or worker would, on a synthetic copy of the guard and build
tool. The real compile uses placeholder modules, never repository code, and
runs only where a C compiler and mypyc are available. Starting processes makes
this module a live-lane module by construction.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

from packages import accel_guard
from tools import build_mypyc

REPO = Path(__file__).resolve().parents[1]
ALLOW = tuple(accel_guard.ALLOWLIST)
MODULE = accel_guard.module_name(ALLOW[0])

PLACEHOLDER = '''\
"""Placeholder for an allowlisted module."""

VALUE: int = 1


def bump(value: int) -> int:
    return value + 1
'''

CAN_COMPILE = (
    importlib.util.find_spec("mypyc") is not None
    and importlib.util.find_spec("setuptools") is not None
    and any(shutil.which(compiler) for compiler in ("cc", "gcc", "clang"))
)


def make_tree(root: Path) -> None:
    """The real guard, build tool and ``mypy.ini`` around placeholder modules."""
    for relpath in ("packages/__init__.py", "packages/accel_guard.py", "tools/build_mypyc.py", "mypy.ini"):
        (root / relpath).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relpath, root / relpath)
    for relpath in ALLOW:
        directory = root / relpath
        for parent in list(directory.parents)[::-1]:
            if parent == root or root not in parent.parents:
                continue
            parent.mkdir(exist_ok=True)
            (parent / "__init__.py").touch()
        (root / relpath).write_text(PLACEHOLDER, encoding="utf-8")


def run(root: Path, *argv: str, accel: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", accel_guard.ENV_VAR)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if accel is not None:
        env[accel_guard.ENV_VAR] = accel
    return subprocess.run(
        [sys.executable, *argv], cwd=root, env=env, capture_output=True, text=True, check=False
    )


def import_module(root: Path, accel: str | None = None) -> subprocess.CompletedProcess[str]:
    return run(root, "-c", f"import {MODULE} as m; print(m.__file__)", accel=accel)


class ProcessTestCase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        make_tree(self.root)

    def tool(self, command: str) -> subprocess.CompletedProcess[str]:
        return run(self.root, "tools/build_mypyc.py", command)


class FreshInterpreterTests(ProcessTestCase):
    def test_a_pure_tree_imports_in_auto_and_off_and_refuses_require(self) -> None:
        for accel in (None, "auto", "off"):
            result = import_module(self.root, accel)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.strip().endswith(".py"), result.stdout)
        refused = import_module(self.root, "require")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("AccelGuardError", refused.stderr)
        self.assertIn("nothing is built", refused.stderr)

    def test_a_stale_build_stops_any_process_that_imports_packages(self) -> None:
        build_mypyc.build(self.root, compile_step=_fake_compile)
        (self.root / ALLOW[0]).write_text(PLACEHOLDER + "\nVALUE = 2\n", encoding="utf-8")
        for accel in (None, "auto", "require"):
            result = import_module(self.root, accel)
            self.assertNotEqual(result.returncode, 0, accel)
            self.assertIn("stale or foreign mypyc build", result.stderr)
        # Not just the module: the package itself refuses to import.
        self.assertNotEqual(run(self.root, "-c", "import packages").returncode, 0)
        status = self.tool("status")
        self.assertEqual(status.returncode, 1)
        self.assertIn("REFUSED", status.stdout)

    def test_off_refuses_while_a_build_is_present_and_clean_restores_it(self) -> None:
        build_mypyc.build(self.root, compile_step=_fake_compile)
        refused = import_module(self.root, "off")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("compiled files are present", refused.stderr)
        self.assertEqual(self.tool("clean").returncode, 0)
        self.assertEqual(import_module(self.root, "off").returncode, 0)
        self.assertEqual(self.tool("status").returncode, 0)


@unittest.skipUnless(CAN_COMPILE, "needs mypyc, setuptools and a C compiler")
class RealCompileTests(ProcessTestCase):
    def test_build_require_edit_refuse_clean_off(self) -> None:
        built = self.tool("build")
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        self.assertIn("built ", built.stdout)

        compiled = import_module(self.root, "require")
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        self.assertTrue(compiled.stdout.strip().endswith(".so"), compiled.stdout)
        self.assertEqual(import_module(self.root).stdout, compiled.stdout)
        self.assertEqual(self.tool("status").returncode, 0)
        self.assertNotEqual(import_module(self.root, "off").returncode, 0)

        (self.root / ALLOW[0]).write_text(PLACEHOLDER + "\nVALUE = 2\n", encoding="utf-8")
        for accel in (None, "require"):
            stale = import_module(self.root, accel)
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("source changed since the build", stale.stderr)

        self.assertEqual(self.tool("clean").returncode, 0)
        pure = import_module(self.root, "off")
        self.assertEqual(pure.returncode, 0, pure.stderr)
        self.assertTrue(pure.stdout.strip().endswith(".py"), pure.stdout)
        self.assertNotEqual(import_module(self.root, "require").returncode, 0)


def _fake_compile(root: Path, allowlist: Sequence[str]) -> None:
    suffix = accel_guard.running_interpreter()[1]
    for relpath in allowlist:
        (root / (relpath[: -len(".py")] + suffix)).write_bytes(b"placeholder")


if __name__ == "__main__":
    unittest.main()
