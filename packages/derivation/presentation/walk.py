"""Explanation walk frames, leaf pins, and numeric pin classification."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Sequence, cast

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _CLOSURE_FACT_MARKER,
    _DEPENDENCY_ROLES,
)
from packages.derivation.projection import POSTURES
from packages.kernel.findings import FindingState


class _WalkFrame:
    """What one closure walk added, examined and skipped (see the walk memo)."""

    __slots__ = (
        "families", "facts", "fact_targets", "unbound_fact_types",
        "extras", "answer_sentences", "member_facts", "paired", "unattributed", "examined", "hits",
        "selection_reasons",
    )

    def __init__(
        self,
        families: set[str] | None = None,
        facts: set[str] | None = None,
        extras: set[str] | None = None,
        fact_targets: set[tuple[str, str]] | None = None,
        unbound_fact_types: set[str] | None = None,
        member_facts: set[tuple[str, str]] | None = None,
    ) -> None:
        self.families: set[str] = set() if families is None else families
        self.facts: set[str] = set() if facts is None else facts
        self.fact_targets = set() if fact_targets is None else fact_targets
        self.unbound_fact_types = set() if unbound_fact_types is None else unbound_fact_types
        self.extras: set[str] = set() if extras is None else extras
        self.answer_sentences: set[str] = set()
        self.member_facts: set[tuple[str, str]] = set() if member_facts is None else member_facts
        # ADR 0089: (fact type, id of a blocked row that named it bare), and
        # fact types also reached some other way, which stay unlabelled.
        self.paired: set[tuple[str, int]] = set()
        self.unattributed: set[str] = set()
        self.selection_reasons: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self.examined: set[str] = set()
        self.hits: set[str] = set()

    def absorb(self, other: "_WalkFrame") -> None:
        self.families |= other.families
        self.facts |= other.facts
        self.fact_targets |= other.fact_targets
        self.unbound_fact_types |= other.unbound_fact_types
        self.extras |= other.extras
        self.answer_sentences |= other.answer_sentences
        self.member_facts |= other.member_facts
        self.paired |= other.paired
        self.unattributed |= other.unattributed
        self.selection_reasons.update(other.selection_reasons)
        self.examined |= other.examined
        self.hits |= other.hits


def _reasons_beside(
    selection: Sequence[Mapping[str, Any]],
    closure: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[int]]]:
    """The selection reasons plus the closure questions, sorted and distinct.

    A closure sentence the selection already states is not repeated. Each
    selection reason keeps its fact id and statement label. The list is
    ordered by sentence, the same order the closure walk uses. A member's
    question (ADR 0087) is about that member, so it is never matched to
    another reason by sentence alone or indexed for a question link. A
    selection reason about the same statement already asks it. If a member
    label carries an ordinal, keep the member order after the other reasons.
    Otherwise keep the original sentence order across the whole line.
    """
    about = {(reason.get("sentence"), (reason.get("statementLabel") or {}).get("statement")) for reason in selection}
    members = [dict(reason) for reason in closure
               if "memberLabel" in reason and (reason.get("sentence"), reason["memberLabel"]) not in about]
    plain = [reason for reason in closure if "memberLabel" not in reason]
    present = {str(reason.get("sentence")) for reason in selection}
    added = [dict(reason) for reason in plain if str(reason.get("sentence")) not in present]
    combined = [dict(reason) for reason in selection] + added
    if any("memberOrdinal" in reason for reason in members):
        ordered = sorted(combined, key=lambda reason: str(reason.get("sentence"))) + members
    else:
        ordered = sorted(combined + members, key=lambda reason: str(reason.get("sentence")))
    closure_indices = {
        str(reason["sentence"]): (
            [] if str(reason.get("sentence")) in present else [
                index for index, candidate in enumerate(ordered)
                if candidate.get("sentence") == reason.get("sentence") and "memberLabel" not in candidate
            ]
        )
        for reason in plain
        if isinstance(reason.get("sentence"), str)
    }
    return ordered, closure_indices


def _is_closure_finding(finding_id: str, state: FindingState) -> bool:
    finding = state.findings.get(finding_id)
    return finding is not None and _CLOSURE_FACT_MARKER in finding.get("fact_id", "")


def _leaf_pins(
    pins: Sequence[Mapping[str, Any]],
    *,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    seen: frozenset[str],
) -> set[tuple[str, str]]:
    """Walk 'input'/'choice' pins down to non-derived leaves, as (id, version).

    A leaf whose id is itself a derived finding is recursed into; any other
    leaf is returned verbatim, carrying the exact version its own pin already
    declared (never re-derived or invented here).
    """
    # Cache only cycle-free subwalks, and reuse one only when its descendants
    # do not intersect this active path. This keeps the legacy cycle-skip
    # semantics while avoiding repeated work across diamond paths.
    memo: dict[str, tuple[set[tuple[str, str]], set[str]]] = {}

    def visit(current: Sequence[Mapping[str, Any]], path: frozenset[str]) -> tuple[set[tuple[str, str]], set[str], bool]:
        leaves: set[tuple[str, str]] = set()
        touched: set[str] = set()
        cyclic = False
        for pin in current:
            if pin["role"] not in _DEPENDENCY_ROLES:
                continue
            finding_id = str(pin["id"])
            if finding_id in path:
                cyclic = True
                continue
            derived = publications_by_id.get(finding_id)
            if derived is None:
                leaves.add((finding_id, str(pin["version"])))
                continue
            cached = memo.get(finding_id)
            if cached is not None and not (cached[1] & path):
                child_leaves, descendants = cached
                child_cycle = False
            else:
                child_leaves, descendants, child_cycle = visit(derived["pins"], path | {finding_id})
                descendants = descendants | {finding_id}
                if not child_cycle:
                    memo[finding_id] = (child_leaves, descendants)
            leaves.update(child_leaves)
            touched.update(descendants)
            cyclic = cyclic or child_cycle
        return leaves, touched, cyclic

    return visit(pins, seen)[0]


def _raw_leaves(
    pins: Sequence[Mapping[str, Any]],
    *,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    root_id: str,
) -> set[tuple[str, str]]:
    leaves = _leaf_pins(pins, publications_by_id=publications_by_id, seen=frozenset({root_id}))
    for finding_id, _version in leaves:
        if finding_id not in state.findings:
            raise PresentationModelError(f"citation lineage references unrecorded finding {finding_id!r}")
    return leaves


def _numeric_value(raw: Any, *, symbol: str) -> int | float:
    try:
        decimal_value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise PresentationModelError(f"invalid numeric publication for symbol {symbol!r}: {raw!r}") from exc
    as_int = int(decimal_value)
    return as_int if Decimal(as_int) == decimal_value else float(decimal_value)


def _rests_on_default_posture(
    pins: Sequence[Mapping[str, Any]], publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Whether a value used a posture the person has not set themselves."""
    pending, seen = [*pins], set[str]()
    while pending:
        pin = pending.pop()
        finding_id = str(pin["id"])
        if pin["role"] not in _DEPENDENCY_ROLES or finding_id in seen:
            continue
        seen.add(finding_id)
        if (derived := publications_by_id.get(finding_id)) is None:
            continue
        if derived.get("resolved_input", {}).get("fact_id") in POSTURES:
            return True
        pending.extend(derived["pins"])
    return False


def _classify_numeric(
    value: int | float, leaves: set[tuple[str, str]], state: FindingState, *, assumed: bool = False,
) -> tuple[str, set[tuple[str, str]]]:
    """How a number is shown, and what it cites. A zero that rests on an
    assumption is computed, not confirmed by the person."""
    source_leaves = {leaf for leaf in leaves if not _is_closure_finding(leaf[0], state)}
    closure_leaves = leaves - source_leaves
    if value != 0:
        return "published_value", source_leaves
    if source_leaves or assumed:
        return "computed_zero", source_leaves
    if closure_leaves:
        return "closure_backed_zero", set()
    raise PresentationModelError("zero-valued publication has neither source nor closure evidence")


def _evidence_label(finding_id: str, state: FindingState) -> str | None:
    """The finding's own current evidence label, or None (no invented text).

    A directly attested finding with no evidence reference is legitimate
    (``basis: "attested"``, no documentary backing). The renderer then uses
    ``pinLabels`` or its generic fallback, so an absent evidence label is
    not a rejection.
    """
    finding = state.findings[finding_id]
    for evidence_id in finding.get("evidence_ids") or ():
        lifecycle = state.evidence.get(evidence_id)
        if lifecycle is not None:
            return cast(str, lifecycle.evidence["label"])
    return None


def _store_pin_label(pin_labels: dict[str, str], pin_id: str, label: str | None) -> None:
    if not isinstance(label, str) or not label:
        return
    if pin_id in pin_labels and pin_labels[pin_id] != label:
        raise PresentationModelError(f"conflicting citation labels for pin {pin_id!r}")
    pin_labels[pin_id] = label
