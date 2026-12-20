"""Frozen record types of the fact kernel, kept out of the compiled build.

``packages/kernel/facts.py`` is compiled by mypyc (``packages/accel_guard.py``).
A frozen dataclass whose base is an ABC (here ``Mapping``) cannot be a mypyc
native class: its class creation fails at import, and making it non-native
fails on the ABC's metaclass. These two classes, and the JSON helpers they
share with ``facts.py``, therefore live here and run interpreted. ``facts.py``
re-exports them under their old names.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Generic, NamedTuple, Self, TypeVar, cast


class _Weakrefable:
    """An interpreted base that gives a compiled class a ``__weakref__`` slot.

    A mypyc native class cannot be weakly referenced, and a lattice index is
    (the tests watch one die). Inheriting from a plain interpreted class adds
    the slot, at the cost of a ``__dict__`` per instance.
    """


_Row = TypeVar("_Row")


@dataclass(frozen=True, slots=True, eq=False, init=False)
class _SealedMap(Mapping[str, _Row], Generic[_Row]):
    """An ordered map with no writable alias to its backing store."""

    _rows: Mapping[str, _Row]

    def __init__(self, rows: Mapping[str, _Row]) -> None:
        object.__setattr__(self, "_rows", MappingProxyType(dict(rows)))

    def __getitem__(self, key: str) -> _Row:
        return self._rows[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._rows)

    def __len__(self) -> int:
        return len(self._rows)

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> Self:
        return self


def _freeze_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item) for item in value)
    return value


def _copy_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _copy_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_copy_json(item) for item in value]
    return value


class _LatticeKey(NamedTuple):
    name: str
    entity_kind: str | None
    literals: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, eq=False, init=False)
class FactTypeDeclaration(Mapping[str, Any]):
    """An admitted declaration, with identity keys parsed for lattice reads."""

    _body: Mapping[str, Any]
    type_id: str
    nature: str
    identity_keys: tuple[_LatticeKey, ...]
    supersession_policy: str | None
    supersession_gate: str | None

    def __init__(self, body: Mapping[str, Any]) -> None:
        frozen = _freeze_json(body)
        object.__setattr__(self, "_body", frozen)
        object.__setattr__(self, "type_id", frozen["id"])
        object.__setattr__(self, "nature", frozen["nature"])
        object.__setattr__(self, "identity_keys", tuple(
            _LatticeKey(key["name"], key.get("entity_kind")) if key["kind"] == "entity"
            else _LatticeKey(key["name"], None, key.get("values", ()))
            for key in frozen.get("identity_keys", ())
        ))
        supersession = frozen.get("supersession", {})
        object.__setattr__(self, "supersession_policy", supersession.get("policy"))
        object.__setattr__(self, "supersession_gate", supersession.get("gate", {}).get("fact_type"))

    def __getitem__(self, key: str) -> Any:
        return self._body[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._body)

    def __len__(self) -> int:
        return len(self._body)

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> Self:
        return self

    def value_schema_json(self) -> dict[str, Any]:
        return cast(dict[str, Any], _copy_json(self._body["value_schema"]))

    def to_json(self) -> dict[str, Any]:
        return cast(dict[str, Any], _copy_json(self._body))
