"""JSON Schema (draft 2020-12) validation, backed by ``jsonschema-rs``.

The one place the engine touches a JSON Schema library. Everything else
compiles a :class:`Validator` or calls :func:`check_schema`.

Validation is strict (Article 9, ADR-0003): an instance that is not plain JSON
data is rejected, not coerced. A tuple is not an array, a non-string object key
is not a key, and NaN or an infinity is not a number. ``jsonschema-rs`` would
otherwise read a tuple as an array, so :meth:`Validator.errors` checks the
instance's shape before validating it. Only the built-in types count: a
subclass of ``str`` or ``float`` is refused too, since the library cannot read
one. Formats are annotations, as in the
draft's default vocabulary, so ``format`` is never asserted.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Final, Iterator, NamedTuple, final

import jsonschema_rs

from packages.kernel import native
from packages.mypyc_compat import mypyc_attr

Path = tuple[str | int, ...]


@final
class SchemaDocumentError(Exception):
    """A schema document is not valid draft 2020-12 JSON Schema."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class InstanceError(NamedTuple):
    """One way an instance fails its schema: where, and why."""

    path: Path
    message: str


_document_check: Final[ContextVar[Callable[[], None] | None]] = ContextVar(
    "schema_document_check", default=None
)


@contextmanager
def observing_schema_checks(before_check: Callable[[], None]) -> Iterator[None]:
    """Observe document check attempts within this scope, including refusals."""
    token = _document_check.set(before_check)
    try:
        yield
    finally:
        _document_check.reset(token)


def check_schema(document: object) -> None:
    """Raise :class:`SchemaDocumentError` unless ``document`` is a valid schema."""
    before_check = _document_check.get()
    if before_check is not None:
        before_check()
    if not isinstance(document, (dict, bool)):
        raise SchemaDocumentError(f"{document!r} is not of type 'object', 'boolean'")
    try:
        jsonschema_rs.meta.validate(document)
        # The metaschema does not assert the regex format; compiling does.
        jsonschema_rs.Draft202012Validator(document, validate_formats=False)
    except jsonschema_rs.ValidationError as exc:
        raise SchemaDocumentError(exc.message) from None
    except (ValueError, jsonschema_rs.ReferencingError) as exc:
        raise SchemaDocumentError(str(exc)) from None


@mypyc_attr(allow_interpreted_subclasses=True)
class Validator:
    """A compiled schema with strict JSON input handling."""

    __slots__ = ("schema", "_compiled")

    def __init__(
        self,
        schema: dict[str, Any] | bool,
        *,
        backend: type[jsonschema_rs.Validator] = jsonschema_rs.Draft202012Validator,
    ) -> None:
        self.schema = schema
        self._compiled = backend(schema, validate_formats=False)

    def errors(self, instance: object) -> list[InstanceError]:
        """Every way ``instance`` fails the schema, ordered by path."""
        malformed = _not_json(instance, ())
        if malformed is not None:
            return [malformed]
        found = [
            InstanceError(tuple(error.instance_path), error.message)
            for error in self._compiled.iter_errors(instance)
        ]
        return sorted(found, key=_path_order)

    def is_valid(self, instance: object) -> bool:
        return _not_json(instance, ()) is None and self._compiled.is_valid(instance)


def _path_order(error: InstanceError) -> list[tuple[int, int, str]]:
    # Array indexes sort numerically, and before object keys at the same depth.
    return [(0, part, "") if isinstance(part, int) else (1, 0, part) for part in error.path]


def _plain_json(value: object) -> bool:
    """Recognize ordinary JSON without allocating a path for every child."""
    kind = type(value)
    if value is None or kind is str or kind is int or kind is bool:
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        for item in value:
            if not _plain_json(item):
                return False
        return True
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str or not _plain_json(item):
                return False
        return True
    # Leave subclasses to the diagnostic walk, including custom iterators.
    return False


# Under ATTESTORY_NATIVE the `canonical` experiment (packages/kernel/native.py)
# can recognize plain JSON in Rust. The switch is read once, at import.
_STRICT_MODE, _STRICT_NATIVE = native.experiment("canonical")


def _not_json(value: object, path: Path) -> InstanceError | None:
    # Each branch calls the Python walks directly from here, so they meet the
    # recursion limit at the same depth as before the seam. Native uses no
    # Python frames, so under ``canonical`` a value that only failed because
    # the caller's stack was nearly exhausted now passes; check mode runs the
    # pure walk too and keeps the original outcome.
    module = _STRICT_NATIVE
    if module is None:
        if _plain_json(value):
            return None
        return _json_fault(value, path)
    if module.plain_json(value):
        # Neither recognizer runs the value's own code, so running both is
        # unobservable; the fault walk, which can, runs at most once.
        if _STRICT_MODE == "check" and not _plain_json(value):
            raise native.NativeParityError(
                "native experiment 'canonical' differs from pure at json_schema._not_json: "
                "native accepted a value pure does not"
            )
        return None
    # Native declined: not plain, or too deep or cyclic for it. The fault walk
    # accepts everything ``_plain_json`` does, so its answer is pure's.
    return _json_fault(value, path)


def _json_fault(value: object, path: Path) -> InstanceError | None:
    """The first place ``value`` is not plain JSON data, or None."""
    if value is None or type(value) is str or isinstance(value, int):
        return None
    if type(value) is float:
        if math.isfinite(value):
            return None
        return InstanceError(path, f"{value!r} is not a JSON number")
    if isinstance(value, list):
        for index, item in enumerate(value):
            found = _json_fault(item, (*path, index))
            if found is not None:
                return found
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                return InstanceError(path, f"{key!r} is not a JSON object key")
            found = _json_fault(item, (*path, key))
            if found is not None:
                return found
        return None
    return InstanceError(path, f"{value!r} is not a JSON value")
