"""Fact types, entities, and the derived fact lattice.

Fact types arrive by bundle adoption; entities arrive by introduction
acts. Facts themselves are never stored: the lattice is a deterministic
projection over adopted fact types and current entities (Ontology §2 —
some facts arrive with the territory, others are individuated into
existence when the citizens they're keyed on appear). Because the
lattice is derived, there is no second store to fall out of sync
(Article 5), and displacement of a keyed-on citizen displaces its facts
by recomputation, not by write fan-out (Article 7).
"""

from __future__ import annotations

import itertools
import json
import threading
from bisect import bisect_left, insort
from collections import OrderedDict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields
from importlib.metadata import version
from types import MappingProxyType
from typing import Any, Generic, NamedTuple, Self, TypeVar, cast

from packages.kernel import json_schema

from packages.kernel.schema_registry import SchemaRegistry

BUNDLE_SCHEMA = "bundle.v1"
FACT_TYPE_SCHEMA = "fact-type.v1"
ENTITY_SCHEMA = "entity.v1"


class FactModelError(Exception):
    """An act's content is semantically inadmissible for the workspace."""


@dataclass(frozen=True, slots=True)
class Fact:
    """A particular question as it applies to this workspace.

    Identity is the fact type plus its key bindings; the id is a
    canonical rendering of that identity, stable across projections.
    """

    fact_id: str
    fact_type_id: str
    nature: str
    keys: tuple[tuple[str, str], ...]
    individuated_by: tuple[str, ...]

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> Self:
        return self


class LatticeObserver:
    """Optional observation of completed lattice work in the caller's scope."""

    def on_public_read(
        self, state: KernelState, lattice: Mapping[str, Fact], *, include_displaced: bool
    ) -> None:
        """See the exact dictionary returned by ``facts_of``, including memo hits."""

    def on_full_build(self, state: KernelState, *, include_displaced: bool) -> None:
        """See a completed independent full projection."""

    def on_metadata_rebuild(
        self, state: KernelState, *, include_displaced: bool, declarations: bool, entities: bool
    ) -> None:
        """See which ordered metadata inputs were rebuilt on a source-pair miss."""

    def on_delta_facts(self, count: int, *, include_displaced: bool) -> None:
        """See each delta update's construction count, including zero and overwritten ids."""


_LATTICE_OBSERVER: ContextVar[LatticeObserver | None] = ContextVar("lattice_observer", default=None)
_Observer = TypeVar("_Observer", bound=LatticeObserver)


@contextmanager
def observing_lattices(observer: _Observer) -> Iterator[_Observer]:
    """Install an observer for this scope and restore the previous one on exit."""
    token = _LATTICE_OBSERVER.set(observer)
    try:
        yield observer
    finally:
        _LATTICE_OBSERVER.reset(token)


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


def _matches_json(frozen: Any, raw: Any) -> bool:
    """Test readoption without losing object order or scalar distinctions."""
    if isinstance(frozen, Mapping):
        return isinstance(raw, Mapping) and len(frozen) == len(raw) and all(
            key == other and _matches_json(value, raw_value)
            for (key, value), (other, raw_value) in zip(frozen.items(), raw.items())
        )
    if isinstance(frozen, tuple):
        return isinstance(raw, list) and len(frozen) == len(raw) and all(
            _matches_json(value, raw_value) for value, raw_value in zip(frozen, raw)
        )
    if type(frozen) is not type(raw):
        return False
    return bool(repr(frozen) == repr(raw) if isinstance(frozen, float) else frozen == raw)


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


@dataclass(frozen=True, slots=True, init=False)
class EntityLifecycle:
    """Derived lifecycle for one entity citizen."""

    entity: Mapping[str, Any]
    status: str
    successor_id: str | None
    kind: str = field(init=False, repr=False, compare=False)

    def __init__(
        self, entity: Mapping[str, Any], status: str, successor_id: str | None = None
    ) -> None:
        if not isinstance(entity, _SealedMap):
            entity = _SealedMap({key: _freeze_json(value) for key, value in entity.items()})
        object.__setattr__(self, "entity", entity)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "successor_id", successor_id)
        object.__setattr__(self, "kind", entity["kind"])

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> Self:
        return self

    def entity_json(self) -> dict[str, Any]:
        return cast(dict[str, Any], _copy_json(self.entity))


class _HistoricalLatticeSlot:
    # Keep the memo out of dataclass fields, including asdict and pickle.
    __slots__ = ("_historical",)
    _historical: _HistoricalSnapshot | dict[str, Fact] | None


@dataclass(frozen=True, slots=True, init=False)
class KernelState(_HistoricalLatticeSlot):
    """The fold state of a workspace projection (grows by track)."""

    fact_types: Mapping[str, FactTypeDeclaration]
    entities: Mapping[str, EntityLifecycle]
    # Type ids retired by an adopted migration artifact. A later bundle
    # adoption that still lists one of these ids does not re-admit it.
    retired_fact_type_ids: frozenset[str]
    # (fact_type_id, migration_artifact_id) for each retirement.
    retired_by: tuple[tuple[str, str], ...]
    adopted_migrations: tuple[dict[str, Any], ...]

    def __init__(
        self,
        fact_types: Mapping[str, Mapping[str, Any]] | None = None,
        entities: Mapping[str, EntityLifecycle] | None = None,
        retired_fact_type_ids: frozenset[str] = frozenset(),
        retired_by: tuple[tuple[str, str], ...] = (),
        adopted_migrations: tuple[dict[str, Any], ...] = (),
    ) -> None:
        if not isinstance(fact_types, _SealedMap):
            fact_types = _SealedMap({
                key: row if isinstance(row, FactTypeDeclaration) else FactTypeDeclaration(row)
                for key, row in (fact_types or {}).items()
            })
        if not isinstance(entities, _SealedMap):
            entities = _SealedMap(entities if entities is not None else {})
        object.__setattr__(self, "fact_types", fact_types)
        object.__setattr__(self, "entities", entities)
        object.__setattr__(self, "retired_fact_type_ids", retired_fact_type_ids)
        object.__setattr__(self, "retired_by", retired_by)
        object.__setattr__(self, "adopted_migrations", adopted_migrations)
        object.__setattr__(self, "_historical", None)

    def __setstate__(self, state: list[Any]) -> None:
        # Keep the dataclass copy/pickle format and start with an empty memo.
        for field, value in zip(fields(self), state):
            object.__setattr__(self, field.name, value)
        object.__setattr__(self, "_historical", None)

    def with_entities(self, entities: Mapping[str, EntityLifecycle]) -> KernelState:
        return KernelState(
            self.fact_types, entities, self.retired_fact_type_ids,
            self.retired_by, self.adopted_migrations,
        )

    def _with_fact_types(
        self, fact_types: Mapping[str, FactTypeDeclaration] | None,
    ) -> KernelState:
        return KernelState(
            self.fact_types if fact_types is None else fact_types, self.entities,
            self.retired_fact_type_ids, self.retired_by, self.adopted_migrations,
        )


def initial_state() -> KernelState:
    return KernelState()


# Successful value_schema checks only. The key is the canonical document, the
# jsonschema-rs version, and the draft this function actually calls. An invalid
# schema is never stored, so the next fold checks it again and raises.
_VALUE_SCHEMA_DRAFT = "Draft202012"
_JSONSCHEMA_VERSION = version("jsonschema-rs")
_VALUE_SCHEMA_CHECKS: OrderedDict[tuple[str, str, str], None] = OrderedDict()
_VALUE_SCHEMA_CHECKS_MAX = 4096


def _is_strict_json(value: object) -> bool:
    """True when ``value`` is exactly a JSON tree: dicts with string keys,
    lists, and JSON scalars. ``json.dumps`` writes a tuple like a list, but
    ``check_schema`` can accept one and reject the other, so a tree that is
    not strict JSON has no faithful text key."""
    if value is None or isinstance(value, (bool, str)):
        return True
    if isinstance(value, (int, float)):
        return type(value) in (int, float)
    if type(value) is list:
        return all(_is_strict_json(item) for item in value)
    if type(value) is dict:
        return all(
            type(key) is str and _is_strict_json(item) for key, item in value.items()
        )
    return False


def _value_schema_key(value_schema: object) -> tuple[str, str, str] | None:
    if not _is_strict_json(value_schema):
        return None
    try:
        canonical = json.dumps(
            value_schema,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None
    return (canonical, _JSONSCHEMA_VERSION, _VALUE_SCHEMA_DRAFT)


def _check_value_schema(fact_type: dict[str, Any]) -> None:
    value_schema = fact_type["value_schema"]
    key = _value_schema_key(value_schema)
    if key is not None and key in _VALUE_SCHEMA_CHECKS:
        _VALUE_SCHEMA_CHECKS.move_to_end(key)
        return
    try:
        json_schema.check_schema(value_schema)
    except json_schema.SchemaDocumentError as exc:
        raise FactModelError(
            f"fact type {fact_type['id']}: value_schema is not valid JSON Schema: "
            f"{exc.message}"
        ) from exc
    if key is not None:
        _VALUE_SCHEMA_CHECKS[key] = None
        if len(_VALUE_SCHEMA_CHECKS) > _VALUE_SCHEMA_CHECKS_MAX:
            _VALUE_SCHEMA_CHECKS.popitem(last=False)


def _validate_fact_type(fact_type: dict[str, Any], registry: SchemaRegistry) -> None:
    registry.validate_declared(fact_type)
    names = [key["name"] for key in fact_type["identity_keys"]]
    if len(names) != len(set(names)):
        raise FactModelError(
            f"fact type {fact_type['id']}: duplicate identity key names"
        )
    _check_value_schema(fact_type)


def apply_bundle_adoption(
    state: KernelState, payload: dict[str, Any], registry: SchemaRegistry
) -> KernelState:
    bundle = payload["bundle"]
    registry.validate_declared(bundle)
    changed: dict[str, FactTypeDeclaration] | None = None
    seen: set[str] = set()
    for fact_type in bundle["fact_types"]:
        _validate_fact_type(fact_type, registry)
        type_id = fact_type["id"]
        if type_id in seen:
            raise FactModelError(
                f"bundle {bundle['id']}: duplicate fact type {type_id}"
            )
        seen.add(type_id)
        if type_id in state.retired_fact_type_ids:
            # Retired by an adopted migration artifact. The bundle may
            # still list the id (a shared vocabulary that also carries
            # types this migration does not name); re-admission would
            # undo the supersession root.
            continue
        previous = state.fact_types.get(type_id)
        if previous is not None and _matches_json(previous, fact_type):
            continue
        # Re-adoption under a revised bundle supersedes the fact type;
        # the earlier declaration remains in the act history.
        if changed is None:
            changed = dict(state.fact_types)
        changed[type_id] = FactTypeDeclaration(fact_type)
    return state._with_fact_types(changed)


def apply_entity_introduced(
    state: KernelState, payload: dict[str, Any], registry: SchemaRegistry
) -> KernelState:
    entity = payload["entity"]
    registry.validate(ENTITY_SCHEMA, entity)
    if entity["id"] in state.entities:
        raise FactModelError(f"entity already exists: {entity['id']}")
    entities = dict(state.entities)
    entities[entity["id"]] = EntityLifecycle(entity=entity, status="current")
    return state.with_entities(entities)


def apply_entity_superseded(
    state: KernelState, payload: dict[str, Any], registry: SchemaRegistry
) -> KernelState:
    """Succession: the questions an entity brought leave current state with it.

    The facts individuated on the superseded entity — and the findings
    answering them — are displaced by recomputation (the lattice projects
    from current entities; currency walks the individuation edge). No
    finding is rewritten; history keeps everything.
    """
    entity_id = payload["entity_id"]
    entities = dict(state.entities)
    existing = entities.get(entity_id)
    if existing is None:
        raise FactModelError(f"unknown entity: {entity_id}")
    if existing.status != "current":
        raise FactModelError(f"entity is not current: {entity_id}")

    replacement = payload.get("replacement")
    successor_id: str | None = None
    if replacement is not None:
        registry.validate(ENTITY_SCHEMA, replacement)
        successor_id = replacement["id"]
        if successor_id == entity_id:
            raise FactModelError("replacement entity must have a new id")
        if successor_id in entities:
            raise FactModelError(f"entity already exists: {successor_id}")
        entities[successor_id] = EntityLifecycle(entity=replacement, status="current")

    entities[entity_id] = EntityLifecycle(
        entity=existing.entity,
        status="superseded",
        successor_id=successor_id,
    )
    return state.with_entities(entities)


def apply_migration_adoption(
    state: KernelState, payload: dict[str, Any], registry: SchemaRegistry
) -> KernelState:
    """Take up a migration artifact as a direct supersession root.

    The named predecessor types leave current ``fact_types`` and are
    recorded as retired. Successor types must already be current —
    ordinary bundle adoption admits them; this act does not copy type
    bodies. Findings of the retired types become supersession roots in
    currency; this function does not walk edges and does not touch
    ``Fact.individuated_by``.
    """
    migration = payload["migration"]
    registry.validate_declared(migration)
    migration_id = migration["id"]
    if any(existing["id"] == migration_id for existing in state.adopted_migrations):
        raise FactModelError(f"migration already adopted: {migration_id}")
    pairs = migration["pairs"]
    predecessors = [pair["predecessor"] for pair in pairs]
    successors = [pair["successor"] for pair in pairs]
    if len(predecessors) != len(set(predecessors)):
        raise FactModelError(
            f"migration {migration_id}: predecessor list names an id more than once"
        )
    if len(successors) != len(set(successors)):
        raise FactModelError(
            f"migration {migration_id}: successor list names an id more than once"
        )
    overlap = set(predecessors) & set(successors)
    if overlap:
        raise FactModelError(
            f"migration {migration_id}: predecessor and successor sets overlap: "
            f"{sorted(overlap)}"
        )
    for successor_id in successors:
        if successor_id in state.retired_fact_type_ids:
            raise FactModelError(
                f"migration {migration_id}: successor type is retired: {successor_id}"
            )
        if successor_id not in state.fact_types:
            raise FactModelError(
                f"migration {migration_id}: successor type is not current: {successor_id}"
            )
    for predecessor_id in predecessors:
        if predecessor_id in state.retired_fact_type_ids:
            raise FactModelError(
                f"migration {migration_id}: predecessor type is already retired: "
                f"{predecessor_id}"
            )
    fact_types = state.fact_types
    if any(predecessor_id in fact_types for predecessor_id in predecessors):
        fact_types = {type_id: row for type_id, row in fact_types.items()
                      if type_id not in predecessors}
    return KernelState(
        fact_types=fact_types,
        entities=state.entities,
        retired_fact_type_ids=state.retired_fact_type_ids | frozenset(predecessors),
        retired_by=state.retired_by
        + tuple((predecessor_id, migration_id) for predecessor_id in predecessors),
        adopted_migrations=state.adopted_migrations + (migration,),
    )


def superseded_entity_ids(state: KernelState) -> frozenset[str]:
    return frozenset(
        entity_id
        for entity_id, lifecycle in state.entities.items()
        if lifecycle.status != "current"
    )


def _fact_id(fact_type_id: str, keys: tuple[tuple[str, str], ...]) -> str:
    bound = ",".join(f"{name}={value}" for name, value in keys)
    return f"{fact_type_id}|{bound}"


def fact_id_for(fact_type_id: str, keys: tuple[tuple[str, str], ...]) -> str:
    """Public composer for a fact id from a fact type and ordered key bindings.

    Exposed so callers outside this module (e.g. the ``closed-on-attestation``
    supersession-policy predicate in ``findings.py``) can project an
    already-answered fact's own key bindings onto another fact type's
    identity-key names without duplicating the id-rendering rule.
    """
    return _fact_id(fact_type_id, keys)


def _project_fact_lattice(
    state: KernelState, *, include_displaced: bool = False
) -> dict[str, Fact]:
    """Build one fact lattice from ``state``. No reuse."""
    lattice: dict[str, Fact] = {}
    entities_by_kind: dict[str, list[str]] = {}
    for entity_id, lifecycle in sorted(state.entities.items()):
        if include_displaced or lifecycle.status == "current":
            entities_by_kind.setdefault(lifecycle.kind, []).append(entity_id)
    for fact_type in state.fact_types.values():
        per_key_bindings: list[list[tuple[str, str, str | None]]] = []
        for key in fact_type.identity_keys:
            bindings: list[tuple[str, str, str | None]] = []
            if key.entity_kind is not None:
                for entity_id in entities_by_kind.get(key.entity_kind, ()):
                    bindings.append((key.name, entity_id, entity_id))
            else:
                for value in key.literals:
                    bindings.append((key.name, value, None))
            per_key_bindings.append(bindings)
        for combination in itertools.product(*per_key_bindings):
            keys = tuple((name, value) for name, value, _ in combination)
            individuated_by = tuple(
                entity_id for _, _, entity_id in combination if entity_id is not None
            )
            fact_id = _fact_id(fact_type.type_id, keys)
            lattice[fact_id] = Fact(
                fact_id=fact_id,
                fact_type_id=fact_type.type_id,
                nature=fact_type.nature,
                keys=keys,
                individuated_by=individuated_by,
            )
    observer = _LATTICE_OBSERVER.get()
    if observer is not None:
        observer.on_full_build(state, include_displaced=include_displaced)
    return lattice


class _LatticeDeclaration(NamedTuple):
    map_id: str
    type_id: str
    nature: str
    keys: tuple[_LatticeKey, ...]


_DeclarationRows = tuple[_LatticeDeclaration, ...]
_EntityRows = tuple[tuple[str, str], ...]
_LatticeMetadata = tuple[_DeclarationRows, _EntityRows]
_Coordinate = str | int
_Position = tuple[_Coordinate, ...]
_Axes = tuple[tuple[_Coordinate, ...], ...]


@dataclass(slots=True)
class _LatticeDeclarations:
    """One exact declaration map and its ordered rows, shared across modes."""

    source: tuple[Mapping[str, FactTypeDeclaration], _DeclarationRows] | None = None


class _LatticeProduct:
    """Combination records for one declaration, including overwritten ids.

    Each axis has only string entity ids or only integer literal positions;
    positions within one product therefore have a total lexicographic order.
    First position owns insertion order; last position owns the winning Fact.
    """

    def __init__(self, declaration: _LatticeDeclaration, axes: _Axes) -> None:
        self.declaration = declaration
        self.axes = axes
        self.by_combination: dict[_Position, str] = {}
        self.by_id: dict[str, tuple[list[_Position], dict[_Position, Fact]]] = {}
        for combination in itertools.product(*axes):
            self._add(combination)

    def _add(self, combination: _Position) -> None:
        keys: list[tuple[str, str]] = []
        owners: list[str] = []
        for key, token in zip(self.declaration.keys, combination):
            if key.entity_kind is not None:
                assert isinstance(token, str)
                keys.append((key.name, token))
                owners.append(token)
            else:
                assert isinstance(token, int)
                keys.append((key.name, key.literals[token]))
        bindings = tuple(keys)
        fact_id = _fact_id(self.declaration.type_id, bindings)
        fact = Fact(fact_id, self.declaration.type_id, self.declaration.nature,
                    bindings, tuple(owners))
        positions, rows = self.by_id.setdefault(fact_id, ([], {}))
        insort(positions, combination)
        rows[combination] = fact
        self.by_combination[combination] = fact_id

    def _remove(self, combination: _Position) -> None:
        fact_id = self.by_combination.pop(combination)
        positions, rows = self.by_id[fact_id]
        positions.pop(bisect_left(positions, combination))
        del rows[combination]
        if not positions:
            del self.by_id[fact_id]

    def update_axes(self, axes: _Axes, *, count_additions: bool) -> int:
        removed = [set(old)-set(new) for old, new in zip(self.axes, axes)]
        added = [set(new)-set(old) for old, new in zip(self.axes, axes)]
        # First changed axis owns a combination, so multi-axis changes produce
        # disjoint slices even when several keys use the same entity kind.
        for axis, values in enumerate(removed):
            if values:
                slices = [tuple(v for v in old if v not in removed[i]) if i < axis
                          else tuple(v for v in old if v in values) if i == axis else old
                          for i, old in enumerate(self.axes)]
                for combination in itertools.product(*slices):
                    self._remove(combination)
        retained = len(self.by_combination) if count_additions else 0
        for axis, values in enumerate(added):
            if values:
                slices = [tuple(v for v in new if v not in added[i]) if i < axis
                          else tuple(v for v in new if v in values) if i == axis else new
                          for i, new in enumerate(axes)]
                for combination in itertools.product(*slices):
                    self._add(combination)
        self.axes = axes
        return len(self.by_combination) - retained if count_additions else 0

    def get(self, fact_id: str) -> Fact | None:
        found = self.by_id.get(fact_id)
        return None if found is None else found[1][found[0][-1]]

    def ordered(self) -> Iterator[tuple[str, Fact]]:
        for fact_id, (positions, rows) in sorted(self.by_id.items(), key=lambda item: item[1][0][0]):
            yield fact_id, rows[positions[-1]]


class _LatticeIndex:
    """Projection-local delta construction; never owns a public dictionary."""

    def __init__(
        self, include_displaced: bool = False, *, declarations: _LatticeDeclarations | None = None
    ) -> None:
        self.include_displaced = include_displaced
        self._declarations = declarations if declarations is not None else _LatticeDeclarations()
        self.metadata: _LatticeMetadata | None = None
        # A pending historical snapshot can change the active metadata
        # without changing the last pair of maps read by view().
        self._source: tuple[
            Mapping[str, FactTypeDeclaration], Mapping[str, EntityLifecycle], _LatticeMetadata
        ] | None = None
        self.parts: dict[str, _LatticeProduct] = {}
        self.by_type_id: dict[str, list[_LatticeProduct]] = {}
        self.generation = 0

    def view(self, state: KernelState) -> _LatticeView:
        source = self._source
        if source is None or source[0] is not state.fact_types or source[1] is not state.entities:
            declared = self._declarations.source
            rebuilt_declarations = False
            if declared is None or declared[0] is not state.fact_types:
                declared = (state.fact_types, tuple(
                    _LatticeDeclaration(map_id, ft.type_id, ft.nature, ft.identity_keys)
                    for map_id, ft in state.fact_types.items()
                ))
                self._declarations.source = declared
                rebuilt_declarations = True
            rebuilt_entities = True
            if source is None or source[1] is not state.entities:
                entities = tuple(sorted(
                    (entity_id, lifecycle.kind)
                    for entity_id, lifecycle in state.entities.items()
                    if self.include_displaced or lifecycle.status == "current"
                ))
            else:
                entities = source[2][1]
                rebuilt_entities = False
            source = (state.fact_types, state.entities, (declared[1], entities))
            self._source = source
            observer = _LATTICE_OBSERVER.get()
            if observer is not None and (rebuilt_declarations or rebuilt_entities):
                observer.on_metadata_rebuild(
                    state, include_displaced=self.include_displaced,
                    declarations=rebuilt_declarations, entities=rebuilt_entities,
                )
        return self.view_metadata(source[2])

    def view_metadata(self, metadata: _LatticeMetadata) -> _LatticeView:
        if metadata is not self.metadata:
            if metadata == self.metadata:
                self.metadata = metadata
            else:
                self.update(metadata)
        return _LatticeView(self, self.generation, metadata)

    def update(self, metadata: _LatticeMetadata) -> None:
        declarations, entities = metadata
        observer = _LATTICE_OBSERVER.get()
        facts_built = 0
        by_kind: dict[str, list[str]] = {}
        for entity_id, kind in entities:
            by_kind.setdefault(kind, []).append(entity_id)
        parts: dict[str, _LatticeProduct] = {}
        for declaration in declarations:
            axes: _Axes = tuple(
                tuple(by_kind.get(key.entity_kind, ())) if key.entity_kind is not None
                else tuple(range(len(key.literals))) for key in declaration.keys
            )
            prior = self.parts.get(declaration.map_id)
            if prior is None or prior.declaration != declaration:
                prior = _LatticeProduct(declaration, axes)
                if observer is not None:
                    facts_built += len(prior.by_combination)
            elif prior.axes != axes:
                facts_built += prior.update_axes(axes, count_additions=observer is not None)
            parts[declaration.map_id] = prior
        self.parts = parts
        self.by_type_id = {}
        for part in parts.values():
            self.by_type_id.setdefault(part.declaration.type_id, []).append(part)
        self.metadata = metadata
        self.generation += 1
        if observer is not None:
            observer.on_delta_facts(facts_built, include_displaced=self.include_displaced)


class _LatticeView(Mapping[str, Fact]):
    """Private lookup view; materialization is always a fresh ordered dict."""

    def __init__(self, index: _LatticeIndex, generation: int, metadata: _LatticeMetadata) -> None:
        self.index = index
        self.generation = generation
        self.metadata = metadata
        self._snapshot: _LatticeIndex | None = None

    def _index(self) -> _LatticeIndex:
        if self.index.generation == self.generation:
            return self.index
        if self._snapshot is None:
            self._snapshot = _LatticeIndex(self.index.include_displaced)
            self._snapshot.update(self.metadata)
        return self._snapshot

    def __getitem__(self, fact_id: str) -> Fact:
        # Published type-id patterns exclude '|'; entity ids remain opaque.
        parts = self._index().by_type_id.get(fact_id.split("|", 1)[0], ())
        for part in reversed(parts):
            row = part.get(fact_id)
            if row is not None:
                return row
        raise KeyError(fact_id)

    def __iter__(self) -> Iterator[str]:
        return iter(self.materialize())

    def __len__(self) -> int:
        index = self._index()
        # Admitted types have unique ids; tolerate duplicate ids in a directly
        # constructed state without claiming it as an admitted contract.
        if any(len(parts) > 1 for parts in index.by_type_id.values()):
            return len(self.materialize())
        return sum(len(part.by_id) for part in index.parts.values())

    def materialize(self) -> dict[str, Fact]:
        result: dict[str, Fact] = {}
        for part in self._index().parts.values():
            result.update(part.ordered())
        return result


@dataclass(frozen=True)
class _HistoricalSnapshot:
    owner: object
    metadata: _LatticeMetadata
    generation: int


class _ReplayLattices:
    def __init__(self, parent: _ReplayLattices | None) -> None:
        self.owner_thread = threading.get_ident()
        self.identity = object()
        self.parent = parent
        declarations = _LatticeDeclarations()
        self.current = _LatticeIndex(declarations=declarations)
        self.historical = _LatticeIndex(include_displaced=True, declarations=declarations)


class _FullReplay:
    def __init__(self) -> None:
        self.owner_thread = threading.get_ident()
        self.identity = object()


_REPLAY_LATTICES: ContextVar[_ReplayLattices | _FullReplay | None] = ContextVar(
    "replay_lattices", default=None
)


@contextmanager
def _replay_lattices(*, full_rebuild: bool = False) -> Iterator[object]:
    """Nested calls own independent indexes; exceptions restore the caller."""
    replay = _FullReplay() if full_rebuild else _ReplayLattices(_active_lattices())
    token = _REPLAY_LATTICES.set(replay)
    try:
        yield replay.identity
    finally:
        _REPLAY_LATTICES.reset(token)


def _active_replay() -> _ReplayLattices | _FullReplay | None:
    replay = _REPLAY_LATTICES.get()
    if replay is not None and replay.owner_thread == threading.get_ident():
        return replay
    return None


def _active_lattices() -> _ReplayLattices | None:
    replay = _active_replay()
    return replay if isinstance(replay, _ReplayLattices) else None


def _current_lattice_for_replay(state: KernelState) -> Mapping[str, Fact] | None:
    replay = _active_replay()
    if isinstance(replay, _ReplayLattices):
        return replay.current.view(state)
    if replay is not None:
        return _project_fact_lattice(state)
    return None


# Serialize publication only. Index construction and observers can run
# outside the lock, even if two readers materialize the same snapshot.
_HISTORICAL_PUBLICATION = threading.Lock()


def _snapshot_index(snapshot: _HistoricalSnapshot) -> _LatticeIndex:
    replay = _active_lattices()
    while replay is not None:
        if replay.identity is snapshot.owner:
            if replay.historical.generation == snapshot.generation:
                return replay.historical
            break
        replay = replay.parent
    index = _LatticeIndex(include_displaced=True)
    index.update(snapshot.metadata)
    return index


def _materialize_history(state: KernelState) -> dict[str, Fact]:
    memo = state._historical
    while not isinstance(memo, dict):
        if memo is None:
            lattice = _project_fact_lattice(state, include_displaced=True)
        else:
            index = _snapshot_index(memo)
            lattice = _LatticeView(index, index.generation, memo.metadata).materialize()
        with _HISTORICAL_PUBLICATION:
            if state._historical is memo:
                object.__setattr__(state, "_historical", lattice)
                return lattice
            memo = state._historical
    return memo


def _historical_lattice_for_currency(state: KernelState) -> Mapping[str, Fact]:
    replay = _active_replay()
    if replay is None:
        return facts_of(state, include_displaced=True)
    if isinstance(replay, _FullReplay):
        return _project_fact_lattice(state, include_displaced=True)

    memo = state._historical
    if isinstance(memo, dict):
        return memo
    if memo is not None:
        return replay.historical.view_metadata(memo.metadata)
    view = replay.historical.view(state)
    # Preserve this state's first read without holding a replay index alive.
    with _HISTORICAL_PUBLICATION:
        memo = state._historical
        if memo is None:
            object.__setattr__(
                state, "_historical", _HistoricalSnapshot(replay.identity, view.metadata, view.generation)
            )
            return view
    if isinstance(memo, dict):
        return memo
    return replay.historical.view_metadata(memo.metadata)


def facts_of(state: KernelState, *, include_displaced: bool = False) -> dict[str, Fact]:
    """The derived fact lattice: every question the workspace holds.

    For each fact type, one fact exists per combination of key bindings:
    entity keys bind to each current entity of the declared kind,
    literal keys to each declared value. A fact type keyed on an entity
    kind with no current entities yields no facts yet — the questions
    arrive with the citizens they are about, and leave current state
    when those citizens are superseded (``include_displaced=True``
    projects the full historical lattice, which currency uses to walk
    individuation edges).

    The historical projection is reused for the lifetime of that exact
    ``KernelState`` object, except inside a full-rebuild fold session,
    where each read projects afresh and leaves the reused one untouched.
    The current projection is not reused: callers that need it across
    finding acts keep their own holder.
    """
    if include_displaced and not isinstance(_active_replay(), _FullReplay):
        lattice = _materialize_history(state)
    else:
        lattice = _project_fact_lattice(state, include_displaced=include_displaced)
    observer = _LATTICE_OBSERVER.get()
    if observer is not None:
        observer.on_public_read(state, lattice, include_displaced=include_displaced)
    return lattice


_APPLIERS = {
    "bundle-adoption": apply_bundle_adoption,
    "entity-introduced": apply_entity_introduced,
    "entity-superseded": apply_entity_superseded,
    "migration-adoption": apply_migration_adoption,
}


def apply_act(
    state: KernelState, act: dict[str, Any], registry: SchemaRegistry
) -> KernelState:
    """Advance the fold by one act, validating semantic admissibility."""
    applier = _APPLIERS.get(act["kind"])
    if applier is None:
        raise FactModelError(f"no applier for act kind: {act['kind']}")
    return applier(state, act["payload"], registry)


def project(acts: tuple[dict[str, Any], ...], registry: SchemaRegistry) -> KernelState:
    state = initial_state()
    for act in acts:
        state = apply_act(state, act, registry)
    return state
