"""Eligibility for saturation and prerequisites for demand traversal."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from packages.derivation.evaluator import AccessLog, EvalBlocked, evaluate
from packages.derivation.rule_ast import layered_symbols
from packages.derivation.shapes import (
    eager_adjustment_requires,
    has_conditional_parts,
    is_attachment,
)
from packages.derivation.runner_parts.helpers import (
    is_v13_selection_rule,
    _selection_contract_failure,
    _declared_reads,
    _activity_members,
)
from packages.derivation.runner_parts.selection import (
    _selection_activity_decided,
    _selection_plan,
    _selection_requires,
    _selection_eligible,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def _requires(state: _Run, rule: dict[str, Any]) -> list[str]:
    """Ordinary rules declare `requires` directly; an attachment rule has
    no such field - its eligibility gate is exactly the requirement
    conditional's subtotal symbols (ADR-0036 decision 2), which are also
    every itemization's tie-out line symbol in this milestone's content."""
    if is_attachment(rule):
        requirement = rule["requirement"]
        # Threshold requirement: eligibility gates on its subtotal
        # symbols. Categorical family_nonempty requirement (ADR-0053
        # Decision 1) gates on nothing upfront - attempt_attachment
        # reads closure/membership state directly and blocks honestly
        # if the pinned family is unclosed.
        symbols = list(requirement.get("subtotals", []))
        if has_conditional_parts(rule):
            # v12: a part that does not apply contributes nothing; a part whose
            # condition is not yet readable waits only for the condition.
            for part in rule["itemizations"]:
                status, detail = state._v12_part_status(part)
                if status == "applies":
                    symbols.extend(state._v12_part_symbols(part))
                elif status == "unreadable" and part.get("applies_when") == "line_nonzero":
                    symbols.append(part["tie_out"]["line_symbol"])
        elif is_attachment(rule):
            for part in rule["itemizations"]:
                symbols.append(part["tie_out"]["line_symbol"])
                symbols.extend(row_set["subtotal_symbol"] for row_set in part["row_sets"])
                if eager_adjustment_requires(rule):
                    symbols.extend(
                        row["subtotal_symbol"] for row in part["adjustment_rows"]
                    )
                    symbols.extend(part["tie_out"]["positive_subtotals"])
                    symbols.extend(part["tie_out"]["adjustment_subtotals"])
        # ADR-0066 / Track 2 Repair 4: the package compiler
        # (`compile_validation_graph`) may have added a synthesized
        # `<family>.member-validation` prerequisite to this attachment
        # citizen's compiled `requires` - a field the attachment-rule
        # schema itself does not declare, so it can only appear here as
        # a post-compile in-memory addition. It must gate eligibility
        # the same as any other rule's compiled prerequisite, or the
        # synthesized edge is not load-bearing for attachment scheduling.
        symbols.extend(
            req for req in rule.get("requires", []) if req.endswith(".member-validation")
        )
        return sorted(set(symbols))
    return list(rule["requires"])


def _layered_upstream_producers(state: _Run, rule_id: str) -> set[str]:
    """Every producer in the transitive dependency cone of a layered rule's symbol children."""
    layer = state.layers[rule_id]
    seen: set[str] = {rule_id}
    producers: set[str] = set()
    pending: list[str] = [child.symbol for child in layer.children if child.symbol]
    while pending:
        name = pending.pop()
        for producer in state.producer_rules_by_symbol.get(name, ()):
            pid = producer["id"]
            if pid in seen:
                continue
            seen.add(pid)
            producers.add(pid)
            pending.extend(demand_names(state, producer))
    return producers


def is_eligible(state: _Run, rule: dict[str, Any]) -> bool:
    from packages.tax.pairing_consequences import (
        aggregate_supportability_eligibility,
        consequence_eligibility,
        is_aggregate_supportability_rule,
        is_current_year_subtotal_rule,
        is_pairing_scoped_consequence_rule,
        subtotal_eligibility,
    )

    if rule["id"] in state.layers:
        # Optional helpers and their upstream producers may block or be
        # inapplicable, so every transitive producer must settle before this
        # node can treat any helper chain as absent.
        if any(pid not in state.resolved for pid in _layered_upstream_producers(state, rule["id"])):
            return False
    if is_v13_selection_rule(rule):
        return _selection_eligible(state, rule)
    if is_current_year_subtotal_rule(rule):
        return subtotal_eligibility(state)
    if is_aggregate_supportability_rule(rule):
        return aggregate_supportability_eligibility(state)
    if is_pairing_scoped_consequence_rule(rule):
        return consequence_eligibility(state)
    from packages.tax.nominee_consequences import (
        declarative_top_level_is_neutral,
        declared_line2b_selection_requires,
        is_line2b_declared_selection_rule,
        is_line2b_nominee_successor,
        is_nominee_aggregate_rule,
        line2b_effective_requires,
    )
    if is_line2b_declared_selection_rule(rule):
        if not declarative_top_level_is_neutral(rule):
            return False
        return all(
            req in state.symbols
            for req in declared_line2b_selection_requires(state, rule)
        )
    if is_nominee_aggregate_rule(rule):
        if not declarative_top_level_is_neutral(rule):
            return False
        return any(
            rule_id in state.resolved
            for rule_id in state.nominee_reduction_rule_ids
        )
    if is_line2b_nominee_successor(rule):
        return all(req in state.symbols for req in line2b_effective_requires(state, rule))
    if isinstance(rule.get("subject"), dict):
        return _subject_scheduling_eligible(state, rule)
    return all(req in state.symbols for req in _requires(state, rule))


def awaits_conditional_member(state: _Run, rule: dict[str, Any]) -> bool:
    """Whether trying ``rule`` now would block on a result that may still come.

    Conditional members are not in ``requires``, so eligibility does not wait
    for them, and a recorded block is final. Demanding a member first is not
    enough either: a layered one may settle only at saturation. Both
    traversals wait, so they agree in any member order. A member that never
    settles leaves the rule to ``finalize_unreached``.
    """
    if rule["id"] in state.layers or is_attachment(rule) or is_v13_selection_rule(rule):
        return False
    if isinstance(rule.get("subject"), dict):
        return False
    unsettled = {
        name for key in ("when", "value") for name in state.parsed.cds_member_names(rule.get(key))
        if name not in state.symbols
        and any(pid not in state.resolved for pid in state.producers_by_symbol.get(name, ()))
    }
    if not unsettled:
        return False
    try:
        if evaluate(state.parsed.expr(rule["when"]), state.env(), AccessLog()):
            evaluate(state.parsed.expr(rule["value"]), state.env(), AccessLog())
    except EvalBlocked as exc:
        return exc.category == "DEPENDENCY_ABSENT" and not unsettled.isdisjoint(exc.missing)
    return False


def _subject_scheduling_predecessor_names(state: _Run, rule: dict[str, Any]) -> list[str]:
    """ADR 0076 Part 1: names a declared-subject rule's eligibility waits on.

    Every ``requires`` entry, plus this rule's own ``link_coverage.
    reductions`` field when it declares one -- load-bearing for the
    coverage operator (ADR 0075) but deliberately not a ``requires``
    entry (ADR 0075's chain: "the reductions edge is load-bearing and is
    not a `requires` entry").
    """
    names = list(rule.get("requires", []))
    for node in state.parsed.link_coverage_nodes(rule.get("value")):
        if node.reductions and node.reductions not in names:
            names.append(node.reductions)
    # A collection of same-run rows can be empty. Wait for the producer
    # before deciding absence, without requiring a row for every subject.
    # A conditional member's result and a counted one are likewise read as they
    # stand, and a block recorded before their producer ran is final.
    for key in ("when", "value"):
        counted = (node.links for node in state.parsed.link_operator_nodes(rule.get(key)))
        for name in (*state.parsed.categorical_reads(rule.get(key)), *state.parsed.cds_member_names(rule.get(key)), *counted):
            if name in state.producers_by_symbol and name not in names:
                names.append(name)
    return names


def _subject_scheduling_eligible(state: _Run, rule: dict[str, Any]) -> bool:
    """ADR 0076 Part 1: wait until every predecessor rule has resolved,
    not until an unsuffixed symbol appears in ``state.symbols``.

    A predecessor's keyed publication (``publishes|fact_id``) never
    populates the unsuffixed name, so the ordinary ``requires``-against-
    ``state.symbols`` test can never see it. If no rule in this run
    publishes a given name, do not wait on it (the same posture
    ``consequence_eligibility`` takes when its named predecessor is
    absent from the package) -- traced as the don't-wait branch.
    """
    for name in _subject_scheduling_predecessor_names(state, rule):
        producer_ids = state.producers_by_symbol.get(name)
        if not producer_ids:
            continue
        if not all(pid in state.resolved for pid in producer_ids):
            return False
    return True


def demand_names(state: _Run, rule: dict[str, Any]) -> list[str]:
    """Names a demand-driven scheduler resolves before trying ``rule``."""
    if not is_v13_selection_rule(rule) or _selection_contract_failure(rule) is not None:
        names = (_subject_scheduling_predecessor_names(state, rule)
                 if isinstance(rule.get("subject"), dict) else _requires(state, rule))
        if layer := state.layers.get(rule["id"]):
            names.extend(layered_symbols(layer))
        if not is_attachment(rule):
            for key in ("when", "value"):
                for member in state.parsed.cds_member_names(rule.get(key)):
                    if member not in names:
                        names.append(member)
        return names
    if not _selection_activity_decided(state, rule):
        names = []
        for path in (rule.get("selection") or {}).get("paths") or []:
            kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
            if kind == "derived_activity":
                names.extend(members)
        return names
    plan, declaration = _selection_plan(state, rule)
    if plan == "conflict":
        return []
    names = [
        *_selection_requires(rule, plan, declaration),
        *(read["symbol"] for read in _declared_reads(declaration)),
    ]
    for key in ("when", "value"):
        for member in state.parsed.cds_member_names(declaration.get(key)):
            if member not in names:
                names.append(member)
    return names
