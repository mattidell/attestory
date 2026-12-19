"""Delta construction, ownership and full-rebuild differential regressions."""
from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
from contextvars import copy_context
from copy import deepcopy
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
import gc
import io
import json
from pathlib import Path
import pickle
import random
import threading
from types import MappingProxyType
from typing import Any, Callable, Iterator, Mapping, cast
from unittest.mock import patch
import weakref

import pytest
import jsonschema_rs

from packages.derivation.loader import DerivationSchemas
from packages.kernel import currency, facts, findings, horizons, json_schema
from packages.kernel import schema_registry
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import (
    install_domain_scoped_supersession, install_domain_companion_presence,
    install_domain_companion_equalities, install_domain_declaration_signal_contradictions,
)
from tests import test_assertion_standing_track0 as standing
from tests.support import act, demo_bundle, demo_entity, demo_finding

ROOT = Path(__file__).resolve().parents[1]
LOGS = sorted((ROOT / "packages/sample_data").glob("**/acts*.jsonl"))


def _canonical_reference(value: Any) -> bytes:
    """Frozen copy of the original serializer; ``_canonical`` must emit its bytes."""
    def tree(item: Any) -> Any:
        if isinstance(item, (facts.FactTypeDeclaration, findings.FindingRecord, findings.EvidenceRecord)):
            return tree(item.to_json())
        if isinstance(item, facts.EntityLifecycle):
            return tree({"entity": item.entity_json(), "status": item.status,
                         "successor_id": item.successor_id})
        if is_dataclass(item):
            return tree({field.name: getattr(item, field.name) for field in fields(item)})
        if isinstance(item, Mapping):
            return ["mapping", [[tree(k), tree(v)] for k, v in item.items()]]
        if isinstance(item, (tuple, list)):
            return [type(item).__name__, [tree(v) for v in item]]
        if isinstance(item, (set, frozenset)):
            return [type(item).__name__, sorted((tree(v) for v in item), key=lambda v: json.dumps(v, sort_keys=True))]
        return item
    return json.dumps(tree(value), separators=(",", ":"), allow_nan=False).encode()


class _NotExactData(Exception):
    pass


# Type checks go through id(): set and dict membership on a class would call
# its metaclass's __hash__ and __eq__, which can be read or spoofed. These
# classes live for the whole process, so their ids are stable and unique.
_LEAVES = frozenset(map(id, (str, int, float, bool, type(None))))
_RECORDS = (facts.FactTypeDeclaration, findings.FindingRecord, findings.EvidenceRecord)


# Classes whose instances take one branch by type alone: none overrides
# ``__class__`` or registers with an ABC after import.
_DISPATCHED = frozenset(map(id, (*_RECORDS, facts.EntityLifecycle, facts.KernelState, facts._SealedMap,
                                 findings.FindingState, findings._FindingRecords, horizons.HorizonState,
                                 MappingProxyType, set, frozenset)))
_RECORD, _LIFECYCLE, _DATACLASS, _MAPPING, _SEQUENCE, _SET, _LEAF = range(7)


def _tree_builder() -> Callable[[Any], Any]:
    """The reference's ``tree``, dispatching on exact type.

    Exact JSON leaves and containers take the first branch the reference would.
    Any other value is resolved through the reference's branch order, with the
    same ``isinstance`` calls, and only the known kernel and builtin classes in
    ``_DISPATCHED`` keep that branch in ``branches``. Values are read in the
    reference's order, and no branch adds a frame the reference lacks, so this
    never recurses deeper than the reference does.
    """
    branches: dict[int, int] = {}

    def tree(item: Any) -> Any:
        kind = type(item)
        if id(kind) in _LEAVES:
            return item
        if kind is dict:
            return ["mapping", [[k if type(k) is str else tree(k), v if id(type(v)) in _LEAVES else tree(v)]
                                for k, v in item.items()]]
        if kind is list or kind is tuple:
            return [kind.__name__, [v if id(type(v)) in _LEAVES else tree(v) for v in item]]
        branch = branches.get(id(kind))
        if branch is None:
            branch = _branch(item)
            if id(kind) in _DISPATCHED:
                branches[id(kind)] = branch
        if branch == _RECORD:
            return tree(item.to_json())
        if branch == _LIFECYCLE:
            life = [("entity", item.entity_json()), ("status", item.status), ("successor_id", item.successor_id)]
            return ["mapping", [[name, tree(value)] for name, value in life]]
        if branch == _DATACLASS:
            values = [(field.name, getattr(item, field.name)) for field in fields(item)]
            return ["mapping", [[tree(name), tree(value)] for name, value in values]]
        if branch == _MAPPING:
            return ["mapping", [[tree(k), tree(v)] for k, v in item.items()]]
        if branch == _SEQUENCE:
            return [kind.__name__, [tree(v) for v in item]]
        if branch == _SET:
            return [kind.__name__, sorted((tree(v) for v in item), key=lambda v: json.dumps(v, sort_keys=True))]
        return item

    def _branch(item: Any) -> int:
        if isinstance(item, _RECORDS):
            return _RECORD
        if isinstance(item, facts.EntityLifecycle):
            return _LIFECYCLE
        if is_dataclass(item):
            return _DATACLASS
        if isinstance(item, Mapping):
            return _MAPPING
        if isinstance(item, (tuple, list)):
            return _SEQUENCE
        if isinstance(item, (set, frozenset)):
            return _SET
        return _LEAF

    return tree


def _dumps(tree: Any) -> bytes:
    return json.dumps(tree, separators=(",", ":"), allow_nan=False).encode()


def _canonical(value: Any) -> bytes:
    """``_canonical_reference``'s bytes."""
    return _dumps(_tree_builder()(value))


def _plain_tree(item: Any) -> Any:
    kind = type(item)
    if id(kind) in _LEAVES:
        return item
    if kind is tuple or kind is list:
        return [kind.__name__, [v if id(type(v)) in _LEAVES else _plain_tree(v) for v in item]]
    if kind is dict:
        return ["mapping", [[_plain_tree(k), _plain_tree(v)] for k, v in item.items()]]
    raise _NotExactData(kind)


_FACT_FIELDS = tuple(field.name for field in fields(facts.Fact))


def _ordered(lattice: Mapping[str, facts.Fact]) -> bytes:
    """``_canonical([(key, asdict(row)) ...])`` without copying plain rows.

    ``asdict`` rebuilds exact dict, list and tuple data as the same types and
    returns exact leaves as they are, so an exact ``facts.Fact`` (frozen and
    slotted: its reads have no effects) holding only those serializes from its
    fields directly. Any other row or value takes ``asdict``.
    """
    tree = _tree_builder()
    rows = []
    for key, row in lattice.items():
        fragment = None
        if type(row) is facts.Fact:
            try:
                fragment = ["mapping", [[name, v if id(type(v := getattr(row, name))) in _LEAVES else _plain_tree(v)]
                                        for name in _FACT_FIELDS]]
            except _NotExactData:
                pass
        if fragment is None:
            fragment = tree(asdict(row))
        rows.append(["tuple", [key if type(key) is str else tree(key), fragment]])
    return _dumps(["list", rows])


def _state_bytes(state: findings.FindingState, lattice_bytes: tuple[bytes, bytes] | None = None) -> tuple[bytes, ...]:
    if lattice_bytes is None:
        lattice_bytes = (_ordered(facts.facts_of(state.fact_state)),
            _ordered(facts.facts_of(state.fact_state, include_displaced=True)))
    return (_canonical(state), *lattice_bytes,
            _canonical(asdict(currency.compute_currency(state))))


def _assert_reference_serializer(state: findings.FindingState,
                                 registry: SchemaRegistry | None = None) -> None:
    """Every value the oracle serializes has the frozen reference's bytes."""
    values: list[Any] = [state, asdict(currency.compute_currency(state))]
    if registry is not None:
        values.append(_registry_config(registry))
    for value in values:
        assert _canonical(value) == _canonical_reference(value)
    for mode in (False, True):
        lattice = facts._project_fact_lattice(state.fact_state, include_displaced=mode)
        assert _ordered(lattice) == _canonical_reference([(key, asdict(row)) for key, row in lattice.items()])


def _outcome(call: Callable[[], findings.FindingState], *,
             lattice_bytes: Callable[[], tuple[bytes, bytes]] | None = None,
             full_rows: bool = False) -> tuple[Any, findings.FindingState | None]:
    try:
        state = call()
    except Exception as error:
        return ("refused", type(error).__module__, type(error).__name__, str(error)), None
    # A broken comparison/serializer must fail, not masquerade as a refusal.
    rows = None if lattice_bytes is None else lattice_bytes()
    if full_rows:
        assert lattice_bytes is None
        rows = (_ordered(facts._project_fact_lattice(state.fact_state)),
                _ordered(facts._project_fact_lattice(state.fact_state,include_displaced=True)))
    return ("accepted", _state_bytes(state, rows)), state


def _assert_private(state: findings.FindingState) -> None:
    replay = facts._active_lattices()
    assert replay is not None
    for index, mode in ((replay.current, False), (replay.historical, True)):
        view = index.view(state.fact_state)
        full = facts._project_fact_lattice(state.fact_state, include_displaced=mode)
        assert _ordered(view) == _ordered(full)
        assert len(view) == len(full) == len(view.materialize())
        assert all(view.get(key) == row for key, row in full.items())


@dataclass
class _ObservedReplay:
    accepted_steps: int = 0
    rows: tuple[bytes, bytes] | None = None

    def serialized(self) -> tuple[bytes, bytes]:
        if self.rows is None:
            assert self.accepted_steps == 0
            return _ordered({}), _ordered({})
        return self.rows


def _registry(current: bool = False) -> SchemaRegistry:
    registry = install_domain_scoped_supersession(DerivationSchemas().registry)
    if current:
        install_domain_companion_presence(registry)
        install_domain_companion_equalities(registry)
        install_domain_declaration_signal_contradictions(registry)
    return registry


def _private_rows(state: findings.FindingState) -> tuple[bytes, bytes]:
    replay = facts._active_lattices()
    assert replay is not None
    return (_ordered(replay.current.view(state.fact_state)),
            _ordered(replay.historical.view(state.fact_state)))


def _cold_pair(
    prefix: tuple[dict[str, Any], ...], registry: SchemaRegistry,
    *, select_registry: findings.RegistrySelector = findings.companion_registry_in_force,
) -> tuple[Any, findings.FindingState | None, findings.FindingState | None]:
    """Actual public entrypoints, fresh contexts and isolated states/memos."""
    with findings.fold_session(full_rebuild=True):
        expected, oracle = _outcome(
            lambda: findings.project(deepcopy(prefix), registry, full_rebuild=True,
                                     select_registry=select_registry),
            full_rows=True,
        )
    observed = _ObservedReplay()

    def after_act(_entry: dict[str, Any], state: findings.FindingState) -> None:
        observed.accepted_steps += 1
        if observed.accepted_steps == len(prefix):
            # Compare the actual private rows directly with the full oracle.
            observed.rows = _private_rows(state)

    actual, candidate = _outcome(
        lambda: findings.project(deepcopy(prefix), registry, select_registry=select_registry,
                                 after_act=after_act),
        lattice_bytes=observed.serialized,
    )
    assert actual == expected
    if actual[0] == "accepted":
        assert observed.accepted_steps == len(prefix)
    return actual, oracle, candidate


def _registry_config(registry: SchemaRegistry) -> dict[str, Any]:
    config = dict(vars(registry))
    config["_dirs"] = [str(path) for path in registry._dirs]
    config["_validators"] = {key:(type(value).__module__,type(value).__qualname__,value.schema)
                             for key,value in registry._validators.items()}
    return config


class _ExactDataPickler(pickle.Pickler):
    # Serialize only, never load. The C pickler writes exact None, bool, int,
    # float, str, bytes, bytearray, dict, set, frozenset, list, tuple and
    # PickleBuffer itself and consults this hook for every other object, so a
    # subclass or custom object anywhere refuses the fingerprint.
    def reducer_override(self, obj: Any) -> Any:
        raise _NotExactData(type(obj))


def _exact_fingerprint(value: Any) -> bytes | None:
    """Pickle bytes of exact builtin data, or None.

    Equal bytes rebuild the same types, order, aliasing and values, so they
    imply equal ``_canonical`` bytes; any in-place nested change shows here.
    """
    buffer = io.BytesIO()
    try:
        _ExactDataPickler(buffer, protocol=5).dump(value)
    except Exception:
        # Refused, or not picklable at all (a PickleBuffer over a strided
        # view): take the uncached path, which keeps the reference's answer.
        return None
    return buffer.getvalue()


def _registry_phase(prefix: tuple[dict[str, Any], ...], registry: SchemaRegistry,
                    memo: dict[bytes, bytes] | None = None) -> tuple[Any, bytes] | None:
    """Reusable only for the loader's registry class and validator policy.

    An unknown registry class or a custom validator policy takes the cold path.
    For the ordinary loader, snapshot the schemas and registry data. ``memo``
    (one harness run's) maps an exact fingerprint of that snapshot to its
    canonical bytes, so unchanged schemas are canonicalized once, not per prefix.
    """
    if type(registry) is not SchemaRegistry or not registry.uses_standard_validators:
        return None
    config = _registry_config(registry)
    key = None if memo is None else _exact_fingerprint(config)
    try:
        if memo is None or key is None:
            return findings.package_in_force(prefix), _canonical(config)
        if key not in memo:
            memo[key] = _canonical(config)
        return findings.package_in_force(prefix), memo[key]
    except (TypeError, ValueError):
        return None


def _forward_prefixes(
    entries: list[dict[str, Any]], registry: SchemaRegistry,
    *, select_registry: findings.RegistrySelector = findings.companion_registry_in_force,
) -> Iterator[tuple[int, Any]]:
    """Every prefix, full-rebuild oracle; cold restart on exact registry change."""
    oracle = candidate = None
    previous_phase = None
    phase_memo: dict[bytes, bytes] = {}
    with ExitStack() as contexts:
        for length in range(len(entries)+1):
            prefix = tuple(entries[:length])
            effective = select_registry(prefix, registry)
            phase = _registry_phase(prefix,effective,phase_memo)
            if length == 0 or phase is None or phase != previous_phase:
                contexts.close()
                fold = contexts.enter_context(findings.fold_session())
                actual, oracle, candidate = _cold_pair(prefix, registry, select_registry=select_registry)
                if candidate is None or oracle is None:
                    yield length, actual
                    return
                assert _private_rows(candidate) == actual[1][1:3]
            else:
                assert oracle is not None and candidate is not None
                entry = entries[length - 1]
                oracle_state = oracle
                with findings.fold_session(full_rebuild=True) as full:
                    expected, next_oracle = _outcome(
                        lambda: full.step(oracle_state, deepcopy(entry), effective), full_rows=True
                    )
                # Capture the actual successor without a public facts_of fallback.
                try:
                    next_candidate = fold.step(candidate, deepcopy(entry), effective)
                except Exception as error:
                    actual = ("refused",type(error).__module__,type(error).__name__,str(error))
                    next_candidate = None
                else:
                    assert next_candidate is not None
                    actual = ("accepted",_state_bytes(next_candidate,_private_rows(next_candidate)))
                assert actual == expected, length
                if next_oracle is None or next_candidate is None:
                    yield length,actual
                    return
                oracle,candidate = next_oracle,next_candidate
            if length in {0, len(entries)//2, len(entries)}:
                _assert_reference_serializer(candidate, None if phase is None else effective)
            previous_phase = phase
            yield length,actual
        assert candidate is not None
        final = actual
        cold,_,_ = _cold_pair(tuple(entries), registry, select_registry=select_registry)
        assert cold == final
        unknown = act(len(entries),"assertion",{"finding":demo_finding(
            finding_id="demo.delta.refused",fact_id="demo.absent|period=2025",basis="attested",evidence_ids=[])})
        refused,_,_ = _cold_pair(tuple(entries+[unknown]), registry, select_registry=select_registry)
        actual,_ = _outcome(lambda: fold.step(candidate, deepcopy(unknown), effective))
        assert actual == refused and actual[0] == "refused"
        assert _state_bytes(candidate,_private_rows(candidate)) == final[1]
        retried,_,_ = _cold_pair(tuple(entries), registry, select_registry=select_registry)
        assert retried == final


# Every-prefix state/currency serialization plus cold entrypoint checkpoints is
# an integration workload, not a fast unit test or a timing assertion.
@pytest.mark.live
@pytest.mark.parametrize("current", [False, True], ids=["historical", "current"])
@pytest.mark.parametrize("path", LOGS, ids=[str(p.relative_to(ROOT)) for p in LOGS])
def test_every_fixture_prefix_matches_isolated_full_rebuild(path: Path, current: bool) -> None:
    entries = [json.loads(line) for line in path.read_text().splitlines() if line]
    registry = _registry(current)
    previous = None
    count = 0
    for length,actual in _forward_prefixes(entries,registry):
        assert actual[0] == "accepted"
        count += 1
        if length and length % 19 == 0:
            cold,_,_ = _cold_pair(tuple(entries[:length-1]),registry)
            assert cold == previous
        previous = actual
    assert count == len(entries)+1


def _demo_state() -> facts.KernelState:
    return facts.project((act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")})), _registry())


def test_full_fold_rebuilds_current_and_historical_lookups() -> None:
    registry = SchemaRegistry()
    # Touch the companion side to force a currency read without requiring a subordinate.
    registry.companion_presence_pairs["demo.unused"] = "demo.counterparty-payment"
    entries = (
        act(0, "bundle-adoption", {"bundle": demo_bundle()}),
        act(1, "entity-introduced", {"entity": demo_entity("demo-corp-a", "Demo")}),
        act(2, "assertion", {"finding": demo_finding(basis="attested", evidence_ids=[])}),
    )
    built: list[tuple[facts.KernelState, bool]] = []

    class FullBuilds(facts.LatticeObserver):
        def on_full_build(self, state: facts.KernelState, *, include_displaced: bool) -> None:
            built.append((state, include_displaced))

        def on_delta_facts(self, count: int, *, include_displaced: bool) -> None:
            pytest.fail("Full fold used the delta index")

    with facts.observing_lattices(FullBuilds()):
        state = findings.project(entries, registry, full_rebuild=True)
    assert [historical for _, historical in built] == [False, False, True]
    assert all(source is state.fact_state for source, _ in built)
    assert state.fact_state._historical is None


def test_fold_session_requires_its_own_active_scope() -> None:
    registry = SchemaRegistry()
    entry = act(0, "bundle-adoption", {"bundle": demo_bundle()})
    with findings.fold_session(full_rebuild=True) as full:
        context = copy_context()
        with findings.fold_session():
            with pytest.raises(RuntimeError, match="outside its owning scope"):
                full.project((), registry)
            with pytest.raises(RuntimeError, match="outside its owning scope"):
                full.step(findings.initial_state(), entry, registry)
        assert full.project((), registry) == findings.initial_state()
    with pytest.raises(RuntimeError, match="outside its owning scope"):
        context.run(full.step, findings.initial_state(), entry, registry)


# A cold restart re-folds the whole registry; an integration workload that
# sits at the fast-lane budget on CI runners.
@pytest.mark.live
def test_forward_harness_cold_restarts_for_retroactive_registry_change() -> None:
    base = _registry()
    changed = _registry()
    changed.companion_presence_pairs["demo.counterparty-payment"] = "demo.required-companion"
    entries = [act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")}),
        act(2,"assertion",{"finding":demo_finding(basis="attested",evidence_ids=[])}),
        act(3,"entity-introduced",{"entity":demo_entity("demo-late","Demo")})]
    # Model a prefix-selected map that retroactively refuses the earlier
    # assertion. Merely applying the last entity act would wrongly accept it.
    def select(prefix: Any, registry: SchemaRegistry) -> SchemaRegistry:
        return changed if len(prefix) >= 4 else base
    cold_lengths = []
    original = _cold_pair
    def cold(prefix: tuple[dict[str, Any], ...], registry: SchemaRegistry, *,
             select_registry: findings.RegistrySelector) -> tuple[Any, findings.FindingState | None, findings.FindingState | None]:
        cold_lengths.append(len(prefix))
        return original(prefix, registry, select_registry=select_registry)
    with patch(__name__+"._cold_pair",cold):
        outcomes = list(_forward_prefixes(entries, base, select_registry=select))
    expected,_,_ = original(tuple(entries), base, select_registry=select)
    assert [length for length,_ in outcomes] == list(range(5))
    assert all(outcome[0] == "accepted" for _,outcome in outcomes[:-1])
    assert outcomes[-1][1] == expected and expected[0] == "refused"
    assert cold_lengths == [0,4]
    assert facts._active_lattices() is None


def test_canonical_emits_the_frozen_reference_bytes() -> None:
    class DemoStr(str):
        pass

    class DemoDict(dict[Any, Any]):
        pass

    class DemoList(list[Any]):
        pass

    @dataclass(frozen=True)
    class DemoRecord:
        name: str
        rows: tuple[Any, ...]

    state = findings.project((act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")}),
        act(2,"assertion",{"finding":demo_finding(basis="attested",evidence_ids=[])})), _registry(True))
    values: list[Any] = [
        state, state.fact_state, asdict(currency.compute_currency(state)), _registry_config(_registry(True)),
        {"a": [1, 2.5, True, None, ("t", ["l"])], 1: "int key", None: False, (1, "k"): {"n": {}}},
        {DemoStr("k"): DemoStr("v"), "d": DemoDict(x=DemoList([1, (2,)]))},
        [set(), {3, 1, 2}, frozenset({"b", ("a", 1)}), {True, 2}],
        [DemoRecord("demo", (DemoRecord("inner", ()), {"x": 1})), weakref.WeakValueDictionary()],
        {"view": MappingProxyType({"k": [1]}), "nested": [[[[{"deep": DemoStr("s")}]]]]},
    ]
    for value in values:
        assert _canonical(value) == _canonical_reference(value)
    lattices: list[Mapping[str, Any]] = [
        facts._project_fact_lattice(state.fact_state, include_displaced=True),
        {"a": DemoRecord("plain", ("t", ["l", {"k": (1.5, None)}])), "b": DemoRecord(DemoStr("s"), ()),
         "c": DemoRecord("set", ({1, 2},)), "d": DemoRecord("nested", (DemoRecord("inner", ()),))},
    ]
    for lattice in lattices:
        assert _ordered(lattice) == _canonical_reference([(key, asdict(row)) for key, row in lattice.items()])
    for bad in (float("nan"), {"k": object()}, [b"bytes"], {"k": {object()}}):
        with pytest.raises(Exception) as fast:
            _canonical(bad)
        with pytest.raises(Exception) as reference:
            _canonical_reference(bad)
        assert (type(fast.value), str(fast.value)) == (type(reference.value), str(reference.value))
    for rows in cast(list[Mapping[str, Any]], [{"nan": DemoRecord("nan", (float("nan"),))}, {"plain": ("not", "a dataclass")}]):
        with pytest.raises(Exception) as fast:
            _ordered(rows)
        with pytest.raises(Exception) as reference:
            _canonical_reference([(key, asdict(row)) for key, row in rows.items()])
        assert (type(fast.value), str(fast.value)) == (type(reference.value), str(reference.value))


class DemoMember(str):
    pass


def test_canonical_matches_reference_on_adversarial_objects() -> None:
    class Shifty(str):
        # A per-instance __class__ changes what isinstance answers.
        @property  # type: ignore[misc]
        def __class__(self) -> type:
            return list if str(self) == "b" else str

    @dataclass
    class Ordered:
        x: list[int]
        y: int

        def __getattribute__(self, name: str) -> Any:
            # Reading y changes x, so the reference's read order shows in bytes.
            value = object.__getattribute__(self, name)
            if name == "y":
                object.__getattribute__(self, "x").append(1)
            return value

    @dataclass
    class Varying:
        x: Any
        reads: int = 0

        def __getattribute__(self, name: str) -> Any:
            # Each read of x differs, so a second read would show in bytes.
            if name != "x":
                return object.__getattribute__(self, name)
            self.reads += 1
            return {self.reads}

    @dataclass
    class Counted:
        reads: int = 0

        # Every __class__ read shows in the bytes, so the fast path may read
        # it no more often than the reference does.
        @property  # type: ignore[misc]
        def __class__(self) -> type:
            self.reads += 1
            return type(self)

    assert _canonical([Shifty("a"), Shifty("b")]) == _canonical_reference([Shifty("a"), Shifty("b")])
    assert _canonical(Counted()) == _canonical_reference(Counted())

    def impostor() -> tuple[Callable[[], int], type, type]:
        # A class that hashes and compares equal to int and KernelState, and
        # counts how often it is hashed. Fresh per path, so ABC caches start cold.
        asked = [0]

        class Impostor(type):
            def __hash__(cls) -> int:
                asked[0] += 1
                return hash(int)

            def __eq__(cls, other: object) -> bool:
                return other is int or other is facts.KernelState or cls is other

        class Values(list[int], metaclass=Impostor):
            pass

        @dataclass
        class Row:
            values: Any

        return lambda: asked[0], Values, Row

    def fast_canonical(values: Any, row: Any) -> bytes:
        return _canonical(values([1]))

    def reference_canonical(values: Any, row: Any) -> bytes:
        return _canonical_reference(values([1]))

    def fast_ordered(values: Any, row: Any) -> bytes:
        return _ordered(cast(Any, {"r": row(values([1]))}))

    def reference_ordered(values: Any, row: Any) -> bytes:
        return _canonical_reference([("r", asdict(row(values([1]))))])

    for fast_path, reference_path in ((fast_canonical, reference_canonical), (fast_ordered, reference_ordered)):
        fast_asked, fast_values, fast_row = impostor()
        reference_asked, reference_values, reference_row = impostor()
        assert fast_path(fast_values, fast_row) == reference_path(reference_values, reference_row)
        assert fast_asked() == reference_asked()
    assert _canonical(Ordered([], 0)) == _canonical_reference(Ordered([], 0))
    assert _ordered(cast(Any, {"v": Varying(None)})) == _canonical_reference([("v", asdict(Varying(None)))])
    with pytest.raises(TypeError) as fast:
        _ordered(cast(Any, {"r": Varying}))
    with pytest.raises(TypeError) as reference:
        asdict(cast(Any, Varying))
    assert str(fast.value) == str(reference.value)
    # Exact data the C pickler takes but cannot write skips the memo.
    registry = _registry()
    setattr(registry, "demo_buffer", pickle.PickleBuffer(memoryview(b"demo-data")[::2]))
    assert _registry_phase((), registry, {}) is None and _registry_phase((), registry) is None


def test_registry_phase_memo_misses_on_in_place_nested_schema_change() -> None:
    registry = _registry(True)
    registry._validators = dict(registry._validators)
    schema = cast(dict[str, Any], deepcopy(registry._validators["bundle.v1"].schema))
    registry._validators["bundle.v1"] = json_schema.Validator(schema)
    memo: dict[bytes, bytes] = {}
    first = _registry_phase((), registry, memo)
    assert first is not None and first == _registry_phase((), registry)
    again = _registry_phase((), registry, memo)
    assert again is not None and again[1] is first[1] and len(memo) == 1
    schema["properties"]["id"]["minLength"] = 2
    changed = _registry_phase((), registry, memo)
    assert changed is not None and changed != first and len(memo) == 2
    assert changed == (findings.package_in_force(()), _canonical_reference(_registry_config(registry)))
    # A non-exact value anywhere skips the memo and canonicalizes directly.
    registry.family_member_predicates = cast(Any, frozenset({DemoMember("demo.member")}))
    assert _registry_phase((), registry, memo) == _registry_phase((), registry) and len(memo) == 2


# Two cold restarts re-fold the registry; the same integration cost as the
# retroactive-change test above.
@pytest.mark.live
def test_forward_harness_cold_restarts_for_in_place_nested_schema_change() -> None:
    registry = _registry()
    registry._validators = dict(registry._validators)
    schema = cast(dict[str, Any], deepcopy(registry._validators["bundle.v1"].schema))
    registry._validators["bundle.v1"] = json_schema.Validator(schema)
    entries = [act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")}),
        act(2,"assertion",{"finding":demo_finding(basis="attested",evidence_ids=[])}),
        act(3,"entity-introduced",{"entity":demo_entity("demo-late","Demo")})]

    # Mutate one nested value of the registered schema, in place, mid-log. The
    # compiled validator is unchanged, so every prefix still admits; only the
    # canonical registry bytes move, and the harness must restart cold there.
    def select(prefix: Any, schemas: SchemaRegistry) -> SchemaRegistry:
        if len(prefix) == 3:
            schema["properties"]["id"]["minLength"] = 2
        return schemas
    cold_lengths = []
    original = _cold_pair
    def cold(prefix: tuple[dict[str, Any], ...], schemas: SchemaRegistry, *,
             select_registry: findings.RegistrySelector) -> tuple[Any, findings.FindingState | None, findings.FindingState | None]:
        cold_lengths.append(len(prefix))
        return original(prefix, schemas, select_registry=select_registry)
    with patch(__name__+"._cold_pair",cold):
        outcomes = list(_forward_prefixes(entries, registry, select_registry=select))
    assert [length for length,_ in outcomes] == list(range(5))
    assert all(outcome[0] == "accepted" for _,outcome in outcomes)
    assert cold_lengths[:2] == [0,3]
    assert facts._active_lattices() is None


def test_forward_harness_unknown_configuration_forces_cold_prefixes() -> None:
    registry = _registry()
    assert _registry_phase((),registry) is not None
    setattr(registry,"demo_unknown_configuration",object())
    assert _registry_phase((),registry) is None
    entries = [act(0,"bundle-adoption",{"bundle":demo_bundle()})]
    lengths = []
    original = _cold_pair
    def cold(prefix: tuple[dict[str, Any], ...], schemas: SchemaRegistry, *,
             select_registry: findings.RegistrySelector) -> tuple[Any, findings.FindingState | None, findings.FindingState | None]:
        lengths.append(len(prefix))
        return original(prefix, schemas, select_registry=select_registry)
    with patch(__name__+"._cold_pair",cold):
        outcomes = list(_forward_prefixes(entries,registry))
    assert all(outcome[0] == "accepted" for _,outcome in outcomes)
    assert lengths[:2] == [0,1]
    assert facts._active_lattices() is None


def test_forward_harness_transient_unknown_validator_policy_matches_cold_refusal() -> None:
    refuse = False

    class DemoValidator(json_schema.Validator):
        def errors(self, instance: object) -> list[json_schema.InstanceError]:
            if refuse:
                return [json_schema.InstanceError((), "demo changed validator policy")]
            return super().errors(instance)

    registry = _registry().with_validator_factory("bundle.v1", DemoValidator)
    assert _registry_phase((),registry) is None
    entries = [act(0,"bundle-adoption",{"bundle":demo_bundle()})] + [
        act(i,"entity-introduced",{"entity":demo_entity(f"demo-{i}","Demo")})
        for i in range(1,5)]

    def select(prefix: Any, unused: SchemaRegistry) -> SchemaRegistry:
        nonlocal refuse
        next_mode = len(prefix) == 4
        if next_mode != refuse:
            schema_registry.clear_caches()
            refuse = next_mode
        return registry

    try:
        observed = list(_forward_prefixes(entries, registry, select_registry=select))
        cold,_,_ = _cold_pair(tuple(entries[:4]), registry, select_registry=select)
        later,_,_ = _cold_pair(tuple(entries), registry, select_registry=select)
        assert len(observed) == 5
        assert all(outcome[0] == "accepted" for _,outcome in observed[:4])
        assert observed[4][0] == 4 and observed[4][1] == cold
        assert cold[0] == "refused" and "demo changed validator policy" in cold[-1]
        assert later[0] == "accepted" and not refuse
        assert facts._active_lattices() is None
    finally:
        schema_registry.clear_caches()


def test_registry_phase_rejects_nondefault_standard_validator_runtime_policy() -> None:
    # Exercise both policy snapshots with the real kernel bundle validator.
    registry = install_domain_scoped_supersession(SchemaRegistry())
    for current in (False,True):
        if current:
            install_domain_companion_presence(registry)
            install_domain_companion_equalities(registry)
            install_domain_declaration_signal_contradictions(registry)
        assert _registry_phase((),registry) is not None
        alternate_backend = registry.with_validator_factory(
            "bundle.v1", lambda schema: json_schema.Validator(schema, backend=jsonschema_rs.Draft7Validator),
        )
        assert _registry_phase((),alternate_backend) is None
        assert _registry_phase((),registry) is not None

    class DifferentErrors(json_schema.Validator):
        def errors(self, instance: object) -> list[json_schema.InstanceError]:
            return []

    alternate_method = registry.with_validator_factory("bundle.v1", DifferentErrors)
    assert _registry_phase((),alternate_method) is None


def test_current_ownership_and_retained_views_survive_nested_mutation() -> None:
    # Same real two-act demo projection; unrelated derivation/tax schemas do
    # not participate in these kernel-state ownership and nested-mutation reads.
    registry = install_domain_scoped_supersession(SchemaRegistry())
    bundle = demo_bundle()
    entity = demo_entity("demo-corp-a", "Demo")
    state = facts.project((act(0,"bundle-adoption",{"bundle":bundle}),
        act(1,"entity-introduced",{"entity":entity})), registry)
    index = facts._LatticeIndex()
    old = index.view(state)
    expected = _ordered(old)
    exposed = old.materialize()
    exposed.clear()
    # This assertion fails for the P0 retained-public-dictionary shortcut.
    assert _ordered(index.view(state)) == expected
    public = facts.facts_of(state)
    public.clear()
    assert _ordered(facts.facts_of(state)) == expected
    payment, choice = bundle["fact_types"]
    choice["identity_keys"][0]["values"].append("2026")
    payment["nature"] = "elective"
    entity["kind"] = "demo.account"
    assert _ordered(index.view(state)) == _ordered(facts._project_fact_lattice(state)) == expected
    assert _ordered(old) == expected
    with pytest.raises(TypeError):
        state.fact_types["demo.rate-choice"]["identity_keys"][0]["values"][0] = "2026"
    with pytest.raises(TypeError):
        cast(dict[str, Any], state.entities["demo-corp-a"].entity)["kind"] = "demo.account"

    revised = facts.apply_act(state, act(2,"bundle-adoption",{"bundle":bundle}), registry)
    assert _ordered(index.view(revised)) == _ordered(facts._project_fact_lattice(revised))
    assert index.view(revised)["demo.counterparty-payment|counterparty=demo-corp-a,period=2025"].nature == "elective"
    choice["id"] = "demo.changed-id"
    changed_state = replace(revised,
        fact_types={**revised.fact_types, "demo.rate-choice": facts.FactTypeDeclaration(choice)},
        entities={"demo-corp-a": facts.EntityLifecycle(entity, "current")})
    changed = index.view(changed_state)
    full = facts._project_fact_lattice(changed_state)
    assert _ordered(changed) == _ordered(full)
    assert all(changed.get(key) == row for key, row in full.items())
    assert list(changed) == ["demo.changed-id|period=2025", "demo.changed-id|period=2026"]
    assert _ordered(old) == expected


def test_metadata_reuse_follows_map_identity_across_historical_snapshots() -> None:
    registry = SchemaRegistry()
    base = facts.project((act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-base","Demo")})), registry)
    left = facts.apply_act(base, act(2,"entity-introduced",{"entity":demo_entity("demo-left","Demo")}), registry)
    right = facts.apply_act(base, act(2,"entity-introduced",{"entity":demo_entity("demo-right","Demo")}), registry)
    left_superseded = facts.apply_act(left, act(3,"entity-superseded",{"entity_id":"demo-left"}), registry)
    left_rows = _ordered(facts._project_fact_lattice(left, include_displaced=True))
    right_rows = _ordered(facts._project_fact_lattice(right, include_displaced=True))

    with facts._replay_lattices():
        replay = facts._active_lattices()
        assert replay is not None
        first = replay.historical.view(left)
        assert replay.historical.view(replace(left)).metadata is first.metadata
        equal = replay.historical.view(left_superseded)
        assert equal.metadata is not first.metadata
        assert equal.generation == first.generation
        assert replay.historical.metadata is equal.metadata

        pending = facts._historical_lattice_for_currency(right)
        assert _ordered(pending) == right_rows
        upstream = replay.historical.view(left)
        assert _ordered(upstream) == left_rows
        assert _ordered(facts._historical_lattice_for_currency(right)) == right_rows
        assert replay.historical.metadata is not upstream.metadata
        returned = replay.historical.view(left)
        assert returned.metadata is upstream.metadata
        assert _ordered(returned) == _ordered(first) == left_rows
        assert _ordered(pending) == right_rows
        published = facts.facts_of(right, include_displaced=True)
        assert _ordered(published) == right_rows
        assert replay.historical.metadata is returned.metadata
        assert facts._historical_lattice_for_currency(right) is published

        current = replay.current.view(left)
        assert replay.current.view(replace(left)).metadata is current.metadata
        assert _ordered(replay.current.view(left_superseded)) == _ordered(facts.facts_of(left_superseded))
        assert _ordered(current) == left_rows


def test_historical_first_read_snapshot_survives_fold_without_retaining_index() -> None:
    # Use only the real kernel schemas and policies needed for this demo.
    registry = install_domain_scoped_supersession(SchemaRegistry())
    # Touch the companion side to force a currency read without requiring a subordinate.
    registry.companion_presence_pairs["demo.unused"] = "demo.counterparty-payment"
    entries = (act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")}),
        act(2,"assertion",{"finding":demo_finding(basis="attested",evidence_ids=[])}))
    oracle = findings.project(deepcopy(entries), registry, full_rebuild=True)
    expected = _ordered(facts.facts_of(oracle.fact_state, include_displaced=True))
    indexes: list[weakref.ReferenceType[facts._LatticeIndex]] = []
    snapshots: list[weakref.ReferenceType[facts._HistoricalSnapshot]] = []

    def observe(entry: dict[str, Any], result: findings.FindingState) -> None:
        if entry["kind"] == "assertion":
            replay = facts._active_lattices()
            assert replay is not None
            snapshot = result.fact_state._historical
            assert isinstance(snapshot, facts._HistoricalSnapshot)
            indexes.append(weakref.ref(replay.historical))
            snapshots.append(weakref.ref(snapshot))

    edited_entries = deepcopy(entries)
    state = findings.project(edited_entries, registry, after_act=observe)
    gc.collect()
    assert len(indexes) == 1 and indexes[0]() is None
    assert len(snapshots) == 1 and snapshots[0]() is state.fact_state._historical
    assert snapshots[0]() is not None
    # No public read before mutation: currency must record the first snapshot.
    payment = edited_entries[0]["payload"]["bundle"]["fact_types"][0]
    entity = edited_entries[1]["payload"]["entity"]
    payment["nature"] = "elective"
    entity["kind"] = "demo.account"
    with findings.fold_session(full_rebuild=True):
        isolated = facts.facts_of(state.fact_state, include_displaced=True)
    assert _ordered(isolated) == expected
    assert snapshots[0]() is state.fact_state._historical and snapshots[0]() is not None
    historical = facts.facts_of(state.fact_state, include_displaced=True)
    assert historical is not isolated
    assert _ordered(historical) == expected
    historical.pop(next(iter(historical)))
    assert facts.facts_of(state.fact_state, include_displaced=True) is historical
    assert snapshots[0]() is None
    with findings.fold_session():
        assert facts._historical_lattice_for_currency(state.fact_state) is historical

    fresh = replace(state.fact_state,
        fact_types={**state.fact_state.fact_types, payment["id"]: facts.FactTypeDeclaration(payment)},
        entities={"demo-corp-a": facts.EntityLifecycle(entity, "current")})
    fresh_rows = facts.facts_of(fresh, include_displaced=True)
    assert _ordered(fresh_rows) == _ordered(facts._project_fact_lattice(fresh, include_displaced=True))
    assert _ordered(fresh_rows) != expected

    temporary = findings.project(deepcopy(entries), registry, after_act=observe)
    assert len(snapshots) == 2 and snapshots[1]() is temporary.fact_state._historical
    assert snapshots[1]() is not None
    del temporary
    gc.collect()
    assert snapshots[1]() is None and indexes[1]() is None


# Three full projections and a foreign-thread replay take about 1.8s locally
# and 4.9s on a loaded CI runner, past the fast-lane budget.
@pytest.mark.live
def test_nested_exception_and_thread_context_cleanup() -> None:
    state = _demo_state()
    with findings.fold_session() as session:
        outer = facts._active_lattices()
        assert outer is not None
        view = facts._current_lattice_for_replay(state)
        assert isinstance(view, facts._LatticeView)
        with facts._replay_lattices():
            assert facts._active_lattices() is not outer
        assert facts._active_lattices() is outer
        findings.project((act(0,"bundle-adoption",{"bundle":demo_bundle()}),), _registry())
        assert facts._active_lattices() is outer
        with pytest.raises(facts.FactModelError):
            findings.project((act(0,"entity-superseded",{"entity_id":"demo.absent"}),), _registry())
        assert facts._active_lattices() is outer
        pending = facts._historical_lattice_for_currency(state)
        assert isinstance(pending, facts._LatticeView)
        with findings.fold_session():
            # An unchanged generation may supply the original Fact rows even
            # when materialization happens inside a nested fold.
            rows = facts.facts_of(state, include_displaced=True)
            assert rows and all(row is pending[key] for key, row in rows.items())
        foreign_state = replace(state)
        foreign_pending = facts._historical_lattice_for_currency(foreign_state)
        assert isinstance(foreign_pending, facts._LatticeView)
        expected = _ordered(facts._project_fact_lattice(state, include_displaced=True))
        results: list[tuple[Any, dict[str, facts.Fact]]] = []
        # Copying a ContextVar does not make a foreign thread its index owner.
        context = copy_context()
        registry = SchemaRegistry()
        scope_errors: list[str] = []
        def worker() -> None:
            results.append((facts._current_lattice_for_replay(foreign_state),
                facts.facts_of(foreign_state, include_displaced=True)))
            try:
                session.project((), registry)
            except RuntimeError as error:
                scope_errors.append(str(error))
        thread = threading.Thread(target=lambda: context.run(worker))
        thread.start()
        thread.join()
        assert len(results) == 1
        private, foreign_rows = results[0]
        assert private is None and _ordered(foreign_rows) == expected
        assert foreign_rows and all(row is not foreign_pending[key] for key, row in foreign_rows.items())
        assert scope_errors == ["fold session used outside its owning scope"]
        assert facts.facts_of(foreign_state, include_displaced=True) is foreign_rows
        assert facts._active_lattices() is outer
    assert facts._active_lattices() is None


def test_exception_after_historical_read_drops_pending_state() -> None:
    # These bundle/entity/assertion acts use real kernel schemas. Unrelated
    # derivation/tax catalog compilation does not exercise exception cleanup.
    registry = install_domain_scoped_supersession(SchemaRegistry())
    # Touch the companion side to force a currency read without requiring a subordinate.
    registry.companion_presence_pairs["demo.unused"] = "demo.counterparty-payment"
    entries = (act(0,"bundle-adoption",{"bundle":demo_bundle()}),
        act(1,"entity-introduced",{"entity":demo_entity("demo-corp-a","Demo")}),
        act(2,"assertion",{"finding":demo_finding(basis="attested",evidence_ids=[])}))
    snapshots: list[weakref.ReferenceType[facts._HistoricalSnapshot]] = []
    indexes: list[weakref.ReferenceType[facts._LatticeIndex]] = []

    def fail_after_read(entry: dict[str, Any], result: findings.FindingState) -> None:
        if entry["kind"] == "assertion":
            replay = facts._active_lattices()
            assert replay is not None
            snapshot = result.fact_state._historical
            assert isinstance(snapshot, facts._HistoricalSnapshot)
            snapshots.append(weakref.ref(snapshot))
            indexes.append(weakref.ref(replay.historical))
            raise RuntimeError("demo exception after historical read")

    with findings.fold_session():
        outer = facts._active_lattices()
        assert outer is not None
        with pytest.raises(RuntimeError, match="demo exception"):
            findings.project(deepcopy(entries), registry, after_act=fail_after_read)
        assert facts._active_lattices() is outer
    gc.collect()
    assert len(snapshots) == 1 and snapshots[0]() is None
    assert len(indexes) == 1 and indexes[0]() is None
    assert facts._active_lattices() is None


# Eight acts, each state projected twice in both lattice modes, take about 1.8s
# locally and 3.9s on a loaded CI runner (quick job, PR #262), past the
# fast-lane budget.
@pytest.mark.live
def test_collision_order_backtracking_and_duplicate_declared_id_boundary() -> None:
    ft = deepcopy(demo_bundle()["fact_types"][0])
    ft["id"] = "demo.delta.cross"
    ft["identity_keys"] = [dict(name="left",kind="entity",entity_kind="demo.counterparty"),
        dict(name="right",kind="entity",entity_kind="demo.counterparty"),
        dict(name="period",kind="literal",values=["z","a","z"])]
    bundle = dict(schema="bundle.v1",id="demo.delta.bundle",label="Demo",fact_types=[ft])
    registry = _registry()
    state = facts.apply_act(facts.initial_state(), act(0,"bundle-adoption",{"bundle":bundle}), registry)
    states = [state]
    for i, entity_id in enumerate(("demo-c","demo-a,right=demo-b","demo-b,right=demo-c","demo-a|opaque")):
        state = facts.apply_act(state, act(i+1,"entity-introduced",{"entity":demo_entity(entity_id,"Demo")}), registry)
        states.append(state)
    state = facts.apply_act(state,act(5,"entity-superseded",{"entity_id":"demo-c","replacement":demo_entity("demo-new","Demo")}),registry)
    states.append(state)
    state = facts.apply_act(state,act(6,"entity-superseded",{"entity_id":"demo-new"}),registry)
    states.append(state)
    revised = deepcopy(bundle)
    revised["fact_types"][0]["nature"] = "elective"
    revised["fact_types"][0]["identity_keys"][-1]["values"] = ["a","z","a"]
    state = facts.apply_act(state,act(7,"bundle-adoption",{"bundle":revised}),registry)
    states.append(state)
    for mode in (False, True):
        index = facts._LatticeIndex(mode)
        saved = []
        for item in states + [states[2], states[-1]]:
            view = index.view(item)
            full = facts._project_fact_lattice(item, include_displaced=mode)
            assert _ordered(view) == _ordered(full)
            assert len(view) == len(full)
            assert all(view[key] == row for key, row in full.items())
            saved.append((view,_ordered(full)))
        assert all(_ordered(view) == expected for view, expected in saved)
    for schema in ("fact-type.v1","fact-type.v1","fact-type.v1"):
        import re
        assert re.fullmatch(registry.get(schema)["properties"]["id"]["pattern"], "demo.bad|id") is None
    # The duplicate id can only be installed by direct state construction.
    alias = state.fact_types[ft["id"]].to_json()
    alias["nature"] = "determinable"
    state = replace(state, fact_types={**state.fact_types, "demo.alias": facts.FactTypeDeclaration(alias)})
    view = facts._LatticeIndex().view(state)
    full = facts._project_fact_lattice(state)
    assert len(view) == len(full) == len(view.materialize())
    assert _ordered(view) == _ordered(full)
    assert all(view[key] == row for key,row in full.items())


# The one-axis case takes about 2.4s locally and 6.5s on a loaded CI runner,
# past the fast-lane budget.
@pytest.mark.live
@pytest.mark.parametrize("axes", [1,2])
def test_construction_count_is_delta_not_repeated_full_product(axes: int) -> None:
    registry = _registry()
    ft = deepcopy(demo_bundle()["fact_types"][0])
    ft["identity_keys"] = [dict(name=f"axis{i}",kind="entity",entity_kind="demo.counterparty") for i in range(axes)]
    ft["identity_keys"].append(dict(name="period",kind="literal",values=["a","z"]))
    state = facts.apply_act(facts.initial_state(),act(0,"bundle-adoption",{"bundle":dict(demo_bundle(),fact_types=[ft])}),registry)
    index = facts._LatticeIndex()
    counts: list[int] = []

    class DeltaCounts(facts.LatticeObserver):
        def on_full_build(self, state: facts.KernelState, *, include_displaced: bool) -> None:
            pytest.fail("Delta view used a full build")

        def on_delta_facts(self, count: int, *, include_displaced: bool) -> None:
            assert not include_displaced
            counts.append(count)

    with facts.observing_lattices(DeltaCounts()):
        for step in range(16):
            state = facts.apply_act(state,act(step+1,"entity-introduced",{"entity":demo_entity(f"demo-{step:04d}","Demo")}),registry)
            index.view(state)
        assert len(counts) == 16 and sum(counts) == 2*16**axes
        index.view(state)
        assert len(counts) == 16
    assert _ordered(index.view(state)) == _ordered(facts._project_fact_lattice(state))


# Measured with -n0 --durations=0: 1.7s call locally and 7.2s on a loaded CI
# runner (PR #264 quick job), past the fast-lane budget. Every other non-live
# test here calls in 0.6s or less; the 2.7s setup on the first test of a worker
# is the session registry warm-up in tests/conftest.py, which is not timed.
@pytest.mark.live
def test_speculative_refusal_then_retry_and_gated_retraction_are_atomic() -> None:
    registry = _registry()
    registry.family_member_predicates.add(standing.MEMBER)
    registry.companion_presence_pairs[standing.MEMBER] = "demo.delta.support"
    buddy = deepcopy(cast(dict[str, Any], standing.BUNDLE_V1["fact_types"][1]))
    buddy["id"] = "demo.delta.support"
    support: dict[str, Any] = dict(schema="bundle.v1",id="demo.delta.support-bundle",label="Demo",fact_types=[buddy])
    accepted = deepcopy(standing.base_acts()) + [act(7,"bundle-adoption",{"bundle":support}),
        act(8,"horizon-genesis",{"family":standing.FAMILY,"scope":standing.FAMILY_SCOPE,"horizon_id":"demo.atomic.h0"})]
    transition = dict(family=standing.FAMILY,scope=standing.FAMILY_SCOPE,
        member=dict(action="assert",finding=standing.fnd("demo.atomic.member",standing.MEMBER_FACT,10)),
        successor=dict(id="demo.atomic.h1",predecessor="demo.atomic.h0"))
    attempts = [act(9,"member-transition",transition),
        act(9,"assertion",{"finding":standing.fnd("demo.atomic.support","demo.delta.support|counterparty=demo-corp-a,period=2025",10)}),
        act(10,"member-transition",transition),
        act(11,"assertion",{"finding":standing.fnd("demo.atomic.gated",standing.GATED_FACT,20)}),
        act(12,"assertion",{"finding":standing.fnd("demo.atomic.closed",standing.GATE_FACT,True)}),
        standing.retraction(13,"demo.atomic.gated"),
        act(13,"entity-superseded",{"entity_id":"demo-corp-a"}),
        act(14,"entity-superseded",{"entity_id":"demo-corp-a"})]
    outcomes = []
    with findings.fold_session() as fold:
        state = findings.project(deepcopy(tuple(accepted)),registry)
        for entry in attempts:
            with findings.fold_session(full_rebuild=True):
                expected,_ = _outcome(lambda: findings.project(
                    deepcopy(tuple(accepted+[entry])), registry, full_rebuild=True
                ))
            before = _state_bytes(state)
            actual, successor = _outcome(lambda: fold.step(state, deepcopy(entry), registry))
            assert actual == expected
            outcomes.append(actual[0])
            if successor is not None:
                state = successor
                accepted.append(entry)
            else:
                assert _state_bytes(state) == before
            _assert_private(state)
    assert outcomes == ["refused","accepted","accepted","accepted","accepted","refused","accepted","refused"]


def _random_entry(rng: random.Random, seed: int, step: int, index: int,
                  state: findings.FindingState, bundle: dict[str, Any]) -> dict[str, Any]:
    choice = rng.randrange(9)
    live = [key for key,life in state.fact_state.entities.items()
            if life.status == "current" and life.entity["kind"] == "demo.counterparty"]
    family_key,horizon_id = next(iter(state.horizon_state.current_by_chain.items()))
    family = dict(id=family_key[0],version=family_key[1])
    scope = dict(family_key[2])
    if choice == 0 and len(live) < 9:
        return act(index,"entity-introduced",{"entity":demo_entity(f"demo-s{seed}-e{step},right=demo-c","Demo")})
    if choice == 1:
        payload: dict[str, Any] = dict(entity_id=rng.choice(list(state.fact_state.entities)))
        if rng.randrange(2):
            payload["replacement"] = demo_entity(f"demo-s{seed}-replacement{step}","Demo")
        return act(index,"entity-superseded",payload)
    if choice == 2:
        revised = deepcopy(bundle)
        for ft in revised["fact_types"]:
            ft["identity_keys"][-1]["values"] = rng.choice((["z","a","z"],["a","z"],["z"]))
            ft["nature"] = rng.choice(("elective","determinable"))
        if rng.randrange(2):
            revised["fact_types"].reverse()
        return act(index,"bundle-adoption",{"bundle":revised})
    if choice == 3:
        target = rng.choice(list(state.findings)) if state.findings else "demo.absent-finding"
        return standing.retraction(index,target)
    if choice == 4:
        members = [row for row in facts._project_fact_lattice(state.fact_state).values() if row.fact_type_id == standing.MEMBER]
        if members and rng.randrange(3):
            selected = rng.choice(members)
            member = dict(action="assert",finding=standing.fnd(f"demo-s{seed}-member{step}",selected.fact_id,rng.randrange(100)))
        else:
            known = [f["fact_id"] for f in state.findings.values() if f["fact_id"].startswith(standing.MEMBER+"|")]
            member = dict(action="remove",fact_id=rng.choice(known) if known else "demo.absent|period=2025")
        return act(index,"member-transition",dict(family=family,scope=scope,member=member,
            successor=dict(id=f"demo-s{seed}-h{step}",predecessor=horizon_id if rng.randrange(5) else "demo.stale")))
    if choice == 5:
        new_family = dict(id=family["id"],version="v"+str(int(family["version"][1:])+1))
        return act(index,"family-handover",dict(
            predecessor=dict(family=family,scope=scope,horizon_id=horizon_id),
            successor=dict(family=new_family,scope=scope,horizon_id=f"demo-s{seed}-handover{step}")))
    if choice == 6:
        return act(index,"migration-adoption",{"migration":deepcopy(standing.MIGRATION)})
    candidates = [row for row in facts._project_fact_lattice(state.fact_state).values() if row.fact_type_id != standing.MEMBER]
    selected = rng.choice(candidates)
    schema = state.fact_state.fact_types[selected.fact_type_id]["value_schema"]
    value = rng.choice(schema["enum"]) if "enum" in schema else bool(rng.randrange(2)) if schema.get("type") == "boolean" else rng.randrange(100)
    finding_id = rng.choice(list(state.findings)) if state.findings and rng.randrange(8) == 0 else f"demo-s{seed}-finding{step}"
    return act(index,"assertion",{"finding":standing.fnd(finding_id,selected.fact_id,value)})


# Actual appliers and full replay after each attempt form an integration test.
@pytest.mark.live
@pytest.mark.parametrize("seed", [7,103,20261104,93017,414141])
def test_seeded_admitted_and_refused_histories_match_full_rebuild(seed: int) -> None:
    rng = random.Random(seed)
    registry = _registry()
    registry.family_member_predicates.add(standing.MEMBER)
    cross = deepcopy(demo_bundle()["fact_types"][0])
    cross["id"] = "demo.random.cross"
    cross["identity_keys"] = [dict(name="left",kind="entity",entity_kind="demo.counterparty"),
        dict(name="right",kind="entity",entity_kind="demo.counterparty"),
        dict(name="period",kind="literal",values=["z","a","z"])]
    successor_type = dict(deepcopy(cross),id="demo.random.successor")
    bundle = dict(schema="bundle.v1",id="demo.random.bundle",label="Demo",fact_types=[cross,successor_type])
    accepted = deepcopy(standing.base_acts()) + [act(7,"bundle-adoption",{"bundle":bundle}),
        act(8,"horizon-genesis",{"family":standing.FAMILY,"scope":standing.FAMILY_SCOPE,"horizon_id":"demo.random.h0"})]
    admitted: Counter[str] = Counter()
    refused: Counter[str] = Counter()
    with findings.fold_session() as fold:
        state = findings.project(deepcopy(tuple(accepted)),registry)
        for step in range(90):
            entry = _random_entry(rng,seed,step,len(accepted),state,bundle)
            with findings.fold_session(full_rebuild=True):
                expected,_ = _outcome(lambda: findings.project(
                    deepcopy(tuple(accepted+[entry])), registry, full_rebuild=True
                ))
            actual,successor = _outcome(lambda: fold.step(state, deepcopy(entry), registry))
            assert actual == expected, (seed,step,entry["kind"])
            if successor is not None:
                state = successor
                accepted.append(entry)
                admitted[entry["kind"]] += 1
            else:
                refused[entry["kind"]] += 1
            _assert_private(state)
            if step in {0, 45, 89}:
                _assert_reference_serializer(state, registry)
    assert sum(admitted.values()) + sum(refused.values()) == 90
    assert sum(admitted.values()) > 0 and sum(refused.values()) > 0
    assert admitted["bundle-adoption"] and admitted["family-handover"]
    assert refused["migration-adoption"] and refused["entity-superseded"]
