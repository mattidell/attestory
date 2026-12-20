"""Stale-binary guard and ``ATTESTORY_ACCEL`` switch for mypyc builds.

``tools/build_mypyc.py`` compiles the allowlisted hot modules in place, so a
``.so`` sits next to its ``.py`` and shadows it on import. A compiled module
that no longer matches its source would be silently wrong, so ``packages/``
runs this guard first (from ``packages/__init__.py``), before any allowlisted
module can be imported. Every process that imports ``packages`` is covered:
the application, ``tools/``, workers and pytest.

Stdlib only, and it imports nothing from ``packages``. ``ALLOWLIST`` lives
here, not in the build tool, so the runtime check and the build read one
constant without ``packages`` importing ``tools``.

It fails loudly (``AccelGuardError``, a ``RuntimeError`` so no ``except
ImportError`` can swallow it) when:

- a compiled artifact under ``packages/`` is not in the manifest, or belongs
  to a module that is not allowlisted;
- a module was built from different source bytes or build inputs (SHA-256,
  never mtime), or a recorded artifact changed or vanished;
- a build is for another interpreter (checked both ways: the manifest's
  interpreter against the running one, and every compiled file's suffix
  against the running interpreter's);
- the ``ATTESTORY_ACCEL`` switch is violated.

``ATTESTORY_ACCEL``: ``off`` asserts no allowlisted module loads from a
compiled file, ``auto`` (the default) uses a fresh build when present, and
``require`` asserts every allowlisted module loads compiled. ``off`` and
``require`` also install an import hook that enforces the assertion at the
moment an allowlisted module is imported.

With no manifest, the guard looks only at the directories where an unrecorded
build could shadow or accompany an allowlisted module (the repository root and
each allowlisted module's directory), one directory listing each. A full walk
of ``packages/`` (following symlinks, as imports do) happens once a manifest or
a root ``build/`` exists. ``require`` also re-hashes every artifact; the other
modes compare recorded sizes.
"""

from __future__ import annotations

import os
import sys

# The guard runs on every process start, so it avoids importing `typing`
# for annotations alone (they are strings under `from __future__`).
TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from importlib.machinery import ModuleSpec
    from types import ModuleType

ALLOWLIST: tuple[str, ...] = (
    "packages/derivation/authorization_closure.py",
    "packages/derivation/live.py",
    "packages/derivation/marshal.py",
    "packages/derivation/production_resolver.py",
    "packages/derivation/rule_ast/symbols.py",
    "packages/kernel/facts.py",
    "packages/kernel/json_schema.py",
)

ENV_VAR = "ATTESTORY_ACCEL"
MODES = ("off", "auto", "require")
MANIFEST_RELPATH = "generated/mypyc/manifest.json"
MANIFEST_SCHEMA = "accel-manifest.v1"
INPUT_FILES = ("tools/build_mypyc.py", "mypy.ini")

REMEDY = (
    "Rebuild with `python3 tools/build_mypyc.py build`, or remove the build "
    "with `python3 tools/build_mypyc.py clean`."
)

_SKIP_DIRS = frozenset({"__pycache__", "node_modules"})
_COMPILED_SUFFIXES = (".so", ".pyd")


class AccelGuardError(RuntimeError):
    """The compiled build does not match the source, or a switch is violated."""


def default_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def module_name(relpath: str) -> str:
    """``packages/derivation/shapes.py`` -> ``packages.derivation.shapes``."""
    dotted = relpath[: -len(".py")].replace("/", ".")
    return dotted[: -len(".__init__")] if dotted.endswith(".__init__") else dotted


def sha256_file(path: str) -> str:
    import hashlib

    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def mypy_version() -> str:
    from importlib import metadata

    try:
        return metadata.version("mypy")
    except metadata.PackageNotFoundError:
        return "unknown"


def running_interpreter() -> tuple[str, str]:
    """The cache tag and primary extension suffix this interpreter loads."""
    from importlib.machinery import EXTENSION_SUFFIXES

    return sys.implementation.cache_tag or "unknown", EXTENSION_SUFFIXES[0]


def build_inputs_hash(root: str, allowlist: Sequence[str], mypy_ver: str) -> str:
    """Everything that, changed, makes an existing build stale.

    The allowlist, the mypy version (it pins mypyc), and the bytes of the
    build tool (which holds the mypyc options) and ``mypy.ini`` (which mypyc
    reads).
    """
    import hashlib

    digest = hashlib.sha256()
    fields: list[tuple[str, bytes]] = [
        ("allowlist", "\n".join(sorted(allowlist)).encode()),
        ("mypy", mypy_ver.encode()),
    ]
    for relpath in INPUT_FILES:
        try:
            with open(os.path.join(root, relpath), "rb") as handle:
                data = handle.read()
        except FileNotFoundError:
            data = b"<missing>"
        fields.append((relpath, data))
    for label, data in fields:
        digest.update(label.encode())
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def compiled_files(root: str, allowlist: Sequence[str], *, full: bool) -> list[str]:
    """Compiled files (root-relative, posix, sorted) that could affect imports.

    The repository root is always listed (a multi-module build keeps its shared
    runtime there). ``full`` walks ``packages/``, following symlinks as the
    import system does; otherwise only the directories holding allowlisted
    modules are listed.
    """
    found: set[str] = set()
    _list_compiled(root, "", found)
    if full:
        _walk_compiled(root, "packages", found, frozenset())
    else:
        for reldir in {os.path.dirname(relpath) for relpath in allowlist}:
            _list_compiled(root, reldir, found)
    return sorted(found)


def _list_compiled(root: str, reldir: str, found: set[str]) -> None:
    try:
        entries = list(os.scandir(os.path.join(root, reldir)))
    except FileNotFoundError:
        return
    for entry in entries:
        if entry.name.endswith(_COMPILED_SUFFIXES) and entry.is_file():
            found.add(f"{reldir}/{entry.name}" if reldir else entry.name)


def _walk_compiled(root: str, reldir: str, found: set[str], ancestors: frozenset[str]) -> None:
    # Only the current path is tracked, so every importable alias of a
    # directory is checked and a symlink loop still ends.
    real = os.path.realpath(os.path.join(root, reldir))
    if real in ancestors:
        return
    ancestors = ancestors | {real}
    try:
        entries = list(os.scandir(os.path.join(root, reldir)))
    except FileNotFoundError:
        return
    for entry in entries:
        relpath = f"{reldir}/{entry.name}"
        if entry.is_dir():
            if entry.name not in _SKIP_DIRS:
                _walk_compiled(root, relpath, found, ancestors)
        elif entry.name.endswith(_COMPILED_SUFFIXES):
            found.add(relpath)


def _stem(artifact: str) -> tuple[str, str, str]:
    """Directory, module stem and extension tail of a compiled file's path."""
    directory, _, filename = artifact.rpartition("/")
    stem, _, tail = filename.partition(".")
    return directory, stem, tail


def _extension_tail(tail: str) -> bool:
    """A tail the import system loads: ``so``, ``abi3.so``, ``cpython-314-darwin.so``, ``cp313-win_amd64.pyd``."""
    if tail in ("so", "pyd"):
        return True
    body, _, extension = tail.rpartition(".")
    if extension not in ("so", "pyd"):
        return False
    if body == "abi3":
        return True
    parts = body.split("-")
    if len(parts) < 2 or not all(part.replace("_", "").isalnum() for part in parts[1:]):
        return False
    if parts[0] == "cpython":
        return len(parts) >= 3 and parts[1].removesuffix("t").isdigit()
    return len(parts) == 2 and parts[0].startswith("cp") and parts[0][2:].removesuffix("t").isdigit()


def artifact_owned(artifact: str, allowlist: Sequence[str]) -> bool:
    """Whether a compiled file is an output of building ``allowlist``.

    ``shapes.<tag>.so`` is the module. A one-module group's shared runtime is
    ``shapes__mypyc.<tag>.so`` beside it; a multi-module group's is
    ``<hex>__mypyc.<tag>.so`` at the repository root.
    """
    directory, stem, tail = _stem(artifact)
    if not _extension_tail(tail):
        return False
    if stem.endswith("__mypyc"):
        group = stem.removesuffix("__mypyc")
        if len(allowlist) > 1:
            return not directory and bool(group) and all(c in "0123456789abcdef" for c in group)
        stem = group
        if len(allowlist) != 1:
            return False
    return (f"{directory}/{stem}.py" if directory else f"{stem}.py") in allowlist


def module_artifact(artifact: str, relpath: str) -> bool:
    """Whether ``artifact`` is the compiled form of the module ``relpath``."""
    directory, stem, tail = _stem(artifact)
    return _extension_tail(tail) and f"{directory}/{stem}.py" == relpath


def _mode(environ: Mapping[str, str]) -> str:
    raw = environ.get(ENV_VAR, "").strip().lower() or "auto"
    if raw not in MODES:
        raise AccelGuardError(
            f"{ENV_VAR}={environ.get(ENV_VAR)!r} is not one of {', '.join(MODES)}."
        )
    return raw


def check(
    root: str | None = None,
    *,
    allowlist: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    interpreter: tuple[str, str] | None = None,
    install_finder: bool = True,
) -> None:
    """Raise ``AccelGuardError`` unless imports are safe; otherwise return.

    The keyword arguments exist for tests on synthetic trees. Production calls
    ``check()`` from ``packages/__init__.py``.
    """
    root = default_root() if root is None else root
    allow = tuple(ALLOWLIST if allowlist is None else allowlist)
    mode = _mode(os.environ if environ is None else environ)
    cache_tag, ext_suffix = interpreter or running_interpreter()

    manifest_path = os.path.join(root, MANIFEST_RELPATH)
    has_manifest = os.path.exists(manifest_path)
    # A hand-run mypyc leaves a `build/` at the root; treat it like a manifest
    # so its output is found wherever it landed.
    found = compiled_files(
        root, allow, full=has_manifest or os.path.isdir(os.path.join(root, "build"))
    )

    if mode == "off":
        if found:
            raise AccelGuardError(
                f"{ENV_VAR}=off but compiled files are present: "
                f"{', '.join(found)}. {REMEDY}"
            )
    elif has_manifest or found:
        _check_build(
            root, allow, found, manifest_path, has_manifest, cache_tag, ext_suffix,
            interpreter is None, verify_bytes=mode == "require",
        )
    elif mode == "require":
        raise AccelGuardError(
            f"{ENV_VAR}=require but nothing is built. "
            "Build with `python3 tools/build_mypyc.py build`."
        )

    if install_finder and mode != "auto":
        _install_finder(allow, want_compiled=mode == "require")


def _check_build(
    root: str,
    allow: Sequence[str],
    found: Sequence[str],
    manifest_path: str,
    has_manifest: bool,
    cache_tag: str,
    ext_suffix: str,
    real_interpreter: bool,
    *,
    verify_bytes: bool,
) -> None:
    import json

    if not has_manifest:
        raise AccelGuardError(
            "compiled files exist with no manifest: "
            f"{', '.join(found)}. {REMEDY}"
        )
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as error:
        raise AccelGuardError(f"unreadable manifest ({error}). {REMEDY}") from error
    if not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise AccelGuardError(f"manifest is not {MANIFEST_SCHEMA}. {REMEDY}")

    problems: list[str] = []
    modules = manifest.get("modules")
    artifacts = manifest.get("artifacts")
    modules = modules if isinstance(modules, dict) else {}
    artifacts = artifacts if isinstance(artifacts, dict) else {}

    if (manifest.get("cache_tag"), manifest.get("ext_suffix")) != (cache_tag, ext_suffix):
        problems.append(
            f"built for {manifest.get('cache_tag')} ({manifest.get('ext_suffix')}), "
            f"running {cache_tag} ({ext_suffix})"
        )
    if real_interpreter:
        from importlib.machinery import EXTENSION_SUFFIXES

        suffixes: tuple[str, ...] = tuple(EXTENSION_SUFFIXES)
    else:
        suffixes = (ext_suffix,)
    for artifact in found:
        if "." + artifact.rpartition("/")[2].partition(".")[2] not in suffixes:
            problems.append(f"{artifact} is not loadable by this interpreter ({cache_tag})")
        elif artifact not in artifacts:
            problems.append(
                f"{artifact} is not in the manifest"
                + ("" if artifact_owned(artifact, allow) else " and belongs to no allowlisted module")
            )
    for artifact, record in sorted(artifacts.items()):
        if not artifact_owned(artifact, allow):
            problems.append(f"{artifact} is in the manifest but belongs to no allowlisted module")
        path = os.path.join(root, artifact)
        try:
            size = os.stat(path).st_size
        except FileNotFoundError:
            problems.append(f"{artifact} is in the manifest but missing")
            continue
        if not isinstance(record, dict) or record.get("size") != size:
            problems.append(f"{artifact} changed since the build (size)")
        elif verify_bytes and sha256_file(path) != record.get("sha256"):
            problems.append(f"{artifact} changed since the build (bytes)")

    for relpath in sorted(set(modules) - set(allow)):
        problems.append(f"{relpath} was built but is no longer allowlisted")
    for relpath in allow:
        record = modules.get(relpath)
        if not isinstance(record, dict):
            problems.append(f"{relpath} is allowlisted but not built")
            continue
        try:
            current = sha256_file(os.path.join(root, relpath))
        except FileNotFoundError:
            problems.append(f"{relpath} is built but its source is missing")
            continue
        if current != record.get("source_sha256"):
            problems.append(f"{relpath} source changed since the build")
        if not any(
            module_artifact(artifact, relpath)
            and "." + artifact.rpartition("/")[2].partition(".")[2] in suffixes
            for artifact in artifacts
        ):
            problems.append(f"{relpath} has no compiled file in the manifest")

    if manifest.get("build_inputs_hash") != build_inputs_hash(root, allow, mypy_version()):
        problems.append(
            "build inputs changed since the build (allowlist, mypy version, "
            f"{', '.join(INPUT_FILES)})"
        )
    if problems:
        raise AccelGuardError(
            "stale or foreign mypyc build:\n  - " + "\n  - ".join(problems) + f"\n{REMEDY}"
        )


class _AccelFinder:
    """Meta-path hook asserting how each allowlisted module is about to load."""

    def __init__(self, names: frozenset[str], want_compiled: bool) -> None:
        self.names = names
        self.want_compiled = want_compiled

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        if fullname not in self.names:
            return None
        from importlib.machinery import ExtensionFileLoader, PathFinder

        spec = PathFinder.find_spec(fullname, path, target)
        if spec is None:
            return None
        if isinstance(spec.loader, ExtensionFileLoader) != self.want_compiled:
            raise AccelGuardError(
                f"{fullname} would load "
                f"{'as pure Python' if self.want_compiled else 'from a compiled file'}, "
                f"but {ENV_VAR}={'require' if self.want_compiled else 'off'}. {REMEDY}"
            )
        return spec


def _install_finder(allow: Sequence[str], *, want_compiled: bool) -> None:
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _AccelFinder)]
    sys.meta_path.insert(0, _AccelFinder(frozenset(map(module_name, allow)), want_compiled))
