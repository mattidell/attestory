"""Settling rules the saturation loop never reached."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from packages.derivation.evaluator import (
    BLOCK_ABSENT,
    AccessLog,
    EvalBlocked,
    evaluate,
)
from packages.derivation.shapes import (
    has_declared_shape,
    is_attachment,
)
from packages.derivation.runner_parts.pins import closure_resolution
from packages.derivation.runner_parts.records import (
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _value_str,
    is_v13_selection_rule,
    _never_ordinary,
    _is_closure_check_witness,
    _box4_closure_causes,
    _later_arm_names,
    _selection_contract_failure,
    _activity_members,
    _content_id,
    derived_finding_id,
)
from packages.derivation.runner_parts.selection import (
    selection_read_publishers,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def _finalize_publisher(state: _Run, rule: dict[str, Any]) -> None:
    """Resolve one unreached publisher of a declared read, as finalize would."""
    if isinstance(rule.get("subject"), dict):
        state.evaluate_subject_scoped_rule(subject_type=rule["subject"]["id"], rule=rule)
    else:
        state.attempt(rule)


def _first_unsettled_upstream(state: _Run, root: dict[str, Any]) -> dict[str, Any] | None:
    """Deepest unresolved producer reachable through ``demand_names`` (including past resolved helpers)."""
    from packages.derivation.runner_parts.scheduling import demand_names

    visited: set[str] = {root["id"]}

    def dfs(rule: dict[str, Any]) -> dict[str, Any] | None:
        for name in demand_names(state, rule):
            for producer in state.producer_rules_by_symbol.get(name, ()):
                pid = producer["id"]
                if pid in visited:
                    continue
                visited.add(pid)
                if (deeper := dfs(producer)) is not None:
                    return deeper
                if pid not in state.resolved:
                    return producer
        return None

    return dfs(root)


def settle_layered_predecessor(state: _Run) -> bool:
    """At saturation settle one stranded dependency, then resume traversal.

    A helper or an alternative upstream producer missing a hard requirement
    (or skipped after a sibling published) may remain unresolved at saturation.
    Settling the deepest unresolved producer lets every layered consumer see
    the complete disposition graph before resolving.
    """
    from packages.derivation.runner_parts.scheduling import is_eligible

    if not state.layers:
        return False
    for rule in state.ctx.rules:
        if rule["id"] not in state.layers or rule["id"] in state.resolved:
            continue
        target = _first_unsettled_upstream(state, rule)
        if target is None:
            finalize_unreached(state, only=rule)
        elif is_eligible(state, target):
            if is_attachment(target):
                state.attempt_attachment(target)
            else:
                state.attempt(target)
        else:
            finalize_unreached(state, only=target)
        return True
    return False


def finalize_unreached(state: _Run, *, only: dict[str, Any] | None = None) -> None:
    """Rules that never became eligible saturate blocked on their gap."""
    for rule in (state.ctx.rules if only is None else [only]):
        if rule["id"] in state.resolved:
            continue

        if isinstance(rule.get("subject"), dict):
            # A rule the loop never found eligible is otherwise
            # evaluated once, unsuffixed, below. ADR 0076 Part 1: the
            # same per-subject call takes this path too.
            state.evaluate_subject_scoped_rule(
                subject_type=rule["subject"]["id"], rule=rule
            )
            continue

        if is_attachment(rule):
            # The compiled `.member-validation` prerequisite must gate
            # attachment scheduling here too - `attempt_attachment`
            # itself never reads `requires`, only its own requirement/
            # itemization symbols, so an unresolved rule that only ever
            # reaches this fallback path must still honor the compiled
            # edge instead of silently attempting anyway.
            missing_prereqs = [
                req for req in rule.get("requires", [])
                if req.endswith(".member-validation") and req not in state.symbols
            ]
            if missing_prereqs:
                governance_pins = [state.ctx.adoption_pin] + list(state.ctx.governance_pins)
                state._attachment_block(rule["id"], BLOCK_ABSENT, missing_prereqs, governance_pins)
                continue
            publisher_ids = {spec["publisher"]["id"] for spec in state._derived_attachment_rows(rule)}
            for publisher in state.ctx.rules:
                if publisher["id"] in publisher_ids and publisher["id"] not in state.resolved:
                    state._finalize_publisher(publisher)
            state.attempt_attachment(rule)
            continue

        if has_declared_shape(rule) and (
            "selection" in rule or "aggregation" in rule
        ):
            # Selection and aggregation declarations own their fallback
            # behavior; the ordinary fallback below assumes a top-level
            # `value`, which v9 deliberately omits for these shapes.
            state.attempt(rule)
            continue

        if is_v13_selection_rule(rule):
            # Part 3: the selected declaration's per-subject publishers
            # record their results before the read, here as in the loop.
            if _selection_contract_failure(rule) is None:
                for path in (rule.get("selection") or {}).get("paths") or []:
                    kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
                    if kind != "derived_activity":
                        continue
                    for member in members:
                        for candidate in state.producer_rules_by_symbol.get(member, ()):
                            if candidate["id"] not in state.resolved:
                                state._finalize_publisher(candidate)
                plan, declaration = state._selection_plan(rule)
                if plan != "conflict":
                    for publisher in selection_read_publishers(state, declaration):
                        if publisher["id"] not in state.resolved:
                            state._finalize_publisher(publisher)
            state.attempt(rule)
            continue

        if _never_ordinary(rule) and rule["id"] not in state.layers:
            state.attempt(rule)
            continue

        # A false guard is an atomic inapplicable disposition even when
        # later numeric dependencies are absent.  Preflight only far
        # enough to prove false: a true or blocked preflight retains the
        # established missing-dependency/conflict/fallback precedence
        # below.  This lets declared guards classify their branch before
        # numeric work without turning missing inputs into assumed values.
        guard_access = AccessLog()
        guard_blocked: EvalBlocked | None = None
        try:
            guard_preflight = evaluate(state.parsed.expr(rule["when"]), state.env(), guard_access)
        except EvalBlocked as exc:
            guard_preflight = None
            guard_blocked = exc
        if guard_preflight is False:
            state.dispositions.append({
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": state.ledger_pins_for(rule, guard_access),
            })
            state.resolved.add(rule["id"])
            continue

        if rule["id"] in state.layers:
            # Preserve false-guard precedence above, then use the layered
            # block path. The ordinary fallback requires a value expression.
            state.attempt(rule)
            continue

        # 1. If any dependency is absent -> blocked.
        # Same two preferences as attempt(): a closure-check witness records
        # its require_closed before an injected member-validation require,
        # and a blocked count inside any contributes its later-arm refs.
        missing = [req for req in rule["requires"] if req not in state.symbols]
        if missing:
            if (
                guard_blocked is not None
                and guard_blocked.from_declaring_block
                and guard_blocked.missing
            ):
                state._record_blocked(
                    rule, guard_access, guard_blocked.category, list(guard_blocked.missing)
                )
                continue
            if guard_blocked is not None:
                causes = _box4_closure_causes(
                    rule, state.parsed.expr(rule["when"]), guard_blocked, missing, state.env(),
                )
                if causes:
                    state._record_blocked(rule, guard_access, guard_blocked.category, causes)
                    continue
            if guard_blocked is not None:
                if _is_closure_check_witness(rule, state.parsed.expr(rule["when"])):
                    state._record_blocked(
                        rule, guard_access, guard_blocked.category, list(guard_blocked.missing)
                    )
                    continue
                for name in _later_arm_names(guard_blocked):
                    if name not in missing:
                        missing.append(name)
            # After the recorded list, every cause the rule reaches
            # whatever the unanswered inputs are.
            for name in state._unconditional_causes(rule):
                if name not in missing:
                    missing.append(name)
            state.blocked.append({"artifact_id": rule["id"], "code": BLOCK_ABSENT, "missing": missing})
            disposition_row = {
                "artifact_id": rule["id"],
                "disposition": "blocked",
                "pins": []
            }
            disposition_row["code"] = "DEPENDENCY_ABSENT"
            disposition_row["missing"] = missing
            state.dispositions.append(disposition_row)
            state.resolved.add(rule["id"])
            continue

        # 2. Else if output symbol already published by another producer under conflict semantics -> inapplicable conflict-loser
        symbol = rule["publishes"]
        if symbol in state.symbols:
            winner = state.symbol_publisher.get(symbol)
            disposition_row = {
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "pins": []
            }
            if winner:
                disposition_row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
            state.dispositions.append(disposition_row)
            state.resolved.add(rule["id"])
            continue

        # 3. Else evaluate (fallback)
        access = AccessLog()
        try:
            guard = evaluate(state.parsed.expr(rule["when"]), state.env(), access)
        except EvalBlocked as exc:
            state._record_blocked(rule, access, exc.category, exc.missing)
            continue
        if not guard:
            disposition_row = {
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": state.ledger_pins_for(rule, access)
            }
            state.dispositions.append(disposition_row)
            state.resolved.add(rule["id"])
            continue

        try:
            value = evaluate(state.parsed.expr(rule["value"]), state.env(), access)
        except EvalBlocked as exc:
            state._record_blocked(rule, access, exc.category, exc.missing)
            continue

        pins = state.pins_for(rule, access)
        provenance = "assertion"
        for pin in pins:
            if pin.get("role") == "input" and pin.get("origin") == "declared_default":
                provenance = "declared_default"
                break
        schema_ver = "v1"
        body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
        finding = {
            "schema": f"derived-finding.{schema_ver}",
            "symbol": symbol,
            "value": body["value"],
            "version": schema_ver,
            "pins": pins,
        }
        if (resolution := closure_resolution(state, pins)) is not None:
            finding["resolution"] = resolution
        finding["id"] = derived_finding_id(finding)
        act = {"run_id": state.ctx.run_id, "finding": finding}
        state.schemas.validate_declared(finding)
        state.publications.append(Publication(act=act, finding=finding))

        state.symbol_publisher[symbol] = rule

        disposition_row = {
            "artifact_id": rule["id"],
            "disposition": "published",
            "pins": state.ledger_pins_for(rule, access)
        }
        disposition_row["finding_id"] = finding["id"]
        disposition_row["act_id"] = _content_id("act:publication:", act)
        disposition_row["symbol"] = symbol
        state.dispositions.append(disposition_row)

        state.symbols[symbol] = value
        if access.result_fact_type is not None:
            state.symbol_result_fact_types[symbol] = access.result_fact_type
        # Downstream refs to this symbol pin THIS derived finding, as an input.
        state.symbol_pin[symbol] = (finding["id"], schema_ver, "input", provenance)
        state.resolved.add(rule["id"])
