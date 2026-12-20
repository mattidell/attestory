"""Opt-in seam for the Stage 7C native lab (``lab/native/``).

Nothing here runs unless ``ATTESTORY_NATIVE`` is set. Unset, empty, ``0`` or
``off``, no experiment is on and the extension module is never imported, so
plain Python runs exactly as it does without the lab.

The switch takes one value:

- ``1``: every experiment the build registers runs natively;
- ``check``: every experiment the build registers runs native and pure side
  by side, returns the pure outcome and raises on the first difference;
- ``<experiment>`` or ``<experiment>-check`` (one per name in
  ``EXPERIMENTS``): only that experiment, natively or side by side. Naming an
  experiment the build does not register is an error, so a typo or a stale
  checkout cannot silently run pure.

Any value but off loads the module, and the module is reached only through
``load``, which recomputes the build-input hash from the checkout and refuses
a build whose baked-in ``BUILD_HASH`` differs. ``lab/native/build.rs`` holds
the other half of the scheme; the two must stay identical.

Failures raise ``NativeGuardError``, a ``RuntimeError`` so no ``except
ImportError`` can swallow it. A side-by-side difference raises
``NativeParityError``.
"""

from __future__ import annotations

import hashlib
import importlib
import math
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Final, Literal, TypeVar

ENV_VAR: Final = "ATTESTORY_NATIVE"
MODULE_NAME: Final = "attestory_native"
EXPERIMENTS: Final = ("canonical", "vm")

HASH_DOMAIN: Final = b"attestory-native-build-inputs.v1\0"
FIXED_INPUTS: Final = ("Cargo.toml", "Cargo.lock", "build.rs", "pyproject.toml")
SOURCE_DIR: Final = "src"

CRATE_DIR: Final = Path(__file__).resolve().parents[2] / "lab" / "native"

REMEDY: Final = (
    "Rebuild with `maturin develop --release -m lab/native/Cargo.toml` in the "
    "lab virtualenv (lab/native/README.md), or unset ATTESTORY_NATIVE."
)

Mode = Literal["off", "native", "check"]
T = TypeVar("T")

_OFF_VALUES: Final = frozenset({"", "0", "off"})


class NativeGuardError(RuntimeError):
    """The native build is missing or stale, or the switch is invalid."""


class NativeParityError(RuntimeError):
    """Native and pure outcomes differ under a ``check`` switch value."""


def switch_values() -> tuple[str, ...]:
    """Every value ``ATTESTORY_NATIVE`` accepts that turns something on."""
    return ("1", "check", *(v for name in EXPERIMENTS for v in (name, f"{name}-check")))


def parse_switch(value: str | None) -> tuple[dict[str, Mode], str | None]:
    """The mode of each experiment, and the experiment the value names, if any."""
    if value is None or value in _OFF_VALUES:
        return dict.fromkeys(EXPERIMENTS, "off"), None
    if value == "1":
        return dict.fromkeys(EXPERIMENTS, "native"), None
    if value == "check":
        return dict.fromkeys(EXPERIMENTS, "check"), None
    for name in EXPERIMENTS:
        if value in (name, f"{name}-check"):
            modes: dict[str, Mode] = dict.fromkeys(EXPERIMENTS, "off")
            modes[name] = "native" if value == name else "check"
            return modes, name
    allowed = ", ".join(("off", *switch_values()))
    raise NativeGuardError(f"{ENV_VAR}={value!r} is not a known value; expected one of: {allowed}.")


def build_inputs(crate: Path) -> list[str]:
    """The crate-relative paths ``build.rs`` hashes, in hashing order."""
    found = list(FIXED_INPUTS)

    def collect(directory: Path, prefix: str) -> None:
        for entry in os.scandir(directory):
            try:
                entry.name.encode()
            except UnicodeEncodeError:
                raise NativeGuardError(
                    f"a native lab build input under {prefix}/ has a name that is not UTF-8, "
                    "which build.rs refuses."
                ) from None
            relpath = f"{prefix}/{entry.name}"
            if entry.is_dir():
                collect(Path(entry.path), relpath)
            elif entry.is_file():
                found.append(relpath)

    collect(crate / SOURCE_DIR, SOURCE_DIR)
    return sorted(found, key=lambda relpath: relpath.encode())


def build_inputs_hash(crate: Path) -> str:
    """SHA-256 over every build input, exactly as ``lab/native/build.rs`` computes it."""
    digest = hashlib.sha256(HASH_DOMAIN)
    try:
        for relpath in build_inputs(crate):
            data = (crate / relpath).read_bytes()
            digest.update(relpath.encode())
            digest.update(b"\0")
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
    except OSError as error:
        raise NativeGuardError(f"cannot read the native lab's build inputs under {crate}: {error}") from error
    return digest.hexdigest()


def verify(module: object, crate: Path) -> tuple[str, ...]:
    """Refuse a build that is not from this checkout; return its experiments."""
    baked = getattr(module, "BUILD_HASH", None)
    if not isinstance(baked, str):
        raise NativeGuardError(f"{MODULE_NAME} carries no BUILD_HASH, so its freshness cannot be checked. {REMEDY}")
    current = build_inputs_hash(crate)
    if baked != current:
        raise NativeGuardError(
            f"{MODULE_NAME} is stale: it was built from inputs hashing {baked[:12]}, "
            f"but lab/native now hashes {current[:12]}. {REMEDY}"
        )
    registered = getattr(module, "EXPERIMENTS", None)
    if not isinstance(registered, tuple) or not all(name in EXPERIMENTS for name in registered):
        raise NativeGuardError(f"{MODULE_NAME} registers unknown experiments {registered!r}; known: {EXPERIMENTS}.")
    return registered


def load(
    *,
    importer: Callable[[str], ModuleType] = importlib.import_module,
    crate: Path = CRATE_DIR,
) -> ModuleType:
    """Import the extension and refuse it unless it was built from ``crate``."""
    try:
        module = importer(MODULE_NAME)
    except ImportError as error:
        raise NativeGuardError(f"{ENV_VAR} is set but {MODULE_NAME} is not built here. {REMEDY}") from error
    verify(module, crate)
    return module


_loaded: ModuleType | None = None


def _load_once() -> ModuleType:
    global _loaded
    if _loaded is None:
        _loaded = load()
    return _loaded


def experiment(
    name: str,
    *,
    environ: Mapping[str, str] | None = None,
    loader: Callable[[], ModuleType] = _load_once,
) -> tuple[Mode, ModuleType | None]:
    """The effective mode of ``name`` and, unless off, the verified module.

    Under ``1`` or ``check`` an experiment the build does not register is
    off: the build matches this checkout, so the checkout has no such
    experiment. Under a value that names it, that is an error.
    """
    if name not in EXPERIMENTS:
        raise NativeGuardError(f"unknown native experiment {name!r}; known: {EXPERIMENTS}.")
    value = (os.environ if environ is None else environ).get(ENV_VAR)
    modes, named = parse_switch(value)
    mode = modes[name]
    if mode == "off":
        return "off", None
    module = loader()
    if name not in getattr(module, "EXPERIMENTS", ()):
        if named == name:
            raise NativeGuardError(f"{ENV_VAR}={value!r} names {name!r}, but this build does not register it.")
        return "off", None
    return mode, module


def require(name: str, *, loader: Callable[[], ModuleType] = _load_once) -> ModuleType:
    """The verified module, which must register ``name``.

    For a caller with its own switch (``ATTESTORY_EVAL=native`` for ``vm``):
    it asked for the experiment, so a build without it is an error.
    """
    if name not in EXPERIMENTS:
        raise NativeGuardError(f"unknown native experiment {name!r}; known: {EXPERIMENTS}.")
    module = loader()
    if name not in getattr(module, "EXPERIMENTS", ()):
        raise NativeGuardError(f"{MODULE_NAME} does not register {name!r}. {REMEDY}")
    return module


def dispatch(
    name: str,
    where: str,
    pure: Callable[[], T],
    native: Callable[[ModuleType], T],
    *,
    environ: Mapping[str, str] | None = None,
    loader: Callable[[], ModuleType] = _load_once,
) -> T:
    """Run ``pure``, ``native``, or both, as the switch says for ``name``.

    ``where`` names the call site for a parity failure. Side by side, the pure
    outcome (its value or its exception) is what the caller gets.
    """
    mode, module = experiment(name, environ=environ, loader=loader)
    if module is None:
        return pure()
    if mode == "native":
        return native(module)
    pure_outcome = _outcome(pure)
    native_outcome = _outcome(lambda: native(module))
    difference = _first_difference(pure_outcome, native_outcome)
    if difference is not None:
        raise NativeParityError(
            f"native experiment {name!r} differs from pure at {where}: pure {_kind(pure_outcome)}, "
            f"native {_kind(native_outcome)}; first difference at {difference}"
        )
    if isinstance(pure_outcome, _Raised):
        raise pure_outcome.error
    return pure_outcome


class _Raised:
    __slots__ = ("error",)

    def __init__(self, error: Exception) -> None:
        self.error = error


def _outcome(call: Callable[[], T]) -> T | _Raised:
    try:
        return call()
    except Exception as error:
        return _Raised(error)


def _first_difference(left: object, right: object, path: str = "") -> str | None:
    """Where ``left`` and ``right`` first differ, or ``None`` if they are the same.

    Same means equal and of the same exact type all the way down, so ``1``,
    ``1.0`` and ``True`` differ, as do ``0.0`` and ``-0.0``. Two exceptions are
    the same when their types, ``args`` and instance attributes are. The
    answer names a position and types only, never a value, so a parity failure
    cannot copy a record into a log.
    """
    if isinstance(left, _Raised) or isinstance(right, _Raised):
        if not (isinstance(left, _Raised) and isinstance(right, _Raised)):
            return f"{path or 'outcome'}: {_kind(left)} against {_kind(right)}"
        if type(left.error) is not type(right.error):
            return f"{path or 'outcome'}: {_kind(left)} against {_kind(right)}"
        return _first_difference(_error_state(left.error), _error_state(right.error), f"{path}<raised>")
    here = path or "value"
    if type(left) is not type(right):
        return f"{here}: {type(left).__name__} against {type(right).__name__}"
    if isinstance(left, (list, tuple)):
        assert isinstance(right, (list, tuple))
        if len(left) != len(right):
            return f"{here}: length {len(left)} against {len(right)}"
        for index, (a, b) in enumerate(zip(left, right)):
            found = _first_difference(a, b, f"{path}[{index}]")
            if found is not None:
                return found
        return None
    if isinstance(left, dict):
        assert isinstance(right, dict)
        if len(left) != len(right):
            return f"{here}: {len(left)} keys against {len(right)}"
        for index, ((key_a, value_a), (key_b, value_b)) in enumerate(zip(left.items(), right.items())):
            found = _first_difference(key_a, key_b, f"{path}<key {index}>")
            if found is None:
                found = _first_difference(value_a, value_b, f"{path}<value {index}>")
            if found is not None:
                return found
        return None
    if isinstance(left, (set, frozenset)):
        assert isinstance(right, (set, frozenset))
        unmatched = list(right)
        for item in left:
            match = next((i for i, other in enumerate(unmatched) if _first_difference(item, other) is None), None)
            if match is None:
                return f"{here}: set members differ"
            del unmatched[match]
        return None if not unmatched else f"{here}: set members differ"
    if isinstance(left, float):
        assert isinstance(right, float)
        if math.isnan(left) or math.isnan(right):
            same = math.isnan(left) and math.isnan(right)
        else:
            same = left == right and math.copysign(1.0, left) == math.copysign(1.0, right)
        return None if same else f"{here}: float values differ"
    try:
        same = bool(left == right)
    except Exception:
        same = False
    return None if same else f"{here}: {type(left).__name__} values differ"


def _error_state(error: Exception) -> tuple[tuple[object, ...], dict[str, object]]:
    return error.args, dict(getattr(error, "__dict__", {}))


def _kind(outcome: object) -> str:
    if isinstance(outcome, _Raised):
        return f"raised {type(outcome.error).__name__}"
    return f"returned {type(outcome).__name__}"
