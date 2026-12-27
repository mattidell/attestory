"""The named steps of one attachment attempt, in the order they run.

Each step returns its result plus an early outcome: `None` to continue,
or the attempt's final outcome (`blocked` or an inapplicable/blocked
trigger result) to return at once."""

from __future__ import annotations

from decimal import (
    Decimal,
)
from typing import TYPE_CHECKING, Any
from packages.derivation.evaluator import (
    BLOCK_ABSENT,
    BLOCK_INVALID,
)
from packages.derivation.derived_enumeration import (
    derived_activity_present,
)
from packages.derivation.rule_ast.nodes import (
    CollectMembersExpr,
    CollectSubjectResultsExpr,
)
from packages.derivation.shapes import (
    has_adjustment_rows,
    has_conditional_parts,
    has_exclusive_adjustment_selection,
    is_attachment,
)
from packages.derivation.runner_parts.pins import closure_resolution, posture_pins
from packages.derivation.runner_parts.records import (
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _value_str,
    EXCLUSIVE_PRESENCE_CONFLICT,
    COMPLETENESS_VALUE_VIOLATION,
    _content_id,
    derived_finding_id,
    itemized_subject_results,
    _sorted_pins,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run



Outcome = str | None


def attachment_derived_rows(
    state: _Run, rule: dict[str, Any], requirement: dict[str, Any], governance_pins: list[dict[str, Any]],
) -> tuple[dict[str, tuple[tuple[str, str, str], ...]], Outcome]:
    """Gather each derived itemized row set; an unadmitted family or an
    uncovered subject blocks the attachment."""
    rule_id = rule["id"]
    derived_rows: dict[str, tuple[tuple[str, str, str], ...]] = {}
    for derived_spec in state._derived_attachment_rows(rule):
        family_id = derived_spec["source_family"]["id"]
        if family_id not in state.admissions:
            # Keep the threshold's missing-prerequisite diagnostic when
            # an unadmitted family also leaves required subtotals or
            # lines unavailable. Coverage still gates every itemized row.
            if "subtotals" in requirement:
                _, _, _, outcome = state._attachment_threshold_trigger(
                    requirement, governance_pins, rule_id,
                )
                if outcome is not None:
                    return derived_rows, outcome
            state._attachment_block(rule_id, "SOURCE_SET_UNCLOSED", [family_id], governance_pins)
            return derived_rows, "blocked"
        results = state._subject_results(derived_spec)
        missing_subjects = results.uncovered or results.blocked
        if missing_subjects:
            state._attachment_block(rule_id, BLOCK_INVALID, list(missing_subjects), governance_pins)
            return derived_rows, "blocked"
        derived_rows[derived_spec["symbol"]] = results.published
    return derived_rows, None


def attachment_requirement(
    state: _Run, rule_id: str, requirement: dict[str, Any], governance_pins: list[dict[str, Any]],
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], Outcome]:
    """Decide whether the attachment is required: `(required, base_pins,
    triggers, outcome)`."""
    if requirement.get("kind") == "family_nonempty":
        required, base_pins, triggers, outcome = state._attachment_family_nonempty_trigger(
            rule_id, requirement, governance_pins
        )
        if outcome is not None:
            return False, [], [], outcome
    elif requirement.get("kind") == "any_trigger":
        required = False
        base_pins = [state.ctx.adoption_pin, *list(state.ctx.governance_pins)]
        triggers = []
        for trigger in requirement["triggers"]:
            if trigger.get("kind") == "derived_activity":
                fact_type_id = trigger["fact_type"]["id"]
                active = derived_activity_present(
                    publications=state.publications,
                    dispositions=state.dispositions,
                    fact_type_id=fact_type_id,
                )
                citation = trigger["citation"]
                base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
                triggers.append({
                    "kind": "derived_activity",
                    "fact_type": fact_type_id,
                    "over": active,
                })
                required = required or active
            else:
                t_required, t_pins, t_triggers, outcome = state._attachment_threshold_trigger(
                    trigger, governance_pins, rule_id
                )
                if outcome is not None:
                    return False, [], [], outcome
                base_pins.extend(t_pins)
                triggers.extend(t_triggers)
                required = required or t_required
    else:
        required, base_pins, triggers, outcome = state._attachment_threshold_trigger(
            requirement, governance_pins, rule_id
        )
        if outcome is not None:
            return False, [], [], outcome
    return required, base_pins, triggers, None


def record_not_required(state: _Run, rule_id: str, base_pins: list[dict[str, Any]]) -> str:
    state.dispositions.append({
        "artifact_id": rule_id,
        "disposition": "inapplicable",
        "guard_result": False,
        "pins": _sorted_pins(base_pins),
    })
    state.resolved.add(rule_id)
    return "inapplicable"


def attachment_applicable_parts(
    state: _Run, rule: dict[str, Any], base_pins: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str], Outcome]:
    """Decide which parts apply: `(parts_to_run, omitted_parts,
    tie_out_violations, outcome)`."""
    rule_id = rule["id"]
    parts_to_run: list[dict[str, Any]] = rule["itemizations"]
    omitted_parts: list[dict[str, str]] = []
    tie_out_violations: list[str] = []
    if has_conditional_parts(rule):
        parts_to_run = []
        for part in rule["itemizations"]:
            status, detail = state._v12_part_status(part)
            if status == "unreadable":
                state._attachment_block(rule_id, BLOCK_ABSENT, [str(detail)], base_pins)
                return [], [], [], "blocked"
            if status == "applies":
                parts_to_run.append(part)
                continue
            omitted_parts.append({"part_id": part["part_id"], "reason": str(detail)})
            line_symbol = part["tie_out"]["line_symbol"]
            if line_symbol in state.symbols and Decimal(str(state.symbols[line_symbol])) != 0:
                tie_out_violations.append(f"{part['part_id']}:omitted_but_line_present")
    return parts_to_run, omitted_parts, tie_out_violations, None


def attachment_itemization_pins(
    state: _Run, rule: dict[str, Any], parts_to_run: list[dict[str, Any]], base_pins: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], Outcome]:
    """Require every itemization subtotal and line symbol, and pin them."""
    rule_id = rule["id"]
    itemization_pins: list[dict[str, Any]] = []
    if is_attachment(rule):
        itemization_symbols = sorted({
            symbol
            for part in parts_to_run
            for symbol in (
                part["tie_out"]["line_symbol"],
                *(row_set["subtotal_symbol"] for row_set in part["row_sets"]),
                *([part["tie_out"]["limited_to"]["symbol"]] if has_conditional_parts(rule) and isinstance(part["tie_out"].get("limited_to"), dict) else []),
            )
        })
        if has_adjustment_rows(rule):
            adjustment_symbols: list[str] = []
            for part in rule["itemizations"]:
                has_selection = False
                for adjustment in part["adjustment_rows"]:
                    selection = adjustment.get("selection")
                    if isinstance(selection, dict):
                        has_selection = True
                        status, spec = state._select_adjustment(adjustment)
                        if status == "refuse":
                            missing = [f"{part['part_id']}:{adjustment['kind']}"]
                            if (
                                has_exclusive_adjustment_selection(rule)
                                and adjustment.get("kind") == "nominee_distribution"
                            ):
                                # The legacy/new nominee collision has a
                                # shared bounded refusal vocabulary with
                                # line 2b.  Keep the internal exclusive
                                # diagnostic, but expose the same marker
                                # on both dependents' durable ledgers.
                                from packages.tax.nominee_consequences import BOTH_PRESENT_MISSING
                                missing = [BOTH_PRESENT_MISSING]
                            block_code = (
                                "DEPENDENCY_INVALID"
                                if (
                                    has_exclusive_adjustment_selection(rule)
                                    and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                                    and adjustment.get("kind") == "nominee_distribution"
                                )
                                else EXCLUSIVE_PRESENCE_CONFLICT
                            )
                            state._attachment_block(
                                rule_id,
                                block_code,
                                missing,
                                base_pins,
                            )
                            return [], "blocked"
                        if status == "ok" and spec is not None:
                            adjustment_symbols.append(spec["subtotal_symbol"])
                    else:
                        adjustment_symbols.append(adjustment["subtotal_symbol"])
                adjustment_symbols.extend(part["tie_out"]["positive_subtotals"])
                # A legacy direct row's tie-out may carry its subtotal
                # only at the tie-out level.  For an exclusive row, the
                # selected path above is the sole required adjustment
                # subtotal; the tie-out list intentionally also names
                # the unselected alternative(s).
                if not has_selection:
                    adjustment_symbols.extend(part["tie_out"]["adjustment_subtotals"])
            itemization_symbols = sorted(set(itemization_symbols) | set(adjustment_symbols))
        missing_itemization = [symbol for symbol in itemization_symbols if symbol not in state.symbols]
        if missing_itemization:
            state._attachment_block(rule_id, BLOCK_ABSENT, missing_itemization, base_pins)
            return [], "blocked"
        itemization_pins = [state._symbol_pin_entry(symbol) for symbol in itemization_symbols]
    return itemization_pins, None


def attachment_completeness(
    state: _Run, rule: dict[str, Any], base_pins: list[dict[str, Any]],
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, str]], Outcome]:
    """Check required answers: `(answers_value, answer_pins,
    named_obligations, outcome)`."""
    rule_id = rule["id"]
    # Completeness: every required answer's presence is checked
    # independently before any value is read (ADR-0036 decision 4) - a
    # missing answer never masks, nor is masked by, another's presence.
    completeness = rule.get("completeness", {})
    answer_specs: dict[str, dict[str, Any]] = {a["symbol"]: a for a in completeness.get("required_answers", [])}
    required_answers: list[str] = list(answer_specs)
    branch_requirements = completeness.get("branch_requirements", [])

    missing_answers: list[str] = [s for s in required_answers if s not in state.symbols]
    triggered_extra_symbols: list[str] = []
    named_obligations: list[dict[str, str]] = []
    # An answer only another branch asks for counts once that branch applies, so
    # one left over from an earlier answer opens nothing. Branches are taken in
    # whatever order they open; those that never do are left out.
    waiting = list(branch_requirements)
    added = {extra["symbol"] for branch in branch_requirements for extra in branch.get("adds_required", [])}
    asked = set(required_answers) | {branch["when_answer"]["symbol"] for branch in branch_requirements} - added
    while opened := [
        branch for branch in waiting
        if (trigger := branch["when_answer"])["symbol"] in asked
        # An absent trigger answer is already counted in missing_answers; its
        # branch is skipped, not guessed at (presence before value).
        and trigger["symbol"] in state.symbols
        and str(state.symbols[trigger["symbol"]]) == trigger["equals"]
    ]:
        waiting = [branch for branch in waiting if branch not in opened]
        for branch in opened:
            for extra in branch.get("adds_required", []):
                extra_symbol = extra["symbol"]
                asked.add(extra_symbol)
                triggered_extra_symbols.append(extra_symbol)
                answer_specs[extra_symbol] = extra
                if extra_symbol not in state.symbols:
                    missing_answers.append(extra_symbol)
            for obligation in branch.get("names_obligations", []):
                named_obligations.append(dict(obligation))

    missing_answers = sorted(set(missing_answers))
    if missing_answers:
        answer_pins = list(base_pins)
        for s in required_answers + triggered_extra_symbols:
            if s in state.symbols:
                answer_pins.append(state._symbol_pin_entry(s))
        state._attachment_block(rule_id, BLOCK_ABSENT, missing_answers, answer_pins)
        return {}, [], [], "blocked"

    used_answer_symbols = sorted(set(required_answers) | set(triggered_extra_symbols))

    # ADR-0055 Decision 2/3: presence is checked first, independently
    # per answer, above; a "value"-checked answer already found present
    # is now compared to its declared required value. A mismatch is a
    # completeness violation distinct from absence - the current
    # finding read here is the exact one the presence check already
    # confirmed exists, never a new lookup. One pass names every
    # currently violated answer, never only the first.
    violated_answers = sorted(
        f"{s}={_value_str(state.symbols[s])}"
        for s in used_answer_symbols
        if answer_specs[s].get("check") == "value"
        and _value_str(state.symbols[s]) != answer_specs[s]["equals"]
    )
    if violated_answers:
        answer_pins = [state._symbol_pin_entry(s) for s in used_answer_symbols]
        state._attachment_block(
            rule_id, COMPLETENESS_VALUE_VIOLATION, violated_answers, base_pins + answer_pins
        )
        return {}, [], [], "blocked"

    answers_value = {s: _value_str(state.symbols[s]) for s in used_answer_symbols}
    answer_pins = [state._symbol_pin_entry(s) for s in used_answer_symbols]
    return answers_value, answer_pins, named_obligations, None




def itemize_row_sets(
    state: _Run,
    part: dict[str, Any],
    derived_rows: dict[str, tuple[tuple[str, str, str], ...]],
    tie_out_violations: list[str],
) -> tuple[list[dict[str, Any]], Decimal, list[dict[str, Any]]]:
    """One part's positive row sets: `(row_sets_value, part_sum, row_pins)`.

    Rows pin the member findings collect_members gathers from the same
    closed family, at the same horizon, lines 2b/3b already collected."""
    row_pins: list[dict[str, Any]] = []
    row_sets_value: list[dict[str, Any]] = []
    part_sum = Decimal(0)
    for row_set in part["row_sets"]:
        rows_spec = row_set["rows"]
        if isinstance(state.parsed.row_source(rows_spec), CollectSubjectResultsExpr):
            entries = derived_rows[rows_spec["symbol"]]
            pins = [
                {"role": "input", "id": fid, "version": version, "origin": "derived"}
                for fid, version, _ in entries
            ]
            entries = itemized_subject_results(rows_spec, entries)
            values = [value for _, _, value in entries]
            fids = [fid for fid, _, _ in entries]
        else:
            fact_name = rows_spec["member_fact_type"]["id"]
            values = state.sources.get(fact_name, [])
            fids = state.source_fids.get(fact_name, [])
            pins = [
                {"role": "input", "id": fid, "version": state.source_finding_version(fid),
                 **{"origin": "assertion"}}
                for fid in fids
            ]
        rows = [{"finding_id": fid, "value": val} for val, fid in zip(values, fids)]
        row_sum = sum((Decimal(v) for v in values), Decimal(0))
        subtotal_symbol = row_set["subtotal_symbol"]
        subtotal_value = Decimal(str(state.symbols[subtotal_symbol]))
        row_sets_value.append({
            "source_family": rows_spec["source_family"],
            "rows": rows,
            "row_sum": _value_str(row_sum),
            "subtotal": {"symbol": subtotal_symbol, "value": _value_str(subtotal_value)},
        })
        if row_sum != subtotal_value:
            tie_out_violations.append(
                f"{part['part_id']}:{rows_spec['source_family']['id']}:{subtotal_symbol}"
            )
        part_sum += row_sum
        row_pins.extend(pins)
    return row_sets_value, part_sum, row_pins


def itemize_adjustment_rows(
    state: _Run,
    rule: dict[str, Any],
    part: dict[str, Any],
    part_sum: Decimal,
    governance_pins: list[dict[str, Any]],
    tie_out_violations: list[str],
) -> tuple[list[dict[str, Any]], Decimal, list[dict[str, Any]], Outcome]:
    """One part's adjustment rows: `(adjustment_rows_value, part_sum,
    row_pins, outcome)`. Each adjustment is subtracted from `part_sum` in
    declared order."""
    rule_id = rule["id"]
    row_pins: list[dict[str, Any]] = []
    adjustment_rows_value: list[dict[str, Any]] = []
    positive_subtotals = [
        row_set["subtotal_symbol"] for row_set in part["row_sets"]
    ]
    declared_adjustment_subtotals: list[str] = []
    for row in part["adjustment_rows"]:
        if "selection" in row:
            declared_adjustment_subtotals.extend(
                path["subtotal_symbol"] for path in row["selection"]["paths"]
            )
        else:
            declared_adjustment_subtotals.append(row["subtotal_symbol"])
    tie_out = part["tie_out"]
    if (
        tie_out["positive_subtotals"] != positive_subtotals
        or tie_out["adjustment_subtotals"] != declared_adjustment_subtotals
    ):
        tie_out_violations.append(f"{part['part_id']}:tie_out_declaration")
    for adjustment in part["adjustment_rows"]:
        status, spec = state._select_adjustment(adjustment)
        if status == "refuse":
            missing = [f"{part['part_id']}:{adjustment['kind']}"]
            if (
                has_exclusive_adjustment_selection(rule)
                and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                and adjustment.get("kind") == "nominee_distribution"
            ):
                from packages.tax.nominee_consequences import BOTH_PRESENT_MISSING
                missing = [BOTH_PRESENT_MISSING]
            block_code = (
                "DEPENDENCY_INVALID"
                if (
                    has_exclusive_adjustment_selection(rule)
                    and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                    and adjustment.get("kind") == "nominee_distribution"
                )
                else EXCLUSIVE_PRESENCE_CONFLICT
            )
            state._attachment_block(
                rule_id,
                block_code,
                missing,
                governance_pins,
            )
            return [], part_sum, [], "blocked"
        if status == "omit" or spec is None:
            continue
        rows_spec = spec["rows_spec"]
        rows, extra_pins = state._collect_row_source(rows_spec)
        row_sum = sum((Decimal(str(row["value"])) for row in rows), Decimal(0))
        subtotal_symbol = spec["subtotal_symbol"]
        if subtotal_symbol not in state.symbols:
            state._attachment_block(
                rule_id, BLOCK_ABSENT, [subtotal_symbol], governance_pins
            )
            return [], part_sum, [], "blocked"
        subtotal_value = Decimal(str(state.symbols[subtotal_symbol]))
        members = isinstance(state.parsed.row_source(rows_spec), CollectMembersExpr)
        source_ref = rows_spec["source_family"] if members else rows_spec.get("fact_type")
        adjustment_rows_value.append({
            "kind": spec["kind"],
            "label": spec["label"],
            "sign": spec["sign"],
            **({"source_family": source_ref} if members else {"fact_type": source_ref}),
            "rows": rows,
            "row_sum": _value_str(row_sum),
            "signed_sum": _value_str(-row_sum),
            "subtotal": {"symbol": subtotal_symbol, "value": _value_str(subtotal_value)},
        })
        if any(Decimal(str(row["value"])) < 0 for row in rows) or row_sum != subtotal_value:
            tie_out_violations.append(
                f"{part['part_id']}:{source_ref}:{subtotal_symbol}"
            )
        part_sum -= row_sum
        row_pins.extend(extra_pins)
    return adjustment_rows_value, part_sum, row_pins, None


def itemize_parts(
    state: _Run,
    rule: dict[str, Any],
    parts_to_run: list[dict[str, Any]],
    derived_rows: dict[str, tuple[tuple[str, str, str], ...]],
    governance_pins: list[dict[str, Any]],
    tie_out_violations: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Outcome]:
    """Itemize each part and tie its row-sum out to its named line:
    `(itemizations_value, row_pins, outcome)`."""
    itemizations_value: list[dict[str, Any]] = []
    row_pins: list[dict[str, Any]] = []
    for part in parts_to_run:
        row_sets_value, part_sum, set_pins = itemize_row_sets(state, part, derived_rows, tie_out_violations)
        row_pins.extend(set_pins)
        adjustment_rows_value: list[dict[str, Any]] = []
        if has_adjustment_rows(rule):
            adjustment_rows_value, part_sum, adjustment_pins, outcome = itemize_adjustment_rows(
                state, rule, part, part_sum, governance_pins, tie_out_violations
            )
            if outcome is not None:
                return [], [], outcome
            row_pins.extend(adjustment_pins)
        tie_symbol = part["tie_out"]["line_symbol"]
        line_value = Decimal(str(state.symbols[tie_symbol]))
        itemizations_value.append({
            "part_id": part["part_id"],
            "row_sets": row_sets_value,
            **({"adjustment_rows": adjustment_rows_value} if has_adjustment_rows(rule) else {}),
            "part_sum": _value_str(part_sum),
            "tie_out": {"line_symbol": tie_symbol, "line_value": _value_str(line_value)},
            **(
                {
                    "limited_to": {
                        "symbol": part["tie_out"]["limited_to"]["symbol"],
                        "label": part["tie_out"]["limited_to"]["label"],
                        "value": _value_str(Decimal(str(state.symbols[part["tie_out"]["limited_to"]["symbol"]]))),
                    },
                    "not_counted": _value_str(part_sum - line_value),
                }
                if has_conditional_parts(rule) and isinstance(part["tie_out"].get("limited_to"), dict)
                else {}
            ),
        })
        expected_line = part_sum
        if has_conditional_parts(rule) and isinstance(part["tie_out"].get("limited_to"), dict):
            expected_line = min(part_sum, Decimal(str(state.symbols[part["tie_out"]["limited_to"]["symbol"]])))
        if expected_line != line_value:
            tie_out_violations.append(f"{part['part_id']}:{tie_symbol}")
    return itemizations_value, row_pins, None


def publish_attachment(
    state: _Run,
    rule: dict[str, Any],
    base_pins: list[dict[str, Any]],
    triggers: list[dict[str, Any]],
    itemization_pins: list[dict[str, Any]],
    answer_pins: list[dict[str, Any]],
    row_pins: list[dict[str, Any]],
    itemizations_value: list[dict[str, Any]],
    answers_value: dict[str, str],
    named_obligations: list[dict[str, str]],
    omitted_parts: list[dict[str, str]],
) -> str:
    """Publish the attachment's finding, pinned to every subtotal,
    itemization row and answer consumed."""
    rule_id = rule["id"]
    value = {
        "required": True,
        "triggers": triggers,
        "itemizations": itemizations_value,
        "answers": answers_value,
        "named_obligations": named_obligations,
        **({"omitted_parts": omitted_parts} if has_conditional_parts(rule) else {}),
    }
    symbol = rule["publishes"]
    # A part omitted because its family is empty, or a derived row set, reads
    # the family's admission without any row of its own to pin.
    consulted = [spec["source_family"]["id"] for spec in state._derived_attachment_rows(rule)]
    consulted += [
        part["authority"]["source_family"]["id"] for part in rule.get("itemizations", [])
        if part.get("applies_when") == "family_nonempty"
    ]
    closure_pins = [pin for family_id in consulted for pin in posture_pins(state, family_id)]
    pins = _sorted_pins(base_pins + itemization_pins + answer_pins + row_pins + closure_pins)
    schema_ver = "v1"
    body = {"symbol": symbol, "value": value, "pins": pins}
    finding = {
        "schema": f"derived-finding.{schema_ver}",
        "symbol": symbol,
        "value": value,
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
    state.dispositions.append({
        "artifact_id": rule_id,
        "disposition": "published",
        "pins": pins,
        "finding_id": finding["id"],
        "act_id": _content_id("act:publication:", act),
        "symbol": symbol,
    })
    state.symbols[symbol] = value
    state.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion")
    state.resolved.add(rule_id)
    return "published"
