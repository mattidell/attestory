"""Compile the allowlisted hot modules with mypyc, in place, and guard the result.

Subcommands:

- ``build``: remove any earlier build, compile ``ALLOWLIST`` so each ``.so``
  sits next to its ``.py`` (and shadows it on import), and write
  ``generated/mypyc/manifest.json``.
- ``clean``: remove every compiled file and ``generated/mypyc/``.
- ``status``: run the stale-binary guard and report each allowlisted module as
  pure or compiled. Exits 1 when the guard would refuse to start.

The manifest records each module's source SHA-256, each artifact's size and
SHA-256, a hash of the build inputs (this file, ``mypy.ini``, the allowlist and
the mypy version, which pins mypyc), the Python cache tag and the extension
suffix. Builds are per interpreter. ``packages/accel_guard.py`` holds the
allowlist and checks all of it at import time; it is loaded here by path
because ``clean`` and ``build`` must run while a stale build makes
``import packages`` fail. ``ATTESTORY_ACCEL`` (``off``, ``auto``, ``require``)
is described there.

Compiled output, ``build/`` and ``generated/mypyc/`` are ignored by git.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

OPT_LEVEL = "3"
BUILD_DIR = "generated/mypyc/build"

_SETUP = """\
from mypyc.build import mypycify
from setuptools import setup

setup(
    name="attestory-accel",
    ext_modules=mypycify({paths!r}, opt_level={opt_level!r}, target_dir={target_dir!r}),
)
"""

CompileStep = Callable[[Path, Sequence[str]], None]


def load_guard(root: Path = ROOT) -> ModuleType:
    """``packages/accel_guard.py``, loaded without running ``packages/__init__``."""
    path = root / "packages" / "accel_guard.py"
    spec = importlib.util.spec_from_file_location("_attestory_accel_guard", path)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def unowned(root: Path = ROOT) -> list[str]:
    """Compiled files that are not outputs of building the allowlist."""
    guard = load_guard(root)
    return [
        relpath
        for relpath in guard.compiled_files(str(root), guard.ALLOWLIST, full=True)
        if not guard.artifact_owned(relpath, guard.ALLOWLIST)
    ]


def clean(root: Path = ROOT) -> list[str]:
    """Remove this tool's outputs and the build directory; return what was removed.

    A compiled file that is neither an allowlisted module's output nor recorded
    in the manifest is not ours and stays (see ``unowned``).
    """
    guard = load_guard(root)
    manifest_path = root / guard.MANIFEST_RELPATH
    recorded: set[str] = set()
    if manifest_path.exists():
        try:
            recorded = set(json.loads(manifest_path.read_text(encoding="utf-8"))["artifacts"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    removed = [
        relpath
        for relpath in guard.compiled_files(str(root), guard.ALLOWLIST, full=True)
        if relpath in recorded or guard.artifact_owned(relpath, guard.ALLOWLIST)
    ]
    for relpath in removed:
        (root / relpath).unlink()
    mypyc_dir = root / "generated" / "mypyc"
    if mypyc_dir.exists():
        shutil.rmtree(mypyc_dir)
        removed.append("generated/mypyc/")
    return removed


def _mypyc_compile(root: Path, allowlist: Sequence[str]) -> None:
    script = _SETUP.format(
        paths=list(allowlist), opt_level=OPT_LEVEL, target_dir=f"{BUILD_DIR}/c"
    )
    with tempfile.TemporaryDirectory() as scratch:
        setup_py = Path(scratch) / "setup.py"
        setup_py.write_text(script, encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable, str(setup_py), "build_ext", "--inplace",
                "--build-temp", f"{BUILD_DIR}/temp", "--build-lib", f"{BUILD_DIR}/lib",
            ],
            cwd=root, capture_output=True, text=True, check=False,
        )
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).splitlines()[-40:])
        raise RuntimeError(f"mypyc build failed:\n{tail}")


def build(root: Path = ROOT, *, compile_step: CompileStep | None = None) -> dict[str, Any]:
    """Compile ``ALLOWLIST`` in place and write the manifest; return it."""
    guard = load_guard(root)
    allowlist = tuple(guard.ALLOWLIST)
    for relpath in allowlist:
        if not (root / relpath).is_file():
            raise FileNotFoundError(f"allowlisted module {relpath} does not exist")
    clean(root)
    stray = unowned(root)
    if stray:
        raise RuntimeError(
            "refusing to build beside compiled files that are not allowlist outputs "
            f"(remove them by hand): {', '.join(stray)}"
        )
    mypy_version = guard.mypy_version()
    inputs = guard.build_inputs_hash(str(root), allowlist, mypy_version)
    sources = {relpath: guard.sha256_file(str(root / relpath)) for relpath in allowlist}
    try:
        (compile_step or _mypyc_compile)(root, allowlist)
        artifacts = guard.compiled_files(str(root), allowlist, full=True)
        for artifact in artifacts:
            if not guard.artifact_owned(artifact, allowlist):
                raise RuntimeError(f"mypyc produced an unexpected compiled file: {artifact}")
        for relpath in allowlist:
            if not any(guard.module_artifact(a, relpath) for a in artifacts):
                raise RuntimeError(f"mypyc produced no compiled file for {relpath}")
        # The binaries were built from the bytes hashed above, or not at all.
        if inputs != guard.build_inputs_hash(str(root), allowlist, mypy_version) or sources != {
            relpath: guard.sha256_file(str(root / relpath)) for relpath in allowlist
        }:
            raise RuntimeError("a source or build input changed during the build; rebuild")
        cache_tag, ext_suffix = guard.running_interpreter()
        manifest: dict[str, Any] = {
            "schema": guard.MANIFEST_SCHEMA,
            "build_inputs_hash": inputs,
            "mypy_version": mypy_version,
            "cache_tag": cache_tag,
            "ext_suffix": ext_suffix,
            "modules": {relpath: {"source_sha256": sources[relpath]} for relpath in allowlist},
            "artifacts": {
                artifact: {
                    "sha256": guard.sha256_file(str(root / artifact)),
                    "size": os.stat(root / artifact).st_size,
                }
                for artifact in artifacts
            },
        }
        manifest_path = root / guard.MANIFEST_RELPATH
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except BaseException:
        clean(root)
        raise
    return manifest


def status(root: Path = ROOT) -> int:
    """Print the guard's verdict and each allowlisted module's state."""
    guard = load_guard(root)
    mode = os.environ.get(guard.ENV_VAR, "") or "auto"
    print(f"{guard.ENV_VAR}={mode}")
    try:
        guard.check(str(root), install_finder=False)
    except guard.AccelGuardError as error:
        print(f"REFUSED: {error}")
        return 1
    manifest_path = root / guard.MANIFEST_RELPATH
    if not manifest_path.exists():
        for relpath in guard.ALLOWLIST:
            print(f"pure      {relpath}")
        return 0
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for artifact, record in sorted(manifest["artifacts"].items()):
        if guard.sha256_file(str(root / artifact)) != record["sha256"]:
            print(f"REFUSED: {artifact} bytes differ from the manifest")
            return 1
    for relpath in guard.ALLOWLIST:
        print(f"compiled  {relpath}")
    print(f"fresh for {manifest['cache_tag']}, mypy {manifest['mypy_version']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("command", choices=("build", "clean", "status"))
    args = parser.parse_args(argv)
    if args.command == "build":
        manifest = build()
        for artifact in sorted(manifest["artifacts"]):
            print(f"built {artifact}")
        return status()
    if args.command == "clean":
        removed = clean()
        print("\n".join(f"removed {path}" for path in removed) or "nothing to remove")
        stray = unowned()
        for path in stray:
            print(f"left alone (not an allowlist output): {path}")
        return 1 if stray else 0
    return status()


if __name__ == "__main__":
    raise SystemExit(main())
