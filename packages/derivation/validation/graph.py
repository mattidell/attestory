"""Compile and check the family validation graph."""

from __future__ import annotations

from typing import Any, Mapping, TYPE_CHECKING

from packages.derivation.loader import DerivationSchemas
from packages.derivation.shapes import in_validation_graph
from packages.derivation.validation.closure import _is_constrained, _validation_reach
from packages.derivation.validation.selection import v13_selection_declarations

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


def compile_validation_graph(
    resolved_members: list[dict[str, Any]],
    families_by_id: dict[str, dict[str, Any]],
    families_by_subtotal: dict[str, str],
    schemas: DerivationSchemas | None = None,
    *,
    derived_row_families: Mapping[str, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Compile reachability-derived synthesized producers/edges (ADR-0066).

    Reachability, not authoring, creates the `<family>.member-validation`
    prerequisite: a consumer's own `requires`/`requirement` is never trusted
    as the edge source, only mutated here from what it structurally reaches.
    When ``schemas`` is supplied, every synthesized producer is validated
    against the real `rule-artifact.v5` shape before it is returned as part
    of the resolved graph - an internal invariant, so a shape defect here is
    a loud programming error, never a contained `MemberIssue`.
    """
    compiled: list[dict[str, Any]] = []
    row_families = derived_row_families or {}
    constrained_families = {f_id for f_id, f in families_by_id.items() if _is_constrained(f)}

    for member in resolved_members:
        required_tuples = _validation_reach(
            member, families_by_id, families_by_subtotal, row_families,
        )
        required_family_ids = {req[0] for req in required_tuples}

        if required_family_ids:
            member = dict(member)
            key = "validation_requires" if v13_selection_declarations(member) else "requires"
            if key == "validation_requires" and member.get("publishes") not in families_by_subtotal:
                member["validation_on_default"] = False
            requires = list(member.get(key) or [])
            for family_id in sorted(required_family_ids):
                symbol = family_id + ".member-validation"
                if symbol not in requires:
                    requires.append(symbol)
            member[key] = requires
        compiled.append(member)

    for family_id in sorted(constrained_families):
        symbol = f"{family_id}.member-validation"
        producer = {
            "schema": "rule-artifact.v1",
            "id": f"{family_id}.member-validation.synthesized",
            "version": families_by_id[family_id].get("version", "v1"),
            "scope": families_by_id[family_id].get("scope", {
                "tax_year": 2025,
                "jurisdiction": "us",
                "family": family_id
            }),
            "role": "computation",
            "publishes": symbol,
            "requires": [],
            "pins": [],
            "when": True,
            "value": True,
            "blocked": {
                "code": "FAMILY_VALIDATION_BLOCKED",
                "missing": []
            }
        }
        if schemas is not None:
            schemas.validate_declared(producer)
        compiled.append(producer)
    return compiled

def check_validation_graph(
    compiled_members: list[dict[str, Any]],
    families_by_id: dict[str, dict[str, Any]],
    families_by_subtotal: dict[str, str],
    package_id: str,
    *,
    derived_row_families: Mapping[str, set[str]] | None = None,
) -> list[MemberIssue]:
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []

    # Compute produced symbols
    produced: dict[str, list[str]] = {}
    for member in compiled_members:
        pub = member.get("publishes")
        if isinstance(pub, str) and pub:
            produced.setdefault(pub, []).append(member["id"])

    # Check VALIDATION_PRODUCER_AMBIGUOUS
    for symbol, owners in produced.items():
        if symbol.endswith(".member-validation") and len(owners) > 1:
            issues.append(MemberIssue(
                package_id, "", "VALIDATION_PRODUCER_AMBIGUOUS",
                f"package already publishes validation symbol {symbol!r}, preventing synthesis"
            ))

    row_families = derived_row_families or {}
    for member in compiled_members:
        schema_val = member.get("schema")
        authored_accounting = in_validation_graph(member)
        if not authored_accounting and member["id"] not in row_families:
            continue

        artifact_id = member["id"]
        required_tuples = _validation_reach(
            member, families_by_id, families_by_subtotal, row_families,
        )

        # Check SYNTHESIZED_PREREQUISITE_OMITTED over every compiled consumer
        # class that can receive a validation prerequisite - rule and
        # attachment alike; omitting an edge is causal regardless of which
        # consumer class removed it.
        dependencies = [*member.get("requires", []), *member.get("validation_requires", [])]
        requires = set(dependencies)
        for family_id, _, _ in required_tuples:
            symbol = family_id + ".member-validation"
            if symbol not in requires:
                issues.append(MemberIssue(
                    artifact_id, member.get("version", ""), "SYNTHESIZED_PREREQUISITE_OMITTED",
                    f"consumer requires validation for constrained family {family_id!r} but lacks the "
                    f"synthesized prerequisite {symbol!r} in its requires list"
                ))

        # Check FAMILY_ACCOUNTING_NOT_DECLARED, FAMILY_ACCOUNTING_UNREACHED.
        # A declared pair this artifact does not structurally reach is extra
        # intent - `FAMILY_ACCOUNTING_UNREACHED` - whether the named family is
        # merely unreached, unconstrained, or absent from the package
        # entirely; there is no separate "unresolved" accounting code.
        declared = {
            (entry["family"]["id"], entry["family"]["version"], entry["relationship"])
            for entry in member.get("accounts_for", [])
        }
        # Derived row authority is declared by the attachment. The publisher
        # schema has no accounts_for for the inferred edge.
        expected_accounting = _validation_reach(member, families_by_id, families_by_subtotal, {})
        for req in sorted(expected_accounting - declared):
            issues.append(MemberIssue(
                artifact_id, member.get("version", ""), "FAMILY_ACCOUNTING_NOT_DECLARED",
                f"artifact reaches constrained family {req[0]!r} via {req[2]!r} but does not declare accounting for it"
            ))
        for dec in sorted(declared - expected_accounting):
            issues.append(MemberIssue(
                artifact_id, member.get("version", ""), "FAMILY_ACCOUNTING_UNREACHED",
                f"accounts_for names family {dec[0]!r} with {dec[2]!r}, which this artifact does not structurally reach"
            ))

        # Check VALIDATION_PRODUCER_MISSING. A required symbol can lack a
        # producer because the family is genuinely unconstrained, because its
        # synthesized producer was authored and then removed, or because a
        # `projects_from` pin failed to resolve (Repair 5) - this message
        # names the symptom, not a specific stale cause.
        for req in dependencies:
            if req.endswith(".member-validation"):
                family_id = req[:-len(".member-validation")]
                if req not in produced:
                    issues.append(MemberIssue(
                        member["id"], member.get("version", ""), "VALIDATION_PRODUCER_MISSING",
                        f"requires {req!r} but no compiled member produces it (family {family_id!r} "
                        f"may be unconstrained, its synthesized producer may be missing, or a "
                        f"projects_from pin naming it may be unresolved)"
                    ))

    return issues
