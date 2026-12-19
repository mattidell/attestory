"""Pass 7 of package validation: composition obligations and the core successor graph."""

from __future__ import annotations

from packages.derivation.shapes import has_declared_shape, is_rule
from packages.derivation.validation.closure import (
    _PAIRING_SCOPED_LINE2B_SUBTOTALS,
    _V11_ADJUSTMENT_SLOTS,
    _V6_ADJUSTMENT_SLOTS,
    _V7_ADJUSTMENT_FAMILIES,
    _V7_ADJUSTMENT_SUBTOTALS,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import _rule_expression_nodes
from packages.derivation.validation.walkers import (
    _iter_ref_names,
    _iter_require_closed_source_sets,
)


def check_composition_obligations(ctx: ValidationContext) -> None:
    """Pass 7: each obligated composition has a member, a producer and a slot bijection."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    package_id = ctx.package_id
    issues = ctx.issues
    resolved = ctx.resolved

    # 7. Composition obligations & Slot bijection (ADR-0028 decision 6)
    for S in package.get("composition_obligations", []):
        comp_member = None
        for pin, citizen in resolved:
            if pin["role"] == "composition" and citizen.get("publishes") == S:
                comp_member = (pin, citizen)
                break
        # Schedule B interest-adjustment route: line 2b publishes taxable-total
        # after subtracting closed adjustment classes from the positive composition.
        # The selected composition citizen publishes the positive-total basis, not
        # taxable-total; resolve composition through the producer pin instead of
        # requiring a second selected version of the same composition id. This is a
        # structural fact about rule.form1040-line2b (v4 and its v5 successor),
        # not about which package version adopts it, so no package-version gate
        # is applied here.
        if comp_member is None and S == "tax.us.2025.interest.taxable-total":
            for pin, citizen in resolved:
                if (
                    is_rule(citizen)
                    and citizen.get("publishes") == S
                    and pin["id"] == "tax.us.2025.rule.form1040-line2b"
                ):
                    r_comp = citizen.get("composition")
                    if not isinstance(r_comp, dict):
                        break
                    for cpin, ccitizen in resolved:
                        if (
                            cpin["role"] == "composition"
                            and cpin["id"] == r_comp.get("id")
                            and cpin["version"] == r_comp.get("version")
                            and ccitizen.get("publishes") == "tax.us.2025.interest.positive-total"
                        ):
                            comp_member = (cpin, ccitizen)
                            break
                    break
        if comp_member is None:
            issues.append(MemberIssue(package_id, "", "COMPOSITION_MEMBER_MISSING",
                                      f"composition member publishing {S!r} is missing from package"))
        else:
            comp_pin, comp_citizen = comp_member
            prod_rule = None
            for pin, citizen in resolved:
                if is_rule(citizen) and citizen["publishes"] == S:
                    prod_rule = (pin, citizen)
                    break
            if prod_rule is None:
                issues.append(MemberIssue(package_id, "", "COMPOSITION_PRODUCER_MISSING",
                                          f"producing rule for obligated composition symbol {S!r} is missing from package"))
            else:
                rule_pin, rule_citizen = prod_rule
                r_comp = rule_citizen.get("composition")
                if r_comp is None:
                    issues.append(MemberIssue(rule_pin["id"], rule_pin["version"], "COMPOSITION_PIN_MISSING",
                                              f"rule {rule_pin['id']} publishes composition symbol {S!r} but is missing composition pin"))
                elif r_comp["id"] != comp_pin["id"] or r_comp["version"] != comp_pin["version"]:
                     issues.append(MemberIssue(rule_pin["id"], rule_pin["version"], "COMPOSITION_PIN_MISMATCH",
                                               f"rule {rule_pin['id']} composition pin resolves to {r_comp['id']} {r_comp['version']}, expected {comp_pin['id']} {comp_pin['version']}"))
                comp_constituents = {c["authorizes_subtotal"] for c in comp_citizen.get("constituents", [])}
                rule_requires = set(rule_citizen.get("requires", []))
                v11_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] in {"v4", "v5"}
                )
                v6_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v6"
                )
                v7_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v7"
                )
                declared_selection_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v8"
                    and has_declared_shape(rule_citizen)
                )
                pairing_scoped_line2b = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] in {"v5", "v6", "v7"}
                )
                if v11_adjustment_route:
                    expected_adjustment_subtotals = {
                        subtotal for _family, subtotal in _V11_ADJUSTMENT_SLOTS
                    }
                elif v6_adjustment_route:
                    expected_adjustment_subtotals = {
                        subtotal for _family, subtotal in _V6_ADJUSTMENT_SLOTS
                    }
                elif v7_adjustment_route:
                    expected_adjustment_subtotals = set(_V7_ADJUSTMENT_SUBTOTALS)
                else:
                    expected_adjustment_subtotals = set()
                expected_derived_subtotals = (
                    set(_PAIRING_SCOPED_LINE2B_SUBTOTALS) if pairing_scoped_line2b else set()
                )
                expected_rule_requires = (
                    comp_constituents | expected_adjustment_subtotals | expected_derived_subtotals
                )
                # v8's declared selection keeps all nominee and composition
                # dependencies inside its selected/default path objects.  The
                # v9 contract validator above checks each path's exact
                # dependency, expression, and pin surface; requiring those
                # inactive paths to be copied into the neutral top level would
                # reintroduce the hidden dependency/activation this successor
                # exists to remove.
                if not declared_selection_route and expected_rule_requires != rule_requires:
                    issues.append(MemberIssue(comp_pin["id"], comp_pin["version"], "COMPOSITION_SLOT_BIJECTION_MISMATCH",
                                               f"composition constituents {expected_rule_requires} do not match rule requires {rule_requires}"))
                family_slots: list[tuple[str, str, str]] = []
                for constituent in comp_citizen.get("constituents", []):
                    family_pin = constituent["source_family"]
                    family = next(
                        (
                            c for p, c in resolved
                            if c.get("schema") == "source-family.v1"
                            and p["id"] == family_pin["id"]
                            and p["version"] == family_pin["version"]
                        ),
                        None,
                    )
                    if family is None:
                        issues.append(MemberIssue(
                            comp_pin["id"], comp_pin["version"], "COMPOSITION_FAMILY_ABSENT",
                            f"composition family {(family_pin['id'], family_pin['version'])} is not an exact package member",
                        ))
                        continue
                    subtotal = constituent["authorizes_subtotal"]
                    if family["authorizes_subtotal"] != subtotal:
                        issues.append(MemberIssue(
                            comp_pin["id"], comp_pin["version"], "COMPOSITION_FAMILY_SUBTOTAL_MISMATCH",
                            f"composition pairs family {family['id']!r} with {subtotal!r}, not its authorized subtotal {family['authorizes_subtotal']!r}",
                        ))
                    family_slots.append((family["id"], family["version"], subtotal))
                if len(family_slots) != len(set(family_slots)):
                    issues.append(MemberIssue(
                        comp_pin["id"], comp_pin["version"], "COMPOSITION_SLOT_DUPLICATE",
                        "composition repeats a family/subtotal slot",
                    ))

                expected_subtotals = [slot[2] for slot in family_slots]
                expected_families = [slot[0] for slot in family_slots]
                if v11_adjustment_route:
                    expected_subtotals.extend(subtotal for _family, subtotal in _V11_ADJUSTMENT_SLOTS)
                    expected_families.extend(family for family, _subtotal in _V11_ADJUSTMENT_SLOTS)
                elif v6_adjustment_route:
                    expected_subtotals.extend(subtotal for _family, subtotal in _V6_ADJUSTMENT_SLOTS)
                    expected_families.extend(family for family, _subtotal in _V6_ADJUSTMENT_SLOTS)
                elif v7_adjustment_route:
                    expected_subtotals.extend(_V7_ADJUSTMENT_SUBTOTALS)
                    expected_families.extend(_V7_ADJUSTMENT_FAMILIES)
                if pairing_scoped_line2b:
                    expected_subtotals.extend(_PAIRING_SCOPED_LINE2B_SUBTOTALS)
                if declared_selection_route:
                    # The selected path is the only production slot surface
                    # for v8.  Its exact path-local surface was validated
                    # above; do not compare the neutral top-level expression
                    # against the historical v7 composition slots.
                    continue
                composition_value_refs = list(_iter_ref_names(rule_citizen.get("value")))
                composition_closure_reads = list(_iter_require_closed_source_sets(rule_citizen.get("when")))
                composition_input_pins = [p["id"] for p in rule_citizen.get("pins", []) if p.get("role") == "input"]
                for composition_actual, composition_expected, composition_code, composition_label in (
                    (composition_value_refs, expected_subtotals, "COMPOSITION_VALUE_REFS_MISMATCH", "value refs"),
                    (composition_closure_reads, expected_families, "COMPOSITION_CLOSURE_READS_MISMATCH", "closure reads"),
                    (composition_input_pins, expected_subtotals, "COMPOSITION_INPUT_PINS_MISMATCH", "input pins"),
                ):
                    if sorted(composition_actual) != sorted(composition_expected) or len(composition_actual) != len(composition_expected):
                        issues.append(MemberIssue(
                            rule_pin["id"], rule_pin["version"], composition_code,
                            f"composition producer {composition_label} {composition_actual} do not form the exact declared slot surface {composition_expected}",
                        ))


def check_core_calculations(ctx: ValidationContext) -> None:
    """The core package carries exactly one interest-composition successor graph."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    resolved = ctx.resolved

    # Interest-composition graph coherence: the core must carry exactly this
    # composition, line 2b rule, line 2b form field and Schedule B together.
    # The form-field content carries no structural join to the others, so it
    # needs this explicit check.
    if package.get("id") == "tax.us.2025.package.core-calculations":
        pkg_version = str(package.get("version"))
        code = "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED"
        expected_successors: dict[str, tuple[str, str]] = {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v4"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v1", "v8"),
            "tax.us.2025.form1040.line-2b": ("form-field.v1", "v7"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v1", "v7"),
        }
        members_by_id = {pin["id"]: pin for pin in package["members"]}
        for member_id, (schema, version) in expected_successors.items():
            pin = members_by_id.get(member_id)
            if pin is None or pin.get("schema") != schema or pin.get("version") != version:
                issues.append(MemberIssue(
                    member_id, str(pin.get("version", "") if pin else ""), code,
                    f"{pkg_version} requires {member_id}@{version} under {schema}, got {pin!r}",
                ))
        # The v11 attachment exposes the nominee route as an exclusive
        # selection path, while line 2b exposes the same route as a
        # subtractand.  Keep this cross-citizen join load-bearing: a
        # package mutation that changes both the v11 tie-out declaration
        # and its path must still fail if it no longer names the shared
        # dispatcher-B subtotal.  v37 onward, the versions are the ones
        # this package's successor graph requires.
        attachment_version = expected_successors["tax.us.2025.rule.attachment.schedule-b"][1]
        line2b_version = expected_successors["tax.us.2025.rule.form1040-line2b"][1]
        attachment = next(
            (
                citizen for pin, citizen in resolved
                if pin["id"] == "tax.us.2025.rule.attachment.schedule-b"
                and pin["version"] == attachment_version
            ),
            None,
        )
        line2b = next(
            (
                citizen for pin, citizen in resolved
                if pin["id"] == "tax.us.2025.rule.form1040-line2b"
                and pin["version"] == line2b_version
            ),
            None,
        )
        schedule_symbols: set[str] = set()
        if isinstance(attachment, dict):
            for part in attachment.get("itemizations", []):
                for adjustment in part.get("adjustment_rows", []):
                    selection = adjustment.get("selection")
                    selection_paths = selection.get("paths", []) if isinstance(selection, dict) else [adjustment]
                    for selection_path in selection_paths:
                        if isinstance(selection_path, dict) and isinstance(selection_path.get("subtotal_symbol"), str):
                            schedule_symbols.add(selection_path["subtotal_symbol"])
        line2b_symbols = {
            ref
            for expression in _rule_expression_nodes(line2b or {})
            for ref in _iter_ref_names(expression)
        }
        shared_nominee_symbol = "tax.us.2025.interest.derived-nominee-subtotal"
        if shared_nominee_symbol in line2b_symbols and shared_nominee_symbol not in schedule_symbols:
            issues.append(MemberIssue(
                "tax.us.2025.rule.attachment.schedule-b",
                attachment_version,
                "NOMINEE_RETURN_SYMBOL_MISMATCH",
                f"{pkg_version} line 2b names the dispatcher-B nominee subtotal but Schedule B does not",
            ))
