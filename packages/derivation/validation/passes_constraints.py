"""Passes 11 and 12 of package validation: output ownership and declarative constraints."""

from __future__ import annotations

from typing import Any, Mapping

from packages.derivation.validation.closure import _is_constrained, _predicate_depth
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.graph import check_validation_graph, compile_validation_graph
from packages.derivation.validation.selection import v13_selection_declarations


def check_output_ownership(ctx: ValidationContext) -> None:
    """Pass 11: a symbol has one publisher unless the package declares the conflict (decision 7)."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    produced = ctx.produced

    declared_conflicts = {c["symbol"] for c in package.get("conflict_semantics", [])}
    output_owners = ctx.output_owners
    for symbol, owners in sorted(produced.items()):
        if len(owners) > 1 and symbol not in declared_conflicts:
            issues.append(MemberIssue(owners[1], "", "OUTPUT_OWNERSHIP_CONFLICT",
                                      f"symbol {symbol!r} published by {sorted(owners)}"))
        output_owners[symbol] = owners[0]


def check_declarative_constraints(ctx: ValidationContext) -> None:
    """Pass 12: family constraints and exclusivity, then the compiled validation graph (ADR-0066)."""
    from packages.derivation.package_validation import MemberIssue

    package_id = ctx.package_id
    schemas = ctx.schemas
    issues = ctx.issues
    resolved = ctx.resolved
    derived_row_families = ctx.derived_row_families
    derived_subtotal_families = ctx.derived_subtotal_families

    families_by_id: dict[str, dict[str, Any]] = {}
    families_by_subtotal: dict[str, str] = {}
    for _pin, citizen in resolved:
        if citizen["schema"] == "source-family.v1":
            families_by_id[citizen["id"]] = citizen
            families_by_subtotal[citizen["authorizes_subtotal"]] = citizen["id"]
    for symbol, family_id in derived_subtotal_families.items():
        families_by_subtotal.setdefault(symbol, family_id)
    derived_families = set(derived_subtotal_families.values())
    for _, citizen in resolved:
        for path in v13_selection_declarations(citizen):
            activity = path.get("activity")
            if not isinstance(activity, Mapping) or activity.get("kind") != "source_nonempty":
                continue
            family = activity.get("source_family")
            if not isinstance(family, Mapping) or family.get("id") not in derived_families:
                continue
            if path.get("when") == {"op": "require_closed", "source_set": family["id"]}:
                derived_row_families.setdefault(citizen["id"], set()).add(family["id"])

    MAX_PREDICATE_DEPTH = 6
    for family_id, family in sorted(families_by_id.items()):
        constraints = family.get("member_constraints")
        constraint_items: list[Any]
        if isinstance(constraints, dict):
            constraint_items = list(constraints.get("constraints") or [])
        elif isinstance(constraints, list):
            constraint_items = constraints
        else:
            constraint_items = []
        for constraint in constraint_items:
            if not isinstance(constraint, dict):
                continue
            depth = _predicate_depth(constraint.get("violated_when"))
            if depth > MAX_PREDICATE_DEPTH:
                issues.append(MemberIssue(
                    family_id, family.get("version", ""), "MEMBER_CONSTRAINT_TOO_DEEP",
                    f"constraint {constraint.get('id')!r} nests {depth} levels, over the "
                    f"declared bound of {MAX_PREDICATE_DEPTH}",
                ))
        for rule in family.get("identity_exclusivity", []) or []:
            counterpart = rule["incompatible_family"]["id"]
            if counterpart not in families_by_id:
                issues.append(MemberIssue(
                    family_id, family.get("version", ""), "EXCLUSIVITY_COUNTERPART_ABSENT",
                    f"exclusivity rule {rule['id']!r} names family {counterpart!r}, "
                    f"which is not a member of this package",
                ))

    final_resolved = compile_validation_graph(
        [citizen for _, citizen in resolved], families_by_id, families_by_subtotal, schemas,
        derived_row_families=derived_row_families,
    )
    final_resolved = [
        {**member, "recorded_column_family": column_family}
        if (column_family := derived_subtotal_families.get(member.get("publishes", ""))) is not None
        and not _is_constrained(families_by_id[column_family])
        else member
        for member in final_resolved
    ]
    issues.extend(check_validation_graph(
        final_resolved, families_by_id, families_by_subtotal, package_id,
        derived_row_families=derived_row_families,
    ))
    ctx.final_resolved = final_resolved
