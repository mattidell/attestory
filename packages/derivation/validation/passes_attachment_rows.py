"""Passes 10b and 10c of package validation: attachment row sets and adjustment rows."""

from __future__ import annotations

from typing import Any, Mapping

from packages.derivation.shapes import has_adjustment_rows, has_conditional_parts, has_derived_rows, is_attachment, is_rule
from packages.derivation.validation.closure import (
    CLOSURE_MAPPING_SCHEMAS,
    _V11_ADJUSTMENT_SLOTS,
    _V3_ADJUSTMENT_BINDINGS,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.selection import _derived_attachment_authority_matches, v13_selection_declarations
from packages.derivation.validation.walkers import _exact_pin_key


def _reads_another_box_of_the_family(
    part: Mapping[str, Any],
    row_set: Mapping[str, Any],
    family: Mapping[str, Any],
    publishers: Mapping[str, list[dict[str, Any]]],
    fact_types: Mapping[tuple[str, str], Any],
) -> bool:
    """A limited part may list another box on the family's statements, such as box 6 beside box 1.

    The family closes the list of statements, not that box, so the part's limit has to say how
    much counts. The subtotal adds up one result for each statement, which is the box itself."""
    member = _exact_pin_key(row_set["rows"]["member_fact_type"])
    totals = publishers.get(row_set["subtotal_symbol"], [])
    if part["tie_out"].get("limited_to") is None or member is None or member not in fact_types or len(totals) != 1:
        return False
    declarations = v13_selection_declarations(totals[0])
    if len(declarations) < 2:
        return False
    active, *others, empty = declarations
    reads = active.get("reads_subject_results", [])
    if len(reads) != 1 or reads[0]["subject"]["id"] != family["member_predicate"]["fact_type"]:
        return False
    subject, symbol = reads[0]["subject"], reads[0]["symbol"]
    statement, box = fact_types.get((subject["id"], subject["version"])), fact_types[member]
    results = publishers.get(symbol, [])
    return (
        statement is not None
        and box["identity_keys"] == statement["identity_keys"]
        and box["value_schema"].get("type") == "number"
        and len(results) == 1
        and is_rule(results[0])
        and results[0].get("role") == "computation"
        and results[0].get("subject") == subject
        and results[0].get("requires") == [member[0]]
        and results[0].get("when") is True
        and results[0].get("value") == {"op": "ref", "name": member[0]}
        and active.get("activity") == {"kind": "source_nonempty", "member_fact_types": [subject]}
        and active.get("requires") == []
        and active.get("when") == {"op": "require_closed", "source_set": family["id"]}
        and active.get("value") == {"op": "add", "args": [{"op": "collect", "name": symbol, "source_set": family["id"]}]}
        and all(path.get("value") == {"op": "block", "code": "DEPENDENCY_ABSENT"} for path in others)
        and empty.get("when") is True
        and type(empty.get("value")) is int and empty["value"] == 0
    )


def check_attachment_row_sets(ctx: ValidationContext) -> None:
    """Pass 10b: each row set belongs to its declared family, and derived rows share authority."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    resolved = ctx.resolved
    fact_types_by_key = ctx.fact_types_by_key

    families_by_key = ctx.families_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] == "source-family.v1"
    }
    compositions_by_key = ctx.compositions_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] == "taxable-interest-composition.v1"
    }
    row_publishers = ctx.row_publishers
    closure_members: set[tuple[tuple[str, str] | None, tuple[str, str] | None]] = set()
    for _, member in resolved:
        if isinstance(member.get("publishes"), str):
            row_publishers.setdefault(member["publishes"], []).append(member)
        if member["schema"] in CLOSURE_MAPPING_SCHEMAS:
            for entry in member.get("families", [member]):
                closure_members.add((_exact_pin_key(entry.get("family")), _exact_pin_key(entry.get("member_fact_type"))))
    bound_row_symbols = {key[0] for key in fact_types_by_key} | {
        binding.get("symbol") for binding in package.get("input_bindings", [])
    }
    derived_row_families = ctx.derived_row_families
    derived_subtotal_families = ctx.derived_subtotal_families
    for pin, citizen in resolved:
        if not is_attachment(citizen):
            continue
        if has_derived_rows(citizen):
            part_ids = [part["part_id"] for part in citizen["itemizations"]]
            if len(set(part_ids)) != len(part_ids):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_ROW_PART_ID_CONFLICT",
                    "itemization part ids must be unique",
                ))
        column_sources: dict[str, str] = {}
        for part in citizen["itemizations"]:
            for row_set in part["row_sets"]:
                subtotal = row_set["subtotal_symbol"]
                source = row_set["rows"]["op"]
                if column_sources.setdefault(subtotal, source) != source:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_ROW_SOURCE_CONFLICT",
                        f"column {subtotal!r} admits both derived and asserted rows",
                    ))
        for part in citizen["itemizations"]:
            actual_slots: list[tuple[str, str, str]] = []
            another_box = False
            for row_set in part["row_sets"]:
                rows = row_set["rows"]
                family_pin = rows["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                if family is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_FAMILY_ABSENT",
                                              f"part {part['part_id']!r} names absent family {family_pin}"))
                    continue
                if rows["op"] == "collect_subject_results":
                    if not _derived_attachment_authority_matches(
                        part, row_set, family, row_publishers, fact_types_by_key, closure_members, bound_row_symbols,
                    ):
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH",
                            f"part {part['part_id']!r} must share an exact publisher, subject and closure with its subtotal",
                        ))
                    else:
                        derived_row_families.setdefault(rows["publisher"]["id"], set()).add(family["id"])
                        derived_row_families.setdefault(row_publishers[row_set["subtotal_symbol"]][0]["id"], set()).add(family["id"])
                        derived_subtotal_families[row_set["subtotal_symbol"]] = family["id"]
                    continue
                if has_conditional_parts(citizen) and rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"] \
                        and len(part["row_sets"]) == 1 and part["authority"] == {"kind": "single_family", "source_family": family_pin} \
                        and _reads_another_box_of_the_family(part, row_set, family, row_publishers, fact_types_by_key):
                    another_box = True
                    continue
                if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_MEMBER_MISMATCH",
                                              f"part {part['part_id']!r} row member does not equal family {family['id']!r} canonical predicate"))
                if row_set["subtotal_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_SUBTOTAL_MISMATCH",
                                              f"part {part['part_id']!r} row subtotal is not authorized by family {family['id']!r}"))
                actual_slots.append((family["id"], family["version"], row_set["subtotal_symbol"]))
            if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part["row_sets"]):
                continue  # The derived-row authority check above covers the entire part.
            authority = part["authority"]
            if authority["kind"] == "single_family":
                family_pin = authority["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                authority_slots: list[tuple[str, str, str]] = [] if family is None else [(family["id"], family["version"], family["authorizes_subtotal"])]
                if actual_slots != authority_slots and not another_box:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} row sets {actual_slots} do not exactly equal authority {authority_slots}"))
                limited_to = part["tie_out"].get("limited_to") if has_conditional_parts(citizen) else None
                if limited_to is not None:
                    # v12: a limited part's line is the lesser of the rows' subtotal and the limit,
                    # so it is not the family subtotal; the limit must be a published symbol
                    # distinct from the line and the subtotal (row-set checks above still apply).
                    if limited_to["symbol"] not in row_publishers:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LIMIT_SYMBOL_ABSENT",
                                                  f"part {part['part_id']!r} limit symbol {limited_to['symbol']!r} is not published by a package rule"))
                    if limited_to["symbol"] in {part["tie_out"]["line_symbol"], *(rs["subtotal_symbol"] for rs in part["row_sets"])}:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LIMIT_SYMBOL_ABSENT",
                                                  f"part {part['part_id']!r} limit symbol must differ from its line and row subtotal"))
                elif family is not None and part["tie_out"]["line_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r} line symbol does not equal its family subtotal"))
                if has_conditional_parts(citizen) and part.get("applies_when") == "line_nonzero" \
                        and part["tie_out"]["line_symbol"] not in row_publishers:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r} applies on its line, which no package rule publishes"))
            else:
                if has_conditional_parts(citizen) and (
                    part.get("applies_when") == "family_nonempty" or part["tie_out"].get("limited_to") is not None
                ):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r}: applies_when family_nonempty and limited_to need a single-family authority"))
                comp_pin = authority["composition"]
                comp = compositions_by_key.get((comp_pin["id"], comp_pin["version"]))
                authority_slots = [] if comp is None else [
                    (slot["source_family"]["id"], slot["source_family"]["version"], slot["authorizes_subtotal"])
                    for slot in comp["constituents"]
                ]
                if sorted(actual_slots) != sorted(authority_slots) or len(actual_slots) != len(authority_slots):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} row sets {actual_slots} do not exactly equal composition slots {authority_slots}"))
                if comp is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_ABSENT",
                                              f"part {part['part_id']!r} names absent composition {comp_pin}"))
                elif part["tie_out"]["line_symbol"] != comp["publishes"]:
                    subtractive_positive_basis = (
                        has_adjustment_rows(citizen)
                        and part["tie_out"].get("operation") == "subtract"
                        and bool(part.get("adjustment_rows"))
                        and comp.get("publishes") == "tax.us.2025.interest.positive-total"
                        and part["tie_out"]["line_symbol"] == "tax.us.2025.interest.taxable-total"
                    )
                    if not subtractive_positive_basis:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                                  f"part {part['part_id']!r} line symbol does not equal composition publication"))


def check_adjustment_rows(ctx: ValidationContext) -> None:
    """Pass 10c: the subtractive tie-out surface and the signed whole-part joins."""
    from packages.derivation.package_validation import MemberIssue

    issues = ctx.issues
    resolved = ctx.resolved
    fact_types_by_key = ctx.fact_types_by_key
    families_by_key = ctx.families_by_key
    compositions_by_key = ctx.compositions_by_key

    for pin, citizen in resolved:
        if not has_adjustment_rows(citizen):
            continue
        for part in citizen["itemizations"]:
            actual_positive = [row_set["subtotal_symbol"] for row_set in part["row_sets"]]
            actual_adjustments: list[str] = []
            for row in part["adjustment_rows"]:
                if "selection" in row:
                    actual_adjustments.extend(path["subtotal_symbol"] for path in row["selection"]["paths"])
                else:
                    actual_adjustments.append(row["subtotal_symbol"])
            tie_out = part["tie_out"]
            if tie_out["positive_subtotals"] != actual_positive:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_SURFACE_MISMATCH",
                    f"part {part['part_id']!r} positive tie-out surface does not equal row sets",
                ))
            if tie_out["adjustment_subtotals"] != actual_adjustments:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_SURFACE_MISMATCH",
                    f"part {part['part_id']!r} adjustment tie-out surface does not equal adjustment rows",
                ))
            if tie_out["operation"] != "subtract":
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_OPERATION_INVALID",
                    f"part {part['part_id']!r} must use the existing subtract vocabulary",
                ))
            if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part["row_sets"]):
                continue  # The derived-row authority admits no adjustment surface.
            actual_slots = []
            for row_set in part["row_sets"]:
                rows = row_set["rows"]
                family_pin = rows["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                if family is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_FAMILY_ABSENT",
                                              f"part {part['part_id']!r} names absent family {family_pin}"))
                    continue
                if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_MEMBER_MISMATCH",
                                              f"part {part['part_id']!r} row member does not equal family {family['id']!r} canonical predicate"))
                if row_set["subtotal_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_SUBTOTAL_MISMATCH",
                                              f"part {part['part_id']!r} row subtotal is not authorized by family {family['id']!r}"))
                actual_slots.append((family["id"], family["version"], row_set["subtotal_symbol"]))
            for adjustment in part["adjustment_rows"]:
                expected_binding = _V3_ADJUSTMENT_BINDINGS.get(adjustment["kind"])
                if expected_binding is not None:
                    expected_label, _expected_family_token = expected_binding
                    if adjustment["label"] != expected_label:
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_LABEL_MISMATCH",
                            f"part {part['part_id']!r} kind {adjustment['kind']!r} requires label {expected_label!r}",
                        ))
                sources: list[tuple[dict[str, Any], str]] = []
                if "selection" in adjustment:
                    selection = adjustment["selection"]
                    paths = selection.get("paths", [])
                    path_ids = [path.get("id") for path in paths]
                    if selection.get("mode") != "exclusive_presence":
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_MODE_INVALID",
                            f"part {part['part_id']!r} exclusive_presence must declare mode exclusive_presence",
                        ))
                    if len(paths) != 2 or len(set(path_ids)) != len(path_ids):
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_PATHS_INVALID",
                            f"part {part['part_id']!r} exclusive_presence must declare exactly two uniquely identified paths",
                        ))
                    if selection.get("conflict") != "refuse":
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_CONFLICT_UNDECLARED",
                            f"part {part['part_id']!r} exclusive_presence must declare conflict refuse",
                        ))
                    for path in adjustment["selection"]["paths"]:
                        sources.append((path["rows"], path["subtotal_symbol"]))
                else:
                    sources.append((adjustment["rows"], adjustment["subtotal_symbol"]))
                for rows, subtotal_symbol in sources:
                    if rows.get("op") == "enumerate_published":
                        ft = rows["fact_type"]
                        if (ft["id"], ft["version"]) not in fact_types_by_key:
                            issues.append(MemberIssue(
                                pin["id"], pin["version"], "ATTACHMENT_ENUMERATE_FACT_TYPE_ABSENT",
                                f"part {part['part_id']!r} enumerate_published names absent fact type {ft}",
                            ))
                        continue
                    family_pin = rows["source_family"]
                    if expected_binding is not None:
                        _expected_label, expected_family_token = expected_binding
                        actual_family_token = family_pin["id"].rsplit(".", 1)[-1]
                        if actual_family_token != expected_family_token:
                            issues.append(MemberIssue(
                                pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_AUTHORITY_MISMATCH",
                                f"part {part['part_id']!r} kind {adjustment['kind']!r} requires the {expected_family_token!r} class authority, got {family_pin!r}",
                            ))
                    family = families_by_key.get((family_pin["id"], family_pin["version"]))
                    if family is None:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT",
                                                  f"part {part['part_id']!r} names absent adjustment family {family_pin}"))
                        continue
                    if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_MEMBER_MISMATCH",
                                                  f"part {part['part_id']!r} adjustment member does not equal family {family['id']!r} canonical predicate"))
                    if subtotal_symbol != family["authorizes_subtotal"]:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_SUBTOTAL_MISMATCH",
                                                  f"part {part['part_id']!r} adjustment subtotal is not authorized by family {family['id']!r}"))
            if (
                pin["id"] == "tax.us.2025.rule.attachment.schedule-b"
                and pin["version"] == "v4"
            ):
                actual_adjustment_slots = [
                    (adjustment["rows"]["source_family"]["id"], adjustment["subtotal_symbol"])
                    for adjustment in part["adjustment_rows"]
                ]
                expected_adjustment_slots = list(_V11_ADJUSTMENT_SLOTS) if part["part_id"] == "part-i-interest" else []
                if sorted(actual_adjustment_slots) != sorted(expected_adjustment_slots) or len(actual_adjustment_slots) != len(expected_adjustment_slots):
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_CLASS_SURFACE_MISMATCH",
                        f"v11 Schedule B part {part['part_id']!r} adjustment slots {actual_adjustment_slots} do not equal the exact three-class surface",
                    ))
            authority = part["authority"]
            if authority["kind"] == "single_family":
                family_pin = authority["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                authority_slots = [] if family is None else [(family["id"], family["version"], family["authorizes_subtotal"])]
                if actual_slots != authority_slots:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} positive row sets do not equal authority"))
            else:
                comp_pin = authority["composition"]
                comp = compositions_by_key.get((comp_pin["id"], comp_pin["version"]))
                authority_slots = [] if comp is None else [
                    (slot["source_family"]["id"], slot["source_family"]["version"], slot["authorizes_subtotal"])
                    for slot in comp["constituents"]
                ]
                if sorted(actual_slots) != sorted(authority_slots) or len(actual_slots) != len(authority_slots):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} positive row sets do not equal composition slots"))
                if comp is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_ABSENT",
                                              f"part {part['part_id']!r} names absent composition {comp_pin}"))
                elif tie_out["line_symbol"] != comp["publishes"]:
                    subtractive_positive_basis = (
                        has_adjustment_rows(citizen)
                        and tie_out.get("operation") == "subtract"
                        and bool(part.get("adjustment_rows"))
                        and comp.get("publishes") == "tax.us.2025.interest.positive-total"
                        and tie_out["line_symbol"] == "tax.us.2025.interest.taxable-total"
                    )
                    if not subtractive_positive_basis:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                                  f"part {part['part_id']!r} line symbol does not equal composition publication"))
