"""Evidence and asserted findings.

Track 4 keeps Article 1's boundary explicit: evidence is source-flavor
provenance for findings, never a parent or identity source. Assertion
acts create immutable finding citizens; evidence replacement changes a
derived evidentiary-standing view without rewriting findings.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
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


# The enforcers live in finding_enforcers.py. They import the records above,
# so this import follows their definitions; packages/kernel/__init__.py imports
# this module first so that any entry point sees it complete.
from packages.kernel.finding_enforcers import (  # noqa: E402
    _enforce_closed_on_attestation,
    _enforce_companion_equalities,
    _enforce_companion_presence,
    _enforce_declaration_signal_contradictions,
    _enforce_subset_invariants,
    companion_registry_for_package as companion_registry_for_package,
    companion_registry_in_force as companion_registry_in_force,
    package_in_force as package_in_force,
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


# Members and new-write invariants import _enforce_admission_invariants and
# the record types above, so they follow those definitions too.
from packages.kernel.finding_members import (  # noqa: E402
    _apply_member_transition,
    _apply_migration_adoption,
    apply_family_handover as apply_family_handover,
    apply_horizon_genesis as apply_horizon_genesis,
    apply_member_transition as apply_member_transition,
    apply_migration_adoption as apply_migration_adoption,
    member_restoration_is_on_removal_lineage as member_restoration_is_on_removal_lineage,
)
from packages.kernel.finding_new_writes import (  # noqa: E402
    declares_new_write_invariants as declares_new_write_invariants,
    enforce_new_write_invariants as enforce_new_write_invariants,
    new_write_invariants_may_apply as new_write_invariants_may_apply,
)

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
