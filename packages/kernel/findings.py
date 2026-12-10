"""Evidence and asserted findings.

Track 4 keeps Article 1's boundary explicit: evidence is source-flavor
provenance for findings, never a parent or identity source. Assertion
acts create immutable finding citizens; evidence replacement changes a
derived evidentiary-standing view without rewriting findings.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Mapping, Self

from packages.kernel import json_schema

from packages.kernel import facts, horizons
from packages.kernel.schema_registry import SchemaRegistry

EVIDENCE_SCHEMA = "evidence.v1"
FINDING_SCHEMA = "finding.v1"
CONTRIBUTION_SCHEMA = "contribution.v1"
ADMITTED_FINDING_SCHEMAS = frozenset({FINDING_SCHEMA})


class FindingModelError(Exception):
    """An evidence or assertion act is semantically inadmissible."""


# Named refusal code for a migration artifact declaring
# ``resolution_policy.policy == "resolved-required"`` (ADR-0072 Decision 4):
# adoption refuses while any predecessor fact this migration would retire --
# live or withdrawn -- last recorded a nonzero value. The one currently
# accepted way to resolve a nonzero claim is a same-identity correction to a
# genuinely zero value (the predecessor fact type's own declared
# ``supersession.policy: "free"``); a withdrawal (however it is annotated)
# never resolves a nonzero claim on its own -- it only matters for a claim
# whose last recorded value was already zero. Generic kernel mechanism,
# opt-in per artifact -- no fact-type id is hardcoded here.
MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM = "MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM"


def _copy_json(value: Any) -> Any:
    """Detach plain JSON containers while preserving keys and scalar values."""
    if isinstance(value, dict):
        return {key: _copy_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_json(item) for item in value]
    return value


class _CitizenRecord(Mapping[str, Any]):
    """Own the ordered JSON body and detach mutable values on read."""

    __slots__ = ()
    _body: Mapping[str, Any]

    def __getitem__(self, key: str) -> Any:
        return _copy_json(self._body[key])

    def get(self, key: str, default: Any = None) -> Any:
        try:
            value = self._body[key]
        except KeyError:
            return default
        return _copy_json(value)

    def __iter__(self) -> Iterator[str]:
        return iter(self._body)

    def __len__(self) -> int:
        return len(self._body)

    def __repr__(self) -> str:
        return repr(dict(self._body))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _CitizenRecord):
            return self._body == other._body
        return super().__eq__(other)

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _memo: dict[int, Any]) -> Self:
        return self

    def to_json(self) -> dict[str, Any]:
        return {key: _copy_json(value) for key, value in self._body.items()}


@dataclass(frozen=True, slots=True, eq=False, repr=False, init=False)
class FindingRecord(_CitizenRecord):
    """An admitted finding with its currency inputs parsed once."""

    _body: Mapping[str, Any]
    fact_id: str
    pinned_finding_ids: tuple[str, ...]

    def __init__(self, body: Mapping[str, Any]) -> None:
        object.__setattr__(self, "_body", MappingProxyType({
            key: _copy_json(value) for key, value in body.items()
        }))
        object.__setattr__(self, "fact_id", body["fact_id"])
        object.__setattr__(self, "pinned_finding_ids", tuple(body.get("pins", {}).get("finding_ids", ())))


@dataclass(frozen=True, slots=True, eq=False, repr=False, init=False)
class EvidenceRecord(_CitizenRecord):
    """An admitted evidence citizen with opaque JSON content."""

    _body: Mapping[str, Any]
    kind: str | None

    def __init__(self, body: Mapping[str, Any]) -> None:
        object.__setattr__(self, "_body", MappingProxyType({
            key: _copy_json(value) for key, value in body.items()
        }))
        object.__setattr__(self, "kind", body.get("kind"))


@dataclass(frozen=True, slots=True, init=False)
class EvidenceLifecycle:
    """Derived lifecycle for one evidence citizen."""

    evidence: EvidenceRecord
    status: str
    successor_id: str | None = None

    def __init__(
        self, evidence: Mapping[str, Any], status: str, successor_id: str | None = None
    ) -> None:
        if not isinstance(evidence, EvidenceRecord):
            evidence = EvidenceRecord(evidence)
        object.__setattr__(self, "evidence", evidence)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "successor_id", successor_id)


@dataclass(frozen=True)
class EvidenceReferenceStanding:
    """How one finding's evidence reference stands in current state."""

    evidence_id: str
    status: str
    successor_id: str | None = None


@dataclass(frozen=True)
class FindingStanding:
    """A finding plus derived standing of the evidence it cited."""

    finding: dict[str, Any]
    evidence: tuple[EvidenceReferenceStanding, ...]


class _FindingRecords(dict[str, FindingRecord]):
    """An ordered fold collection whose rows have already been parsed."""

    __slots__ = ()


@dataclass(frozen=True, slots=True, init=False)
class FindingState:
    """Fold state for evidence, asserted findings, and horizon chains."""

    fact_state: facts.KernelState = field(default_factory=facts.initial_state)
    evidence: dict[str, EvidenceLifecycle] = field(default_factory=dict)
    findings: dict[str, FindingRecord] = field(default_factory=_FindingRecords)
    # Contribution citizens (ADR-0032): provenance anchors, never standing edges.
    contributions: dict[str, dict[str, Any]] = field(default_factory=dict)
    horizon_state: horizons.HorizonState = field(default_factory=horizons.initial_state)
    # Facts whose member standing was withdrawn by a member-transition
    # remove/reclassify. Withdrawal is a displacement *root* over the
    # fact's findings (like correction), never a new edge kind.
    withdrawn_fact_ids: frozenset[str] = frozenset()
    # Fact id -> horizon at which the member was removed. A later fresh
    # assertion can restore membership only along this recorded successor
    # lineage; unrelated family/scope chains cannot clear the marker.
    withdrawal_horizons: dict[str, str] = field(default_factory=dict)
    # Withdrawn fact_id -> the fact_id the removing member-transition named
    # (via act-member-transition.v3's optional ``corresponds_to_fact_id``)
    # as whatever took over its computational role. Recorded for historical
    # completeness whenever a v3-shaped removal names one -- v3 remains
    # accepted, immutable published history -- but no migration-adoption
    # check consults this map for authority: a real, current correspondence
    # is not sufficient to establish that a nonzero claim's role actually
    # transferred, so a nonzero legacy claim always blocks migration
    # regardless of what this map holds.
    withdrawal_correspondence: dict[str, str] = field(default_factory=dict)
    # Presented successor claims produced by a migration-adoption act.
    # Each is an input to a later user assertion; nothing here writes a
    # successor finding (ADR-0025 decision 7, finding half only).
    presented_successor_claims: tuple[dict[str, Any], ...] = ()
    # Findings whose current support was ended by a finding-retracted act.
    # Retraction is a displacement *root* over exactly the named finding
    # (like correction and member withdrawal), never a new edge kind and
    # never a fact-level state: the stable fact keeps its identity and can
    # be answered again by a later assertion carrying a new finding id.
    retracted_finding_ids: frozenset[str] = frozenset()
    # Retracted finding_id -> the act_id of the finding-retracted act that
    # retracted it. ``DisplacementReason.by`` names that act, which is also
    # the attribution path: the act envelope carries the actor and time.
    # Parallel to ``withdrawal_correspondence``: a second, narrower map
    # beside the membership set it annotates, never a second currency model.
    retraction_acts: dict[str, str] = field(default_factory=dict)

    def __init__(
        self,
        fact_state: facts.KernelState | None = None,
        evidence: dict[str, EvidenceLifecycle] | None = None,
        findings: Mapping[str, Mapping[str, Any]] | None = None,
        contributions: dict[str, dict[str, Any]] | None = None,
        horizon_state: horizons.HorizonState | None = None,
        withdrawn_fact_ids: frozenset[str] = frozenset(),
        withdrawal_horizons: dict[str, str] | None = None,
        withdrawal_correspondence: dict[str, str] | None = None,
        presented_successor_claims: tuple[dict[str, Any], ...] = (),
        retracted_finding_ids: frozenset[str] = frozenset(),
        retraction_acts: dict[str, str] | None = None,
    ) -> None:
        if isinstance(findings, _FindingRecords):
            records = findings
        else:
            records = _FindingRecords(
                (key, row if isinstance(row, FindingRecord) else FindingRecord(row))
                for key, row in (findings or {}).items()
            )
        set_field = object.__setattr__
        set_field(self, "fact_state", facts.initial_state() if fact_state is None else fact_state)
        set_field(self, "evidence", {} if evidence is None else evidence)
        set_field(self, "findings", records)
        set_field(self, "contributions", {} if contributions is None else contributions)
        set_field(self, "horizon_state", horizons.initial_state() if horizon_state is None else horizon_state)
        set_field(self, "withdrawn_fact_ids", withdrawn_fact_ids)
        set_field(self, "withdrawal_horizons", {} if withdrawal_horizons is None else withdrawal_horizons)
        set_field(self, "withdrawal_correspondence", {} if withdrawal_correspondence is None else withdrawal_correspondence)
        set_field(self, "presented_successor_claims", presented_successor_claims)
        set_field(self, "retracted_finding_ids", retracted_finding_ids)
        set_field(self, "retraction_acts", {} if retraction_acts is None else retraction_acts)

    def _transition(
        self,
        *,
        fact_state: facts.KernelState | None = None,
        evidence: dict[str, EvidenceLifecycle] | None = None,
        findings: dict[str, FindingRecord] | None = None,
        contributions: dict[str, dict[str, Any]] | None = None,
        horizon_state: horizons.HorizonState | None = None,
        withdrawn_fact_ids: frozenset[str] | None = None,
        withdrawal_horizons: dict[str, str] | None = None,
        withdrawal_correspondence: dict[str, str] | None = None,
        presented_successor_claims: tuple[dict[str, Any], ...] | None = None,
        retracted_finding_ids: frozenset[str] | None = None,
        retraction_acts: dict[str, str] | None = None,
    ) -> FindingState:
        """Share unchanged fields and carry explicit empty replacements through."""
        return FindingState(
            fact_state=self.fact_state if fact_state is None else fact_state,
            evidence=self.evidence if evidence is None else evidence,
            findings=self.findings if findings is None else findings,
            contributions=self.contributions if contributions is None else contributions,
            horizon_state=self.horizon_state if horizon_state is None else horizon_state,
            withdrawn_fact_ids=(
                self.withdrawn_fact_ids if withdrawn_fact_ids is None else withdrawn_fact_ids
            ),
            withdrawal_horizons=(
                self.withdrawal_horizons if withdrawal_horizons is None else withdrawal_horizons
            ),
            withdrawal_correspondence=(
                self.withdrawal_correspondence
                if withdrawal_correspondence is None else withdrawal_correspondence
            ),
            presented_successor_claims=(
                self.presented_successor_claims
                if presented_successor_claims is None else presented_successor_claims
            ),
            retracted_finding_ids=(
                self.retracted_finding_ids if retracted_finding_ids is None else retracted_finding_ids
            ),
            retraction_acts=self.retraction_acts if retraction_acts is None else retraction_acts,
        )


def initial_state() -> FindingState:
    return FindingState()


def current_evidence_ids(state: FindingState) -> set[str]:
    """The single source of evidence currency; currency views reuse it."""
    return {
        evidence_id
        for evidence_id, lifecycle in state.evidence.items()
        if lifecycle.status == "current"
    }


def _evidence_is_current(state: FindingState, evidence_id: str) -> bool:
    lifecycle = state.evidence.get(evidence_id)
    return lifecycle is not None and lifecycle.status == "current"


def _validate_evidence(evidence: dict[str, Any], registry: SchemaRegistry) -> None:
    registry.validate(EVIDENCE_SCHEMA, evidence)


def apply_evidence_submitted(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    evidence = payload["evidence"]
    _validate_evidence(evidence, registry)
    evidence_id = evidence["id"]
    if evidence_id in state.evidence:
        raise FindingModelError(f"evidence already exists: {evidence_id}")
    lifecycles = dict(state.evidence)
    lifecycles[evidence_id] = EvidenceLifecycle(evidence=evidence, status="current")
    return state._transition(evidence=lifecycles)


def apply_evidence_replaced(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    evidence_id = payload["evidence_id"]
    lifecycles = dict(state.evidence)
    existing = lifecycles.get(evidence_id)
    if existing is None:
        raise FindingModelError(f"unknown evidence: {evidence_id}")
    if existing.status != "current":
        raise FindingModelError(f"evidence is not current: {evidence_id}")

    replacement = payload.get("replacement")
    successor_id: str | None = None
    if replacement is not None:
        _validate_evidence(replacement, registry)
        successor_id = replacement["id"]
        if successor_id == evidence_id:
            raise FindingModelError("replacement evidence must have a new id")
        if successor_id in lifecycles:
            raise FindingModelError(f"evidence already exists: {successor_id}")
        lifecycles[successor_id] = EvidenceLifecycle(
            evidence=replacement, status="current"
        )

    lifecycles[evidence_id] = EvidenceLifecycle(
        evidence=existing.evidence,
        status="replaced" if successor_id is not None else "withdrawn",
        successor_id=successor_id,
    )
    return state._transition(evidence=lifecycles)


_NO_CURRENT_VALUE = object()


def _compute_view(state: FindingState) -> Any:
    """Deferred import: ``currency`` reads ``FindingState`` at module scope,
    so importing it there would close an import cycle. This is the one
    admission-side entry point that pays for a full projection when no
    caller has already computed one for this exact state (ADR-0073
    Decision 5, substrate unit)."""
    from packages.kernel.currency import compute_currency

    return compute_currency(state)


def _admission_view_if_declared(
    state: FindingState, registry: SchemaRegistry
) -> Any:
    """Compute one shared ``CurrencyView`` for this successor state, but
    only when at least one of the four reused enforcers has something
    declared to check.

    Every enforcer below still resolves its own view lazily if it is
    handed ``None`` (so nothing here is load-bearing for correctness);
    this exists purely so ``apply_assertion``/``apply_member_transition``
    pay for the closure walk once per admission rather than once per
    enforcer per fact id, and pay nothing at all for a registry that
    declares no subset, companion-presence, companion-equality, or
    declaration/signal relation - most kernel-only tests and any content
    that never installs the domain maps.
    """
    if (
        getattr(registry, "subset_invariant_pairs", None)
        or getattr(registry, "companion_presence_pairs", None)
        or getattr(registry, "companion_equality_pairs", None)
        or getattr(registry, "declaration_signal_contradictions", None)
    ):
        return _compute_view(state)
    return None


def _current_value_for_fact(
    state: FindingState, fact_id: str, view: Any = None
) -> Any:
    """The current value answering one fact, or a sentinel if none is current.

    The single source of current standing: this reads ``compute_currency``'s
    full displacement closure, the only projection that knows about
    correction, member withdrawal, migration supersession, entity
    supersession, and retraction alike (ADR-0073 Decision 5). A second,
    narrower rule used to mirror only correction, withdrawal, and
    retraction here directly; unifying is exactly this milestone's
    substrate unit, so there is now one path.

    ``view`` lets a caller that is checking several fact ids against the
    same successor state (an admission enforcer walking a declared pair,
    or several pairs in one admission) pass its own already-computed
    ``CurrencyView`` in, so the closure is walked once per admission
    rather than once per fact-id lookup. Omitting it computes one fresh
    for this exact ``state`` -- correct for a single lookup (as the test
    corpus's direct calls use it), and the right default so no caller is
    ever silently wrong for lack of a view to pass.
    """
    if view is None:
        view = _compute_view(state)
    latest_id: str | None = None
    latest_value: Any = _NO_CURRENT_VALUE
    for finding_id, existing in state.findings.items():
        if existing.fact_id == fact_id:
            latest_id = finding_id
            latest_value = existing["value"]
    if latest_id is None or latest_id not in view.current_finding_ids:
        return _NO_CURRENT_VALUE
    return latest_value


def _enforce_closed_on_attestation(
    state: FindingState,
    finding: Mapping[str, Any],
    fact: facts.Fact,
    fact_type: facts.FactTypeDeclaration,
    view: Any = None,
) -> None:
    """ADR-0041 Decision §4: reject correction once the named gate closure
    fact is currently attested ``true``; permit otherwise (false, absent,
    or the gate fact type carrying no current finding at all).

    The gate fact's identity is resolved by projecting the already-answered
    fact's own key bindings onto the gate fact type's declared identity-key
    names (the same scope-projection ADR-0016's family-subtotal/closure-claim
    pattern already performs) - reusing ``_current_value_for_fact``, the
    single current-standing reader (ADR-0073 Decision 5), so
    horizon succession (ADR-0017 decision 5) reopens correction exactly as
    it already reopens closure-backed derived results: a horizon successor
    projects a distinct gate fact id with no recorded finding of its own,
    which reads as absent (permitted) here without any new mechanism.

    ADR-0041 leaves the exact scope-matching algorithm "Not Decided" for
    cases where key names are not shared; this implements the narrowest
    case it does settle - the gate fact type's identity-key names must all
    be present, by name, among the already-answered fact's own keys. A gate
    fact type naming a key the gated fact type does not carry is a content
    configuration error, rejected explicitly rather than silently permitted.
    """
    gate_fact_type_id = fact_type.supersession_gate
    assert gate_fact_type_id is not None  # Required by the closed-on-attestation policy.
    gate_fact_type = state.fact_state.fact_types.get(gate_fact_type_id)
    if gate_fact_type is None:
        raise FindingModelError(
            f"finding {finding['id']}: fact {fact.fact_id} is gated on "
            f"undeclared fact type {gate_fact_type_id!r}"
        )
    own_keys = dict(fact.keys)
    gate_keys: list[tuple[str, str]] = []
    for key in gate_fact_type.identity_keys:
        name = key.name
        if name not in own_keys:
            raise FindingModelError(
                f"finding {finding['id']}: cannot project fact {fact.fact_id} "
                f"onto gate fact type {gate_fact_type_id!r}: identity key "
                f"{name!r} is not among {fact.fact_type_id}'s own identity keys"
            )
        gate_keys.append((name, own_keys[name]))
    gate_fact_id = facts.fact_id_for(gate_fact_type_id, tuple(gate_keys))
    gate_value = _current_value_for_fact(state, gate_fact_id, view)
    if gate_value is True:
        raise FindingModelError(
            f"finding {finding['id']}: fact {fact.fact_id} is governed by "
            f"supersession policy 'closed-on-attestation'; gate "
            f"{gate_fact_id} is currently attested true, which does not "
            f"permit correction here"
        )


def _enforce_subset_invariants(
    state: FindingState,
    registry: SchemaRegistry,
    touched_fact_ids: tuple[str, ...],
    view: Any = None,
) -> None:
    """Enforce every domain-declared subset invariant a touched fact reaches.

    A subset invariant pairs a subordinate fact type to a dominant one
    (``registry.subset_invariant_pairs``, e.g. ADR-0035 decision 4: 1099-DIV
    box 1b <= box 1a for the same statement). Both facts share every
    identity-key binding but the fact type id, so the fact id's key suffix
    (everything after the first ``|``) names "the same statement" without
    any domain knowledge here. Enforcement runs against the fully-updated
    successor state so it sees the touched act's own change plus every
    prior admission in the same fold - including same-batch ordering: a
    dominant fact admitted after its subordinate in one contribution batch
    is already recorded by the time the subordinate's check (or a later
    re-check triggered by the dominant admission) runs, because each act
    folds sequentially and this check runs on the resulting state, not a
    stale snapshot. A violating pair is never recorded: this function
    raises before the caller ever observes the successor state.
    """
    pairs = getattr(registry, "subset_invariant_pairs", None)
    if not pairs:
        return
    if view is None:
        view = _compute_view(state)
    reverse_pairs = {dominant: subordinate for subordinate, dominant in pairs.items()}
    checked: set[tuple[str, str]] = set()
    for fact_id in touched_fact_ids:
        if "|" not in fact_id:
            continue
        fact_type_id, suffix = fact_id.split("|", 1)
        subordinate_type = fact_type_id if fact_type_id in pairs else reverse_pairs.get(fact_type_id)
        if subordinate_type is None:
            continue
        dominant_type = pairs[subordinate_type]
        key = (subordinate_type, suffix)
        if key in checked:
            continue
        checked.add(key)
        subordinate_id = f"{subordinate_type}|{suffix}"
        dominant_id = f"{dominant_type}|{suffix}"
        subordinate_value = _current_value_for_fact(state, subordinate_id, view)
        if subordinate_value is _NO_CURRENT_VALUE:
            continue
        dominant_value = _current_value_for_fact(state, dominant_id, view)
        if dominant_value is _NO_CURRENT_VALUE:
            raise FindingModelError(
                f"subset invariant violated: {subordinate_id} is current "
                f"({subordinate_value!r}) but {dominant_id} has no current value; "
                f"rejected, not recorded"
            )
        if subordinate_value > dominant_value:
            raise FindingModelError(
                f"subset invariant violated: current value of {subordinate_id} "
                f"({subordinate_value!r}) exceeds current value of {dominant_id} "
                f"({dominant_value!r}); rejected, not recorded"
            )



def _companion_list(pairs: dict[str, Any], subordinate_type: str) -> list[str]:
    """Normalize one subordinate's companion entry to a list of fact-type ids.

    Domain maps may declare a single companion string or a list of companions
    (box-7 requires both box-8 and same-statement box-1a). Empty entries are
    ignored.
    """
    raw = pairs.get(subordinate_type)
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, (list, tuple)):
        return [item for item in raw if isinstance(item, str) and item]
    return []


_COMPANION_DECLARATION_KEYS = frozenset({"presence_pairs", "value_domains"})


def _validated_companion_declaration(
    key: tuple[str, str], declaration: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return one package's (presence_pairs, value_domains), or refuse.

    Fail closed: a malformed declaration must not silently fall back to the
    global maps, which would admit or refuse differently from what the
    package declared.
    """
    if not isinstance(declaration, dict) or not set(declaration) <= _COMPANION_DECLARATION_KEYS:
        raise FindingModelError(
            f"companion declaration for package {key[0]} {key[1]} is malformed; "
            f"expected a mapping with only {sorted(_COMPANION_DECLARATION_KEYS)}"
        )
    pairs = declaration.get("presence_pairs", {})
    domains = declaration.get("value_domains", {})
    if not isinstance(pairs, dict) or not isinstance(domains, dict):
        raise FindingModelError(
            f"companion declaration for package {key[0]} {key[1]} is malformed; "
            "presence_pairs and value_domains must be mappings"
        )
    return pairs, domains


def companion_registry_for_package(
    registry: SchemaRegistry, package_key: tuple[str, str] | None
) -> SchemaRegistry:
    """The registry whose companion maps are those of one adopted package.

    ADR-0082. A shallow copy of ``registry`` whose ``companion_presence_pairs``
    and ``companion_value_domains`` are the global maps overlaid with the
    package's declaration: a pair entry replaces the global entry for that
    subordinate (``None`` removes it); a domain entry replaces the global
    domain for that companion type (``None`` removes the restriction, leaving
    the fact type's ``value_schema``). A package with no declaration, or no
    package, yields the global maps unchanged. The copy is marked fixed so a
    projection over it does not resolve a package again. The shared registry
    is never mutated.
    """
    scoped = copy.copy(registry)
    scoped.companion_scope_fixed = True
    declarations = getattr(registry, "package_companion_declarations", None) or {}
    if package_key is None or package_key not in declarations:
        return scoped
    pairs_over, domains_over = _validated_companion_declaration(
        package_key, declarations[package_key]
    )
    pairs = dict(registry.companion_presence_pairs)
    for subordinate, companion in pairs_over.items():
        if companion is None:
            pairs.pop(subordinate, None)
        else:
            pairs[subordinate] = companion
    domains = dict(getattr(registry, "companion_value_domains", None) or {})
    for companion_type, allowed in domains_over.items():
        if allowed is None:
            domains.pop(companion_type, None)
        else:
            domains[companion_type] = frozenset(allowed)
    scoped.companion_presence_pairs = pairs
    scoped.companion_value_domains = domains
    return scoped


def package_in_force(acts: Any) -> tuple[str, str] | None:
    """The package a log's own adoption acts put in force, or ``None``.

    ADR-0082: among ``package-adoption`` acts, the one with the greatest
    ``revision`` (the later act on a tie). A log with no adoption act has no
    package in force. The live run does not use this: it passes the package
    its resolver selected (scope, user and workspace revision).
    """
    best: tuple[int, int, tuple[str, str]] | None = None
    for position, act in enumerate(acts):
        if act.get("kind") != "package-adoption":
            continue
        payload = act.get("payload")
        if not isinstance(payload, dict):
            continue
        package = payload.get("package")
        revision = payload.get("revision")
        if (
            not isinstance(package, dict)
            or not isinstance(package.get("id"), str)
            or not isinstance(package.get("version"), str)
            or not isinstance(revision, int)
        ):
            continue
        rank = (revision, position)
        if best is None or rank >= best[:2]:
            best = (revision, position, (package["id"], package["version"]))
    return best[2] if best is not None else None


def companion_registry_in_force(acts: Any, registry: SchemaRegistry) -> SchemaRegistry:
    """The registry to fold ``acts`` over: the package in force picks the maps.

    Returns ``registry`` itself, with no work, unless the registry carries
    per-package companion declarations and has not already been fixed to one
    package. Earlier packages (and logs without an adoption act) therefore
    see exactly the global maps.
    """
    if getattr(registry, "companion_scope_fixed", False):
        return registry
    if not getattr(registry, "package_companion_declarations", None):
        return registry
    return companion_registry_for_package(registry, package_in_force(acts))


def _enforce_companion_presence(
    state: FindingState,
    registry: SchemaRegistry,
    touched_fact_ids: tuple[str, ...],
    view: Any = None,
) -> None:
    """Enforce every domain-declared companion-presence pair a touched fact reaches.

    A companion-presence pair maps a subordinate member fact type to one or
    more companion fact types (``registry.companion_presence_pairs``). Both
    share every identity-key binding but the fact type id, so the fact id's
    key suffix names the same logical statement without domain knowledge
    here. A current subordinate without a current companion is rejected.
    Optional ``registry.companion_value_domains`` may restrict companion
    values (e.g. box-13 absence/zero); otherwise value domains are left to
    the companion fact type's ``value_schema``. Enforcement runs against the
    fully-updated successor state so same-batch ordering is visible, matching
    ``_enforce_subset_invariants``.
    """
    pairs = getattr(registry, "companion_presence_pairs", None)
    if not pairs:
        return
    if view is None:
        view = _compute_view(state)
    value_domains = getattr(registry, "companion_value_domains", None) or {}
    reverse_pairs: dict[str, str] = {}
    for subordinate, companions in pairs.items():
        for companion in _companion_list(pairs, subordinate):
            # Last subordinate wins for reverse touch of a multi-used companion
            # type; enforcement still re-derives the full companion list from
            # the subordinate when the subordinate is current.
            reverse_pairs[companion] = subordinate
    checked: set[tuple[str, str, str]] = set()
    for fact_id in touched_fact_ids:
        if "|" not in fact_id:
            continue
        fact_type_id, suffix = fact_id.split("|", 1)
        subordinate_type = (
            fact_type_id if fact_type_id in pairs else reverse_pairs.get(fact_type_id)
        )
        if subordinate_type is None:
            continue
        companions = _companion_list(pairs, subordinate_type)
        if not companions:
            continue
        subordinate_id = f"{subordinate_type}|{suffix}"
        subordinate_value = _current_value_for_fact(state, subordinate_id, view)
        if subordinate_value is _NO_CURRENT_VALUE:
            # Companion alone may stand; the bounded consumer requires both.
            continue
        for companion_type in companions:
            key = (subordinate_type, companion_type, suffix)
            if key in checked:
                continue
            checked.add(key)
            companion_id = f"{companion_type}|{suffix}"
            companion_value = _current_value_for_fact(state, companion_id, view)
            if companion_value is _NO_CURRENT_VALUE:
                raise FindingModelError(
                    f"companion presence violated: {subordinate_id} is current "
                    f"({subordinate_value!r}) but {companion_id} has no current value; "
                    f"rejected, not recorded"
                )
            allowed = value_domains.get(companion_type)
            if allowed is not None and companion_value not in allowed:
                raise FindingModelError(
                    f"companion presence violated: {companion_id} is current with "
                    f"value {companion_value!r}; admitted domain is {sorted(allowed, key=repr)}; "
                    f"rejected, not recorded"
                )


def _enforce_companion_equalities(
    state: FindingState,
    registry: SchemaRegistry,
    touched_fact_ids: tuple[str, ...],
    view: Any = None,
) -> None:
    """Enforce domain-declared same-statement numeric equality at admission.

    Equality is a source-admission invariant, not a derivation-pin concern.
    Both fact types share the identity-key suffix; a current subordinate with
    no current companion is left to the companion-presence rule, while a
    present unequal companion rejects the whole admission before execution.
    """
    pairs = getattr(registry, "companion_equality_pairs", None)
    if not pairs:
        return
    if view is None:
        view = _compute_view(state)
    reverse_pairs = {companion: subordinate for subordinate, companion in pairs.items()}
    checked: set[tuple[str, str]] = set()
    for fact_id in touched_fact_ids:
        if "|" not in fact_id:
            continue
        fact_type_id, suffix = fact_id.split("|", 1)
        subordinate_type = fact_type_id if fact_type_id in pairs else reverse_pairs.get(fact_type_id)
        if subordinate_type is None:
            continue
        companion_type = pairs[subordinate_type]
        key = (subordinate_type, suffix)
        if key in checked:
            continue
        checked.add(key)
        subordinate_id = f"{subordinate_type}|{suffix}"
        companion_id = f"{companion_type}|{suffix}"
        subordinate_value = _current_value_for_fact(state, subordinate_id, view)
        companion_value = _current_value_for_fact(state, companion_id, view)
        if subordinate_value is _NO_CURRENT_VALUE or companion_value is _NO_CURRENT_VALUE:
            continue
        try:
            equal = subordinate_value == companion_value
        except Exception:
            equal = False
        if not equal:
            raise FindingModelError(
                f"companion equality violated: {subordinate_id} current value "
                f"{subordinate_value!r} does not equal {companion_id} current value "
                f"{companion_value!r}; rejected, not recorded"
            )


def _current_values_for_fact_type(
    state: FindingState, fact_type_id: str, view: Any = None
) -> dict[str, Any]:
    """Every currently-held finding's value for one fact type, keyed by fact id.

    Reads ``_current_value_for_fact`` per fact id -- the single source of
    current standing -- rather than a narrower mirror of it: this now sees
    a fact id displaced by entity supersession or migration supersession,
    not only correction, withdrawal, and retraction. Spans every distinct
    fact id of the given type (e.g. every 1099-DIV statement's own
    recorded-boxes finding), not one singular fact - a declaration fact
    type has exactly one fact id in practice, a per-statement recorded fact
    type may have several. ``view`` is threaded through unchanged so a
    caller checking several fact types against the same successor state
    pays for the closure walk once.
    """
    if view is None:
        view = _compute_view(state)
    prefix = f"{fact_type_id}|"
    fact_ids = {
        finding.fact_id
        for finding in state.findings.values()
        if finding.fact_id == fact_type_id or finding.fact_id.startswith(prefix)
    }
    values: dict[str, Any] = {}
    for fact_id in fact_ids:
        value = _current_value_for_fact(state, fact_id, view)
        if value is not _NO_CURRENT_VALUE:
            values[fact_id] = value
    return values


def _enforce_declaration_signal_contradictions(
    state: FindingState,
    registry: SchemaRegistry,
    touched_fact_ids: tuple[str, ...],
    view: Any = None,
) -> None:
    """Reject an admission making a declared value and a contributed signal
    both current (ADR-0038 decision 5: the bidirectional admission-locus
    contradiction interlock).

    Same posture and same fold-based same-batch guarantee as
    ``_enforce_subset_invariants``: each declared rule
    (``registry.declaration_signal_contradictions``) names a categorical
    declaration fact type/value and a recorded fact type whose per-instance
    value carries a named field that, non-null on any currently-held
    instance, raises the contradicting signal. Enforcement runs against the
    fully-updated successor state, so it sees the touched act's own change
    plus every prior admission in the same fold - including same-batch
    ordering, for the identical reason ``_enforce_subset_invariants``
    documents: each act folds sequentially and this check runs on the
    resulting state, not a stale snapshot. A violating pair is never
    recorded: this function raises before the caller ever observes the
    successor state.
    """
    rules = getattr(registry, "declaration_signal_contradictions", None)
    if not rules:
        return
    if view is None:
        view = _compute_view(state)
    touched_types = {fact_id.split("|", 1)[0] for fact_id in touched_fact_ids}
    for rule in rules:
        declaration_type = rule["declaration_fact_type"]
        signal_type = rule["signal_fact_type"]
        if declaration_type not in touched_types and signal_type not in touched_types:
            continue
        declared_values = _current_values_for_fact_type(state, declaration_type, view)
        if rule["declaration_value"] not in declared_values.values():
            continue
        signal_values = _current_values_for_fact_type(state, signal_type, view)
        signal_field = rule.get("signal_field")
        if signal_field is None:
            # ADR-0050 decision 2/4: successor signal is a current non-null
            # box-2a family member value (numeric amount), not a residual
            # recorded-boxes field. Historical null/residual content must not
            # masquerade as the signal.
            raised = any(value is not None for value in signal_values.values())
            signal_desc = "non-null amount"
        else:
            raised = any(
                isinstance(value, dict) and value.get(signal_field) is not None
                for value in signal_values.values()
            )
            signal_desc = repr(signal_field)
        if raised:
            raise FindingModelError(
                f"declaration/signal contradiction: {declaration_type} is "
                f"currently {rule['declaration_value']!r} but a current "
                f"{signal_type} finding records {signal_desc}; "
                f"rejected, not recorded"
            )


class _CurrentLatticeHolder:
    """One projection's current lattice, anchored to its exact fact state."""

    def __init__(self) -> None:
        self._fact_state: facts.KernelState | None = None
        self._lattice: dict[str, facts.Fact] | None = None

    def for_state(self, fact_state: facts.KernelState) -> Mapping[str, facts.Fact]:
        private = facts._current_lattice_for_replay(fact_state)
        if private is not None:
            return private
        if self._fact_state is not fact_state:
            self._fact_state = fact_state
            self._lattice = facts.facts_of(fact_state)
        assert self._lattice is not None
        return self._lattice


def _validate_finding(
    state: FindingState,
    finding: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None = None,
) -> None:
    declared = finding.get("schema")
    if declared not in ADMITTED_FINDING_SCHEMAS:
        raise FindingModelError(
            f"finding names no admitted schema version: {declared!r}"
        )
    registry.validate(str(declared), finding)
    if "pins" in finding:
        # Human findings carry no derivation pins. contribution_id is a
        # separate provenance field (ADR-0032 Decision 2) and must never
        # ride pins.finding_ids — the sole derivation-edge surface.
        raise FindingModelError("derived finding pins are not admitted in the kernel yet")
    if finding["id"] in state.findings:
        raise FindingModelError(f"finding already exists: {finding['id']}")

    contribution_id = finding.get("contribution_id")
    if contribution_id is not None:
        contribution = state.contributions.get(contribution_id)
        if contribution is None:
            raise FindingModelError(
                f"finding {finding['id']} references unknown contribution: "
                f"{contribution_id}"
            )
        # ADR-0032 Decision 2: contribution.evidence_id must be a member of
        # the finding's evidence_ids (Article 1 channel retained + consistent).
        if contribution["evidence_id"] not in finding["evidence_ids"]:
            raise FindingModelError(
                f"finding {finding['id']}: contribution {contribution_id} "
                f"evidence_id {contribution['evidence_id']!r} is not a member of "
                f"evidence_ids {list(finding['evidence_ids'])}"
            )

    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    fact = lattice.get(finding["fact_id"])
    if fact is None:
        raise FindingModelError(f"finding references unknown fact: {finding['fact_id']}")
    fact_type = state.fact_state.fact_types[fact.fact_type_id]
    value_errors = json_schema.Validator(fact_type.value_schema_json()).errors(finding["value"])
    if value_errors:
        first = value_errors[0]
        raise FindingModelError(
            f"finding {finding['id']} value does not conform to "
            f"{fact_type.type_id}: {first.message}"
        )

    # Elective answers are constituted by choice; determinable answers
    # report the world (Ontology §2, basis; Article 3). The fact's
    # declared nature and the finding's basis must agree in both
    # directions, or an election could be "closed" by a report and a
    # worldly fact by fiat.
    elective_fact = fact.nature == "elective"
    elective_basis = finding["basis"] == "elective"
    if elective_fact and not elective_basis:
        raise FindingModelError(
            f"finding {finding['id']}: fact {fact.fact_id} is elective; "
            f"its answer is constituted by choice, not {finding['basis']}"
        )
    if elective_basis and not elective_fact:
        raise FindingModelError(
            f"finding {finding['id']}: fact {fact.fact_id} is determinable; "
            "an elective basis cannot constitute its answer"
        )

    # Correction is governed by the fact type's declared supersession
    # rules (Ontology §2, Supersession; ADR-0041). The vocabulary is
    # closed to three values, each a state predicate over data the
    # kernel already tracks - never an identity check.
    already_answered = any(
        existing.fact_id == fact.fact_id
        for existing in state.findings.values()
    )
    if already_answered:
        policy = fact_type.supersession_policy
        if policy == "closed-on-attestation":
            _enforce_closed_on_attestation(state, finding, fact, fact_type)
        elif policy != "free":
            # "locked" (ADR-0041 Decision §3): correction forbidden
            # unconditionally once any finding for this fact_id exists -
            # identical to the already_answered test just computed, so no
            # further state read is needed.
            raise FindingModelError(
                f"finding {finding['id']}: fact {fact.fact_id} is governed by "
                f"supersession policy '{policy}', which does not permit correction here"
            )

    if finding["basis"] == "documentary" and not finding["evidence_ids"]:
        raise FindingModelError(
            f"documentary finding {finding['id']} names no evidence"
        )
    for evidence_id in finding["evidence_ids"]:
        if not _evidence_is_current(state, evidence_id):
            raise FindingModelError(
                f"finding {finding['id']} references non-current evidence: "
                f"{evidence_id}"
            )


def apply_assertion(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    return _apply_assertion(state, payload, registry, None)


def _apply_assertion(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None,
) -> FindingState:
    finding = payload["finding"]
    _validate_finding(state, finding, registry, lattice_holder)

    # SC-R1: A predicate-matching member fact for an adopted family must not be admittable
    # through a plain assertion unless the fact is already currently a member of the family
    # (which represents a same-member correction, not a new membership transition).
    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    fact = lattice.get(finding["fact_id"])
    if fact and hasattr(registry, "family_member_predicates") and fact.fact_type_id in registry.family_member_predicates:
        fact_is_member = (
            any(f.fact_id == fact.fact_id for f in state.findings.values())
            and finding["fact_id"] not in state.withdrawn_fact_ids
        )
        if not fact_is_member:
            raise FindingModelError(
                f"cannot assert member fact {finding['fact_id']} through a plain assertion; "
                f"must use a member-transition instead"
            )

    findings = _FindingRecords(state.findings)
    findings[finding["id"]] = FindingRecord(finding)
    new_state = state._transition(findings=findings)
    _enforce_admission_invariants(new_state, registry, (finding["fact_id"],))
    return new_state


def apply_contribution(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    """Admit a contribution citizen (ADR-0032 Decision 1).

    A contribution is an immutable product event: no supersession, no
    withdrawal. It anchors later findings by id; it is not a standing edge.
    """
    contribution = payload["contribution"]
    registry.validate(CONTRIBUTION_SCHEMA, contribution)
    contribution_id = contribution["id"]
    if contribution_id in state.contributions:
        raise FindingModelError(f"contribution already exists: {contribution_id}")
    evidence_id = contribution["evidence_id"]
    if not _evidence_is_current(state, evidence_id):
        raise FindingModelError(
            f"contribution {contribution_id} references non-current evidence: "
            f"{evidence_id}"
        )
    contributions = dict(state.contributions)
    contributions[contribution_id] = contribution
    return state._transition(contributions=contributions)


def _horizon_entity(citizen: dict[str, Any]) -> dict[str, Any]:
    """Project a horizon citizen into the fact lattice as an entity record.

    Closure fact types key on ``kernel.family-horizon`` with an ordinary
    entity key, so the lattice individuates one closure fact per horizon
    and succession displaces it through the existing individuation edge
    (ADR-0017 decision 5). The entity record is a projection of the same
    act, not a second store.
    """
    family = citizen["family"]
    return {
        "schema": facts.ENTITY_SCHEMA,
        "id": citizen["id"],
        "kind": horizons.HORIZON_ENTITY_KIND,
        "label": f"Membership horizon for {family['id']} {family['version']}",
    }


def _introduce_horizon_entity(
    entities: dict[str, facts.EntityLifecycle], citizen: dict[str, Any]
) -> None:
    if citizen["id"] in entities:
        raise FindingModelError(
            f"horizon id collides with an existing entity: {citizen['id']}"
        )
    entities[citizen["id"]] = facts.EntityLifecycle(
        entity=_horizon_entity(citizen), status="current"
    )


def apply_horizon_genesis(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    horizon_state = horizons.apply_genesis(state.horizon_state, payload, registry)
    entities = dict(state.fact_state.entities)
    citizen = horizon_state.horizons[payload["horizon_id"]].horizon
    _introduce_horizon_entity(entities, citizen)
    return state._transition(
        horizon_state=horizon_state,
        fact_state=state.fact_state.with_entities(entities),
    )


def apply_family_handover(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    """Atomic family-version handover: retire predecessor and introduce successor."""
    horizon_state, pred_id, succ_id = horizons.apply_handover(
        state.horizon_state, payload, registry
    )

    pred_entity = state.fact_state.entities.get(pred_id)
    if pred_entity is None or pred_entity.status != "current":
        raise horizons.HorizonModelError("predecessor horizon is not current")

    if succ_id in state.fact_state.entities:
        raise horizons.HorizonModelError("horizon id already recorded")

    entities = dict(state.fact_state.entities)
    successor_citizen = horizon_state.horizons[succ_id].horizon
    _introduce_horizon_entity(entities, successor_citizen)
    entities[pred_id] = facts.EntityLifecycle(
        entity=pred_entity.entity,
        status="superseded",
        successor_id=succ_id,
    )

    return state._transition(
        horizon_state=horizon_state,
        fact_state=state.fact_state.with_entities(entities),
    )


def _withdraw_member_fact(state: FindingState, fact_id: str) -> frozenset[str]:
    if fact_id in state.withdrawn_fact_ids:
        raise FindingModelError(f"member fact already withdrawn: {fact_id}")
    if not any(
        finding["fact_id"] == fact_id for finding in state.findings.values()
    ):
        raise FindingModelError(
            f"member removal names a fact with no recorded finding: {fact_id}"
        )
    return state.withdrawn_fact_ids | {fact_id}


def member_restoration_is_on_removal_lineage(
    state: FindingState, payload: dict[str, Any]
) -> bool:
    """Whether a member-transition's predecessor descends from its removal.

    Horizon predecessor links remain authoritative across a legitimate family
    handover. Historical unrelated-chain transitions are still foldable, but
    this predicate lets ActLog reject writing one and lets the fold retain the
    active withdrawal marker.
    """
    member = payload.get("member", {})
    action = member.get("action")
    if action not in ("assert", "reclassify"):
        return True
    finding = member.get("finding")
    if not isinstance(finding, dict):
        return True  # the normal act validator reports malformed payloads
    fact_id = finding.get("fact_id")
    if fact_id not in state.withdrawn_fact_ids:
        return True
    removal_horizon = state.withdrawal_horizons.get(fact_id)
    if removal_horizon is None:
        return False
    predecessor = payload.get("successor", {}).get("predecessor")
    if predecessor not in state.horizon_state.current_by_chain.values():
        # Let the ordinary horizon transition validator report unknown or
        # stale predecessors; this guard is specifically about a valid
        # predecessor from an unrelated current chain.
        return True
    seen: set[str] = set()
    while isinstance(predecessor, str) and predecessor not in seen:
        if predecessor == removal_horizon:
            return True
        seen.add(predecessor)
        lifecycle = state.horizon_state.horizons.get(predecessor)
        if lifecycle is None:
            return False
        predecessor = lifecycle.horizon.get("predecessor")
    return False


def apply_member_transition(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    return _apply_member_transition(state, payload, registry, None)


def _apply_member_transition(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None,
) -> FindingState:
    """One atomic membership transition: member half plus horizon successor.

    The horizon half is validated first, so every admission negative in
    the recorded corpus (missing genesis, replayed successor, wrong or
    future predecessor) rejects before the member half is examined. Any
    rejection raises out of this pure function, leaving neither member
    state nor horizon state changed (ADR-0017 decision 3).
    """
    horizon_state, predecessor_id = horizons.apply_transition(
        state.horizon_state, payload, registry
    )

    member = payload["member"]
    findings = _FindingRecords(state.findings)
    withdrawn = state.withdrawn_fact_ids
    withdrawal_horizons = dict(state.withdrawal_horizons)
    withdrawal_correspondence = state.withdrawal_correspondence
    touched_fact_ids: list[str] = []
    reclassified_withdrawn: frozenset[str] | None = None
    if member["action"] in ("assert", "reclassify"):
        finding = member["finding"]
        _validate_finding(state, finding, registry, lattice_holder)

        # SC-R2: A member-transition asserting a fact already in the family must be rejected.
        # Same-member value corrections belong on the ordinary assertion path instead.
        fact_id = finding["fact_id"]
        is_member = (
            any(f.fact_id == fact_id for f in state.findings.values())
            and fact_id not in state.withdrawn_fact_ids
        )
        if is_member:
            raise FindingModelError(
                f"transition asserting fact {fact_id} already in the family is rejected: "
                f"same-member correction belongs on the ordinary assertion path"
            )

        if member["action"] == "reclassify":
            # Validate the removed source against pre-transition membership.
            # In particular, restoring A cannot make an already-absent A
            # eligible to be removed again by the same reclassification.
            reclassified_withdrawn = _withdraw_member_fact(state, member["fact_id"])

        findings[finding["id"]] = FindingRecord(finding)
        if reclassified_withdrawn is not None:
            withdrawn = reclassified_withdrawn
        # Restore only on the removal's recorded horizon lineage. The prior
        # finding remains displaced by same-fact correction and cannot revive.
        if member_restoration_is_on_removal_lineage(state, payload):
            withdrawn = withdrawn - {fact_id}
            withdrawal_horizons.pop(fact_id, None)
        touched_fact_ids.append(fact_id)
    if member["action"] in ("remove", "reclassify"):
        if member["action"] == "remove":
            withdrawn = _withdraw_member_fact(state, member["fact_id"])
        withdrawal_horizons[member["fact_id"]] = payload["successor"]["id"]
        touched_fact_ids.append(member["fact_id"])
        corresponds_to_fact_id = member.get("corresponds_to_fact_id")
        if corresponds_to_fact_id is not None:
            withdrawal_correspondence = dict(withdrawal_correspondence)
            withdrawal_correspondence[member["fact_id"]] = corresponds_to_fact_id

    entities = dict(state.fact_state.entities)
    predecessor_lifecycle = entities.get(predecessor_id)
    if predecessor_lifecycle is None:
        raise FindingModelError(
            f"horizon {predecessor_id} has no projected entity record"
        )
    successor_citizen = horizon_state.horizons[payload["successor"]["id"]].horizon
    _introduce_horizon_entity(entities, successor_citizen)
    entities[predecessor_id] = facts.EntityLifecycle(
        entity=predecessor_lifecycle.entity,
        status="superseded",
        successor_id=payload["successor"]["id"],
    )

    new_state = state._transition(
        horizon_state=horizon_state,
        findings=findings,
        withdrawn_fact_ids=withdrawn,
        withdrawal_horizons=withdrawal_horizons,
        withdrawal_correspondence=withdrawal_correspondence,
        fact_state=state.fact_state.with_entities(entities),
    )
    _enforce_admission_invariants(new_state, registry, tuple(touched_fact_ids))
    return new_state


def _present_successor_claims(
    state: FindingState,
    migration: dict[str, Any],
    view: Any = None,
    lattice_holder: _CurrentLatticeHolder | None = None,
) -> tuple[dict[str, Any], ...]:
    """Build presented successor claims from then-current predecessor findings.

    Only the last current finding on each predecessor fact is an input.
    Open predecessor facts produce no claim. The user asserts the
    presented value; this function does not write a successor finding.

    "Then-current" is decided through the authoritative projection, not
    by mirroring one displacement root here and missing the rest: a
    predecessor fact's last recorded finding is a claim only if that
    finding's id is in the passed-in ``CurrencyView``'s
    ``current_finding_ids``. This function's own loop ranges over
    ``facts.facts_of(state.fact_state)`` -- the *current* lattice -- so
    the ``current_finding_ids`` check only ever runs for a fact still in
    that lattice; that single check covers correction (the corrected
    finding is superseded, never the input; the correction itself, if it
    is the last, is current and is the input), member withdrawal, and
    retraction alike, the same closure ``compute_currency`` walks for
    every other current-standing question in this module (ADR-0073
    Decision 5). Entity supersession is different in kind: superseding
    the keyed entity removes the fact itself from the lattice before this
    loop ever reaches it, so no claim is presented for it and no
    ``current_finding_ids`` check is ever consulted for it. A predecessor
    *type* already retired by an earlier migration is excluded the same
    way -- ``facts.apply_migration_adoption`` pops the type from
    ``fact_types`` entirely, so no fact of that type is generated for any
    later call; a migration cannot in any case re-name an already-retired
    predecessor (``facts.apply_migration_adoption`` refuses it), and this
    function itself runs before *its own* migration's predecessor types
    are retired, so the fact is still present in the lattice for the
    check above. ``view`` lets ``apply_migration_adoption`` compute
    one shared view and thread it to both this function and the sibling
    resolution guard, rather than each recomputing or reimplementing the
    projection; omitting it computes one fresh for this exact ``state``.

    A withdrawn or retracted predecessor's own true, last-recorded value
    is still separately checked for zero-ness by
    ``_refuse_unresolved_nonzero_noncurrent_predecessors`` -- neither
    withdrawal nor retraction exempts a nonzero claim from that check on
    its own; it only ever matters for a claim whose value was already
    genuinely zero.
    """
    if view is None:
        view = _compute_view(state)
    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    claims: list[dict[str, Any]] = []
    last_by_fact: dict[str, FindingRecord] = {}
    for finding in state.findings.values():
        last_by_fact[finding.fact_id] = finding
    successor_by_predecessor = {
        pair["predecessor"]: pair["successor"] for pair in migration["pairs"]
    }
    for fact in lattice.values():
        successor_id = successor_by_predecessor.get(fact.fact_type_id)
        if successor_id is None:
            continue
        current_finding = last_by_fact.get(fact.fact_id)
        if current_finding is None:
            continue
        if current_finding["id"] not in view.current_finding_ids:
            # The last recorded finding on this predecessor fact is not
            # current -- withdrawn, retracted, or otherwise displaced --
            # so it is not a then-current claim and is never presented.
            continue
        claims.append(
            {
                "predecessor_finding_id": current_finding["id"],
                "predecessor_fact_id": fact.fact_id,
                "successor_fact_type_id": successor_id,
                "successor_fact_id": facts.fact_id_for(successor_id, fact.keys),
                "proposed_value": current_finding["value"],
                "migration_id": migration["id"],
            }
        )
    return tuple(claims)


def _is_zero_value(value: Any) -> bool:
    """True only for a value that unambiguously means "no live claim".

    A value this function cannot parse as a number is treated as *not*
    zero -- refusing an unresolved-looking claim is the safe default,
    never silently letting an unparseable value through. This is one of
    two independent ways a predecessor claim resolves before migration
    (the other is a predecessor's answer no longer being live at all --
    withdrawal or retraction, checked through the currency projection in
    ``_present_successor_claims`` -- ``_is_zero_value`` never stands in
    for that, since a claim that is truly nonzero must never be asserted
    as zero to unblock migration; see ``_refuse_unresolved_nonzero_claims``).
    """
    if isinstance(value, bool):
        return value is False
    try:
        return Decimal(str(value)) == 0
    except (InvalidOperation, ValueError, TypeError):
        return False


def _refuse_unresolved_nonzero_claims(
    migration: dict[str, Any], claims: tuple[dict[str, Any], ...], registry: SchemaRegistry
) -> None:
    """Enforce an opt-in, registry-declared ``resolved-required`` resolution
    policy for this migration id (ADR-0072 Decision 4). Resolution for a
    nonzero predecessor claim is a genuinely-zero correction, or a
    withdrawal whose claim was already genuinely zero -- never a
    withdrawal alone for a claim that is still nonzero.

    Without this, adoption presents a claim for a then-current predecessor
    finding and immediately retires the predecessor type -- a real, live
    legacy value would be presented (never written) but no longer
    contribute to any computation, discarded with no refusal and no trace.

    A ``resolved-required`` migration id instead refuses adoption outright
    while any predecessor claim remains live and nonzero. ``claims`` (built
    by ``_present_successor_claims``) already omits any predecessor
    finding that is not current under the authoritative projection -- so
    a claim reaching this function was never withdrawn or retracted; a
    withdrawn or retracted predecessor's own nonzero value is separately
    checked by ``_refuse_unresolved_nonzero_noncurrent_predecessors``,
    which this function does not duplicate. The one currently accepted way
    to resolve a live, nonzero legacy claim before adoption is a
    same-identity correction to a genuinely zero value -- the fact type's
    own declared ``supersession.policy: "free"`` (as ADR-0072's
    amount-collision resolution already uses) -- valid only when the
    amount genuinely became zero (e.g. a data-entry correction), never to
    paper over a claim that is still true. A member-transition withdrawal
    or a retraction, with or without a named ``corresponds_to_fact_id``,
    does not resolve a live, nonzero claim: see
    ``_refuse_unresolved_nonzero_noncurrent_predecessors``, which refuses
    that shape unconditionally.

    The policy is declared on ``registry.migration_resolution_policies``
    (a domain loader populates the map, mirroring
    ``companion_presence_pairs`` / ``declaration_signal_contradictions``),
    never hardcoded to a migration or fact-type id in this generic kernel
    mechanism -- a migration id absent from the map keeps today's
    unconditional-adoption behavior.
    """
    if registry.migration_resolution_policies.get(migration["id"]) != "resolved-required":
        return
    unresolved = sorted(
        claim["predecessor_fact_id"]
        for claim in claims
        if not _is_zero_value(claim["proposed_value"])
    )
    if unresolved:
        raise FindingModelError(
            f"migration {migration['id']}: {MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM} -- "
            "adoption refused: unresolved legacy claim(s) would be discarded "
            "by this migration (never carried forward as a computation "
            "input). A nonzero legacy claim blocks migration; the only "
            "currently accepted resolution is a same-identity correction to "
            "a genuinely zero value via the predecessor fact type's own "
            "declared supersession policy. Withdrawing the claim does not "
            "resolve it -- it must already be zero. Never assert zero for a "
            f"claim that is still true: {', '.join(unresolved)}"
        )


def _refuse_unresolved_nonzero_noncurrent_predecessors(
    state: FindingState,
    migration: dict[str, Any],
    registry: SchemaRegistry,
    view: Any = None,
    lattice_holder: _CurrentLatticeHolder | None = None,
) -> None:
    """One coherent rule for a predecessor fact, still present in the
    current lattice, whose last-recorded finding has stopped being
    current under a ``resolved-required`` migration: it blocks adoption
    if and only if its own true, last-recorded value is still nonzero.

    Both this function and ``_present_successor_claims`` range over
    ``facts.facts_of(state.fact_state)`` -- the *current* lattice, not
    the full historical one. Every predecessor fact this predicate can
    reach is therefore still an entry in that lattice; only how its last
    finding stopped being current varies, and the predicate is
    indifferent to that: a live answer, a member-withdrawn answer, and a
    retracted answer are all covered by the same check, because all
    three leave the fact itself in the current lattice with a
    last-recorded finding that is no longer in ``view.current_finding_ids``.

    Entity succession is different in kind and is *not* covered here:
    superseding the keyed entity removes the fact itself from
    ``facts.facts_of`` (the lattice projects from current entities), so
    a fact on a superseded entity never reaches this function's loop at
    all -- it is not withdrawal, not retraction, and this function makes
    no claim about it one way or the other. ADR-0072's open owner-held
    question (``docs/phases/engine-breadth/engine-breadth-roadmap.md``) is precisely whether
    a genuine representation-transfer adjudication act should exist for
    that case; this function does not approximate one.

    ADR-0072 Decision 4 is stated in value, not mechanism: a live or
    withdrawn predecessor whose true last value is nonzero always blocks;
    a genuinely zero predecessor migrates freely; the only accepted
    resolution is a same-identity correction to a genuinely zero value.
    Retraction is a third way a predecessor's answer stops being live
    without leaving the lattice, and it no more resolves a nonzero claim
    than withdrawal does -- so the predicate here is exactly "this
    predecessor fact's last recorded finding is not current, and its
    true last value is nonzero", read through the same ``CurrencyView``
    ``_present_successor_claims`` uses (``view`` lets
    ``apply_migration_adoption`` share one computation across both;
    omitting it computes one fresh for this exact ``state``). A
    *corrected* fact's last finding is the correction itself, which is
    current, so this predicate never fires for ordinary correction -- a
    nonzero corrected value is instead caught by
    ``_refuse_unresolved_nonzero_claims``, the live-claim guard, exactly
    as before this rule existed.

    This subsumes what a withdrawal-only version of this rule checked, and
    a real, current ``corresponds_to_fact_id`` (act-member-transition.v3)
    named by a withdrawal is never checked or consulted, regardless of
    value: the predecessor fact type carries no obligation, payer, or
    report identity anywhere in its own declared identity keys for any
    correspondence to be checked against, so a real, current, but
    domain-wrong correspondence could otherwise let migration admit and
    publish a known-wrong result, and a withdrawn or retracted predecessor
    whose value is already genuinely zero must never be refused merely for
    omitting an irrelevant "replacement" for a computational role that
    never existed. No correspondence is required, checked, or consulted
    for any withdrawal or retraction, regardless of value. The only
    currently accepted way to resolve a live, withdrawn, or retracted
    nonzero legacy claim -- for a fact still in the current lattice -- is
    a same-identity correction to a genuinely zero value (see
    ``_refuse_unresolved_nonzero_claims``).
    """
    if registry.migration_resolution_policies.get(migration["id"]) != "resolved-required":
        return
    if view is None:
        view = _compute_view(state)
    predecessor_types = {pair["predecessor"] for pair in migration["pairs"]}
    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    last_by_fact: dict[str, FindingRecord] = {}
    for finding in state.findings.values():
        last_by_fact[finding.fact_id] = finding
    unresolved = sorted(
        fact.fact_id
        for fact in lattice.values()
        if fact.fact_type_id in predecessor_types
        and fact.fact_id in last_by_fact
        and last_by_fact[fact.fact_id]["id"] not in view.current_finding_ids
        and not _is_zero_value(last_by_fact[fact.fact_id]["value"])
    )
    if unresolved:
        raise FindingModelError(
            f"migration {migration['id']}: {MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM} -- "
            "adoption refused: withdrawn or retracted predecessor fact(s) "
            "still carry a true, nonzero historical value. A nonzero "
            "legacy claim blocks migration whether it is live, withdrawn, "
            "or retracted, and whether or not a withdrawal named a "
            "corresponds_to_fact_id -- no accepted mechanism can check a "
            "claimed representation transfer against anything, since the "
            "predecessor fact type carries no obligation, payer, or report "
            "identity. The only currently accepted resolution is a "
            "same-identity correction to a genuinely zero value via the "
            f"predecessor fact type's own declared supersession policy: "
            f"{', '.join(unresolved)}"
        )


def apply_migration_adoption(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    return _apply_migration_adoption(state, payload, registry, None)


def _apply_migration_adoption(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None,
) -> FindingState:
    """Adopt a migration artifact: retire named types, present claims."""
    migration = payload["migration"]
    registry.validate_declared(migration)
    view = _compute_view(state)
    claims = _present_successor_claims(state, migration, view, lattice_holder)
    _refuse_unresolved_nonzero_claims(migration, claims, registry)
    _refuse_unresolved_nonzero_noncurrent_predecessors(
        state, migration, registry, view, lattice_holder
    )
    new_fact_state = facts.apply_migration_adoption(
        state.fact_state, payload, registry
    )
    return state._transition(
        fact_state=new_fact_state,
        presented_successor_claims=state.presented_successor_claims + claims,
    )


def _retraction_refused_by_supersession_policy(
    state: FindingState, finding: FindingRecord, fact: facts.Fact
) -> None:
    """Gate a retraction on exactly the predicate that gates a correction.

    ADR-0041's vocabulary is a *state* gate, never an identity check, and
    this milestone's contract question 2 settles that retraction obeys the
    same predicate as correction rather than inventing a second authority
    model. The already-answered test the correction path computes is
    trivially true here - the finding being retracted is itself a recorded
    answer to the fact - so only the policy branch remains:

    - ``free``: permitted.
    - ``locked``: refused unconditionally. A locked fact's single answer
      may not be retracted, because ``already_answered`` reads history and
      would otherwise leave the fact permanently unanswerable.
    - ``closed-on-attestation``: refused exactly when the named gate fact
      is currently attested ``true``, and permitted otherwise, reusing the
      correction path's own enforcement verbatim.
    """
    fact_type = state.fact_state.fact_types[fact.fact_type_id]
    policy = fact_type.supersession_policy
    if policy == "free":
        return
    if policy == "closed-on-attestation":
        _enforce_closed_on_attestation(state, finding, fact, fact_type)
        return
    raise FindingModelError(
        f"cannot retract finding {finding['id']}: fact {fact.fact_id} is "
        f"governed by supersession policy '{policy}', which does not permit "
        "ending this answer -- already_answered reads history, so retracting "
        "the fact's single answer would leave it permanently unanswerable"
    )


# An act that ends an answer must land inside the same admissible-state set
# as an assertion or member transition that supplies one.
_ADMISSION_ENFORCERS = (
    _enforce_subset_invariants,
    _enforce_declaration_signal_contradictions,
    _enforce_companion_presence,
    _enforce_companion_equalities,
)


AdmissionEnforcer = Callable[[FindingState, SchemaRegistry, tuple[str, ...], Any], None]
BeforeAdmissionEnforcer = Callable[
    [AdmissionEnforcer, FindingState, SchemaRegistry, tuple[str, ...]], None
]
_BEFORE_ADMISSION_ENFORCER: ContextVar[BeforeAdmissionEnforcer | None] = ContextVar(
    "before_admission_enforcer", default=None,
)


@contextmanager
def observing_admission(before_enforcer: BeforeAdmissionEnforcer) -> Iterator[None]:
    """Observe enforcers in this scope, including under selected registry copies."""
    token = _BEFORE_ADMISSION_ENFORCER.set(before_enforcer)
    try:
        yield
    finally:
        _BEFORE_ADMISSION_ENFORCER.reset(token)


def _enforce_admission_invariants(
    prospective: FindingState,
    registry: SchemaRegistry,
    touched_fact_ids: tuple[str, ...],
    *,
    retracted_finding_id: str | None = None,
) -> None:
    """Check the prospective state in order with one shared currency view."""
    view = _admission_view_if_declared(prospective, registry)
    before_enforcer = _BEFORE_ADMISSION_ENFORCER.get()
    for enforce in _ADMISSION_ENFORCERS:
        if before_enforcer is not None:
            before_enforcer(enforce, prospective, registry, touched_fact_ids)
        try:
            enforce(prospective, registry, touched_fact_ids, view)
        except FindingModelError as exc:
            if retracted_finding_id is None:
                raise
            raise FindingModelError(
                f"cannot retract finding {retracted_finding_id}: ending this answer would "
                f"leave a state no assertion could create -- {exc}"
            ) from exc


def apply_finding_retracted(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    act_id: str,
) -> FindingState:
    """End the current support supplied by one identified finding.

    The payload names a finding, never a fact. The fact is derived from the
    named finding, so a client at the latest revision that names a
    superseded finding is refused here rather than silently retracting the
    later correction the act log's revision check cannot see.

    Six refusals, each naming its rule:

    1. the finding is unknown;
    2. the finding is not current under the *full* projection - which is
       one rule covering corrected-away, already-retracted,
       entity-displaced, and migration-displaced findings alike, because
       ``compute_currency`` is the only reader that knows all four;
    3. the fact's supersession policy is ``locked``;
    4. the fact's policy is ``closed-on-attestation`` and the gate is
       currently attested true;
    5. the fact is currently a source-family member - ADR-0023 routes
       membership changes through member-transition, and a retraction
       would otherwise leave a member fact with no current answer, a state
       no closure or subtotal consumer was written for;
    6. the resulting state would violate a declared subset,
       declaration/signal, companion-presence, or companion-equality
       invariant. Ending an answer must land inside the same
       admissible-state set as supplying one, so the four enforcers
       ``apply_assertion`` runs are re-run over the prospective
       post-retraction state and their refusal is carried through.

    The envelope's actor is recorded by the act log and never consulted.
    """
    finding_id = payload["finding_id"]
    finding = state.findings.get(finding_id)
    if finding is None:
        raise FindingModelError(f"cannot retract unknown finding: {finding_id}")

    # Deferred import: ``currency`` reads ``FindingState``, so importing it
    # at module scope would close an import cycle. Admission deliberately
    # consults the full projection rather than a second, weaker currency
    # rule of its own - reproducing one here is exactly the duplicate
    # currency model this milestone exists to avoid.
    from packages.kernel.currency import compute_currency

    view = compute_currency(state)
    if finding_id not in view.current_finding_ids:
        reasons = ", ".join(
            f"{reason.kind} by {reason.by}" for reason in view.reasons.get(finding_id, ())
        )
        raise FindingModelError(
            f"cannot retract finding {finding_id}: it is not current"
            + (f" ({reasons})" if reasons else "")
        )

    fact_id = finding["fact_id"]
    lattice = facts.facts_of(state.fact_state, include_displaced=True)
    fact = lattice.get(fact_id)
    if fact is None:
        raise FindingModelError(
            f"cannot retract finding {finding_id}: unknown fact {fact_id}"
        )

    _retraction_refused_by_supersession_policy(state, finding, fact)

    # ADR-0023 routing, read exactly as ``apply_assertion`` reads it:
    # history minus withdrawals.
    if (
        hasattr(registry, "family_member_predicates")
        and fact.fact_type_id in registry.family_member_predicates
        and fact_id not in state.withdrawn_fact_ids
    ):
        raise FindingModelError(
            f"cannot retract finding {finding_id}: fact {fact_id} is currently "
            f"a source-family member; use a member-transition removal instead"
        )

    retraction_acts = dict(state.retraction_acts)
    retraction_acts[finding_id] = act_id
    prospective = state._transition(
        retracted_finding_ids=state.retracted_finding_ids | {finding_id},
        retraction_acts=retraction_acts,
    )
    _enforce_admission_invariants(
        prospective, registry, (fact_id,), retracted_finding_id=finding_id,
    )
    return prospective


_APPLIERS = {
    "evidence-submitted": apply_evidence_submitted,
    "evidence-replaced": apply_evidence_replaced,
    "assertion": apply_assertion,
    "horizon-genesis": apply_horizon_genesis,
    "member-transition": apply_member_transition,
    "family-handover": apply_family_handover,
    "contribution": apply_contribution,
    "migration-adoption": apply_migration_adoption,
}

# Appliers that need the act envelope's own id, not just its payload. A
# retraction creates no citizen of its own, so the only thing that can name
# it in a displacement reason - and the only attribution path back to who
# retracted and when - is the retracting act's id. Kept as a separate table
# so the payload-scoped appliers keep their narrower signature.
_ACT_SCOPED_APPLIERS = {
    "finding-retracted": apply_finding_retracted,
}

_FACT_ACT_KINDS = frozenset({"bundle-adoption", "entity-introduced", "entity-superseded"})

# The act kinds the kernel projection owns. Other families (e.g. the derivation
# family's `derived-publication`) may share the workspace act log; the kernel
# projects only its own kinds and passes over the rest (ADR-0010 compose-over).
# This is safe: the act log validates every committed act against its payload
# schema at read time, so a non-kernel kind here is a known other-family act,
# never a typo.
KERNEL_ACT_KINDS = _FACT_ACT_KINDS | frozenset(_APPLIERS) | frozenset(_ACT_SCOPED_APPLIERS)


def apply_act(
    state: FindingState, act: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    """Advance the evidence/finding projection by one act."""
    kind = act["kind"]
    if kind not in KERNEL_ACT_KINDS:
        return state  # not a kernel act; another family projects it
    if kind in _FACT_ACT_KINDS:
        return state._transition(
            fact_state=facts.apply_act(state.fact_state, act, registry),
        )
    if kind in _ACT_SCOPED_APPLIERS:
        return _ACT_SCOPED_APPLIERS[kind](
            state, act["payload"], registry, act["act_id"]
        )
    return _APPLIERS[kind](state, act["payload"], registry)


def _apply_project_act(
    state: FindingState,
    act: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder,
) -> FindingState:
    """Shared applier implementations with a projection-local view holder."""
    kind = act["kind"]
    if kind == "assertion":
        return _apply_assertion(state, act["payload"], registry, lattice_holder)
    if kind == "member-transition":
        return _apply_member_transition(state, act["payload"], registry, lattice_holder)
    if kind == "migration-adoption":
        return _apply_migration_adoption(state, act["payload"], registry, lattice_holder)
    return apply_act(state, act, registry)


RegistrySelector = Callable[[Sequence[dict[str, Any]], SchemaRegistry], SchemaRegistry]
AfterFoldAct = Callable[[dict[str, Any], FindingState], None]
AfterProjection = Callable[[tuple[dict[str, Any], ...], SchemaRegistry, FindingState], None]
_AFTER_PROJECTION: ContextVar[AfterProjection | None] = ContextVar(
    "after_projection", default=None,
)


@contextmanager
def observing_projections(after_projection: AfterProjection) -> Iterator[None]:
    """Observe each completed ``project`` with its caller's inputs and exact result."""
    token = _AFTER_PROJECTION.set(after_projection)
    try:
        yield
    finally:
        _AFTER_PROJECTION.reset(token)


class FoldSession:
    """Step through acts in one lattice scope with an optional after-act observer."""

    def __init__(self, scope: object, after_act: AfterFoldAct | None) -> None:
        self._scope: object | None = scope
        self._holder = _CurrentLatticeHolder()
        self._after_act = after_act

    def _require_scope(self) -> None:
        replay = facts._active_replay()
        if replay is None or replay.identity is not self._scope:
            raise RuntimeError("fold session used outside its owning scope")

    def step(
        self, state: FindingState, act: dict[str, Any], registry: SchemaRegistry
    ) -> FindingState:
        self._require_scope()
        return self._step(state, act, registry)

    def _step(
        self, state: FindingState, act: dict[str, Any], registry: SchemaRegistry
    ) -> FindingState:
        state = _apply_project_act(state, act, registry, self._holder)
        if self._after_act is not None:
            self._after_act(act, state)
        return state

    def project(self, acts: Sequence[dict[str, Any]], registry: SchemaRegistry) -> FindingState:
        """Fold from empty under the registry already selected for these acts."""
        self._require_scope()
        state = initial_state()
        for act in acts:
            state = self._step(state, act, registry)
        return state


@contextmanager
def fold_session(
    *, full_rebuild: bool = False, after_act: AfterFoldAct | None = None
) -> Iterator[FoldSession]:
    """Open a fold scope, optionally using independent full builds for lookups."""
    with facts._replay_lattices(full_rebuild=full_rebuild) as scope:
        session = FoldSession(scope, after_act)
        try:
            yield session
        finally:
            session._scope = None


def project(
    acts: tuple[dict[str, Any], ...], registry: SchemaRegistry, *,
    full_rebuild: bool = False,
    select_registry: RegistrySelector = companion_registry_in_force,
    after_act: AfterFoldAct | None = None,
) -> FindingState:
    with fold_session(full_rebuild=full_rebuild, after_act=after_act) as fold:
        state = fold.project(acts, select_registry(acts, registry))
    after_projection = _AFTER_PROJECTION.get()
    if after_projection is not None:
        after_projection(acts, registry, state)
    return state


def evidentiary_standing(state: FindingState) -> dict[str, FindingStanding]:
    """Return findings with derived standing of their evidence references."""
    standing: dict[str, FindingStanding] = {}
    for finding_id, finding in state.findings.items():
        refs: list[EvidenceReferenceStanding] = []
        for evidence_id in finding["evidence_ids"]:
            lifecycle = state.evidence[evidence_id]
            refs.append(
                EvidenceReferenceStanding(
                    evidence_id=evidence_id,
                    status=lifecycle.status,
                    successor_id=lifecycle.successor_id,
                )
            )
        standing[finding_id] = FindingStanding(
            finding=finding.to_json(),
            evidence=tuple(refs),
        )
    return standing


# ADR 0077 Part 5: scoped supersession on a new write.
#
# A registry may carry ``scoped_supersession_declarations``: a list of
# declarations a domain loader installs. The kernel reads them generically
# and never names a domain fact type or evidence kind. The check runs only
# at the new-write boundary (``ActLog.append``); ``project`` and
# ``apply_act`` never run it, so a log that already holds a refused write
# stays readable.

_SCOPED_SUPERSESSION_KEYS = (
    "source_fact_type",
    "dependent_fact_type",
    "dependent_keys_not_identifying_source",
    "reviewed_scope",
)
_REVIEWED_SCOPE_KEYS = (
    "evidence_kind",
    "correction_path",
    "source_field",
    "scope_field",
    "scopes",
    "refresh_field",
    "binds",
    "successor_evidence_kind",
)


def _scoped_supersession_declarations(registry: Any) -> list[dict[str, Any]]:
    declared = getattr(registry, "scoped_supersession_declarations", None)
    return declared if isinstance(declared, list) else []


def _well_formed_declaration(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    if any(key not in entry for key in _SCOPED_SUPERSESSION_KEYS):
        return False
    if not isinstance(entry["source_fact_type"], str) or not entry["source_fact_type"]:
        return False
    if not isinstance(entry["dependent_fact_type"], str) or not entry["dependent_fact_type"]:
        return False
    names = entry["dependent_keys_not_identifying_source"]
    if not isinstance(names, list) or not all(isinstance(name, str) and name for name in names):
        return False
    scope = entry["reviewed_scope"]
    if not isinstance(scope, dict) or any(key not in scope for key in _REVIEWED_SCOPE_KEYS):
        return False
    binds = scope["binds"]
    if not isinstance(binds, list) or len(binds) != 3:
        return False
    path = scope["correction_path"]
    if not isinstance(path, list) or not path:
        return False
    strings = [scope[key] for key in ("evidence_kind", "source_field", "scope_field",
                                      "refresh_field", "successor_evidence_kind")]
    strings.extend(binds)
    strings.extend(path)
    if not all(isinstance(value, str) and value for value in strings):
        return False
    scopes = scope["scopes"]
    return isinstance(scopes, list) and bool(scopes) and all(isinstance(s, str) for s in scopes)


def declares_new_write_invariants(registry: Any) -> bool:
    """True when the registry carries at least one well-formed Part 5 declaration
    and no malformed one. ``ActLog`` refuses to be built over any other registry
    unless it is explicitly read-only or test-only."""
    declared = getattr(registry, "scoped_supersession_declarations", None)
    if not isinstance(declared, list) or not declared:
        return False
    return all(_well_formed_declaration(entry) for entry in declared)


def _finding_made_current_by(act: dict[str, Any]) -> dict[str, Any] | None:
    """The finding an act would make current, or ``None``.

    An ``assertion``, or a ``member-transition`` whose member action is
    ``assert`` or ``reclassify``. A retraction makes no finding current.
    """
    payload = act.get("payload")
    if not isinstance(payload, dict):
        return None
    kind = act.get("kind")
    finding: Any = None
    if kind == "assertion":
        finding = payload.get("finding")
    elif kind == "member-transition":
        member = payload.get("member")
        if isinstance(member, dict) and member.get("action") in ("assert", "reclassify"):
            finding = member.get("finding")
    if isinstance(finding, dict) and isinstance(finding.get("fact_id"), str):
        return finding
    return None


def new_write_invariants_may_apply(act: dict[str, Any], registry: Any) -> bool:
    """Cheap pre-check, before any projection: could this act be gated?

    False unless the registry declares an entry and the act would make a
    finding current whose fact id renders under a declared source type.
    ``enforce_new_write_invariants`` confirms the fact type on the lattice.
    """
    declarations = _scoped_supersession_declarations(registry)
    if not declarations:
        return False
    finding = _finding_made_current_by(act)
    if finding is None:
        return False
    fact_id = finding["fact_id"]
    return any(
        fact_id.startswith(f"{entry.get('source_fact_type')}|")
        for entry in declarations
        if isinstance(entry, dict)
    )


def _current_dependents_naming(
    state: FindingState, entry: dict[str, Any], source_fact_id: str,
    current_ids: frozenset[str], lattice: dict[str, facts.Fact],
) -> list[str]:
    """Fact ids of current dependent findings that name the source fact id.

    A dependent names the source when ``fact_id_for(source_fact_type,
    remaining)`` equals the source fact id, where ``remaining`` is the
    dependent's own key bindings, in order, without the declared names.
    """
    dropped = set(entry["dependent_keys_not_identifying_source"])
    names: set[str] = set()
    for finding_id, finding in state.findings.items():
        if finding_id not in current_ids:
            continue
        fact = lattice.get(finding.get("fact_id", ""))
        if fact is None or fact.fact_type_id != entry["dependent_fact_type"]:
            continue
        remaining = tuple((key, value) for key, value in fact.keys if key not in dropped)
        if facts.fact_id_for(entry["source_fact_type"], remaining) == source_fact_id:
            names.add(fact.fact_id)
    return sorted(names)


def _numbers_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    return isinstance(left, (int, float)) and isinstance(right, (int, float)) and left == right


def _evidence_body(state: FindingState, evidence_id: Any) -> EvidenceRecord | None:
    if not isinstance(evidence_id, str):
        return None
    lifecycle = state.evidence.get(evidence_id)
    if lifecycle is None:
        return None
    return lifecycle.evidence


def _is_bound_successor(
    state: FindingState, entry: dict[str, Any], finding: dict[str, Any],
    source_fact_id: str, current_ids: frozenset[str], lattice: dict[str, facts.Fact],
) -> bool:
    """Is ``finding`` the one successor some cited reviewed-scope evidence binds?

    The evidence is already in the log, of the declared kind, and holds at
    the declared path an object that names this source, an allowed scope,
    the refresh flag ``True``, and the three bound fields. The finding's
    value equals the bound value as a number (a boolean never matches); it
    cites exactly one evidence of the successor kind, whose correction
    identity is the bound one; its predecessor -- the one current finding of
    the source fact id before this act -- is the bound reviewed finding; and
    no recorded finding of the source fact type already cites that scope
    evidence (a finding of another type citing it, such as a diagnostic
    status recorded from the same answer, does not use it up). Any missing
    field fails closed.
    """
    scope = entry["reviewed_scope"]
    reviewed_field, value_field, identity_field = scope["binds"]
    cited = finding.get("evidence_ids")
    if not isinstance(cited, list):
        return False
    successor_evidence = [
        body for body in (_evidence_body(state, evidence_id) for evidence_id in cited)
        if body is not None and body.kind == scope["successor_evidence_kind"]
    ]
    if len(successor_evidence) != 1:
        return False
    successor_content = successor_evidence[0].get("content")
    cited_identity = (
        successor_content.get(identity_field) if isinstance(successor_content, dict) else None
    )
    predecessors = [
        finding_id for finding_id, row in state.findings.items()
        if finding_id in current_ids and row.get("fact_id") == source_fact_id
    ]
    predecessor = predecessors[0] if len(predecessors) == 1 else None
    for evidence_id in cited:
        body = _evidence_body(state, evidence_id)
        if body is None or body.kind != scope["evidence_kind"]:
            continue
        correction: Any = body.get("content")
        for step in scope["correction_path"]:
            correction = correction.get(step) if isinstance(correction, dict) else None
        if not isinstance(correction, dict):
            continue
        if correction.get(scope["source_field"]) != source_fact_id:
            continue
        if correction.get(scope["scope_field"]) not in scope["scopes"]:
            continue
        if correction.get(scope["refresh_field"]) is not True:
            continue
        reviewed = correction.get(reviewed_field)
        identity = correction.get(identity_field)
        if not isinstance(reviewed, str) or not reviewed:
            continue
        if not isinstance(identity, str) or not identity:
            continue
        if not _numbers_equal(correction.get(value_field), finding.get("value")):
            continue
        if cited_identity != identity:
            continue
        if predecessor is None or predecessor != reviewed:
            continue
        if any(
            evidence_id in (row.get("evidence_ids") or [])
            and getattr(lattice.get(row.get("fact_id", "")), "fact_type_id", None)
            == entry["source_fact_type"]
            for row in state.findings.values()
        ):
            continue
        return True
    return False


def enforce_new_write_invariants(
    state: FindingState, act: dict[str, Any], registry: Any
) -> None:
    """ADR 0077 Part 5: refuse a new write before it reaches the log.

    ``state`` is the projection of the acts already in the log. For each
    declaration whose source fact type the act's new finding answers: when a
    current finding of the dependent type names that source, the new finding
    must be the one successor declared reviewed-scope evidence binds, or
    this raises ``FindingModelError``. A missing prior finding is not an
    exemption. Only ``ActLog.append`` calls this; replay never does.
    """
    if not new_write_invariants_may_apply(act, registry):
        return
    finding = _finding_made_current_by(act)
    assert finding is not None
    fact_id = finding["fact_id"]
    lattice = facts.facts_of(state.fact_state, include_displaced=True)
    fact = lattice.get(fact_id)
    if fact is None:
        return
    current_ids: frozenset[str] | None = None
    for entry in _scoped_supersession_declarations(registry):
        if not _well_formed_declaration(entry):
            raise FindingModelError(
                "scoped supersession declaration is malformed; rejected, not recorded"
            )
        if fact.fact_type_id != entry["source_fact_type"]:
            continue
        if current_ids is None:
            current_ids = _compute_view(state).current_finding_ids
        dependents = _current_dependents_naming(state, entry, fact_id, current_ids, lattice)
        if not dependents:
            continue
        if _is_bound_successor(state, entry, finding, fact_id, current_ids, lattice):
            continue
        clauses = "; ".join(
            f"while {dependent} is current and names that source" for dependent in dependents
        )
        raise FindingModelError(
            f"scoped supersession violated: new finding {finding.get('id')} of {fact_id} "
            f"{clauses}; the new finding is not the one successor bound by reviewed-scope "
            f"evidence for that source; rejected, not recorded"
        )
