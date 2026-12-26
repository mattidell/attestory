"""Admission enforcers for the findings projection.

Each enforcer checks one invariant on a prospective state before an act is
admitted. ``findings._ADMISSION_ENFORCERS`` is the one registry that names them
and fixes their order.
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from packages.kernel import facts
from packages.kernel.findings import (
    FindingModelError,
    FindingState,
    _AdmissionView,
    _NO_CURRENT_VALUE,
    _compute_view,
    _current_value_for_fact,
)
from packages.kernel.schema_registry import SchemaRegistry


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


def _resolve_view(state: FindingState, view: Any) -> Any:
    """Resolve only after a touched fact reaches a rule, including direct calls."""
    if isinstance(view, _AdmissionView):
        return view.get()
    return _compute_view(state) if view is None else view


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
    subordinates: dict[str, list[str]] = {}
    for subordinate, dominant in pairs.items():
        subordinates.setdefault(dominant, []).append(subordinate)
    checked: set[tuple[str, str]] = set()
    for fact_id in touched_fact_ids:
        if "|" not in fact_id:
            continue
        fact_type_id, suffix = fact_id.split("|", 1)
        # One amount can have several parts, and each is checked against it.
        touched = [fact_type_id] if fact_type_id in pairs else subordinates.get(fact_type_id, [])
        for subordinate_type in touched:
            dominant_type = pairs[subordinate_type]
            key = (subordinate_type, suffix)
            if key in checked:
                continue
            checked.add(key)
            subordinate_id = f"{subordinate_type}|{suffix}"
            dominant_id = f"{dominant_type}|{suffix}"
            view = _resolve_view(state, view)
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
        view = _resolve_view(state, view)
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
        view = _resolve_view(state, view)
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
    touched_types = {fact_id.split("|", 1)[0] for fact_id in touched_fact_ids}
    for rule in rules:
        declaration_type = rule["declaration_fact_type"]
        signal_type = rule["signal_fact_type"]
        if declaration_type not in touched_types and signal_type not in touched_types:
            continue
        view = _resolve_view(state, view)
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
