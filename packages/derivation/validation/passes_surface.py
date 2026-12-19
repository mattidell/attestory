"""Passes 1 and 1b of package validation: member resolution, fact surface and migrations.

Each pass reads and writes the shared `ValidationContext`. A pass unpacks the
fields it reads into locals, runs its checks, and stores back the ones it rebinds.
"""

from __future__ import annotations

from typing import Any

from packages.derivation.rule_ast import parsed_attachment, parsed_rule, walk
from packages.derivation.rule_ast.nodes import BracketFoldExpr, ParameterExpr, RangeLookupExpr
from packages.derivation.shapes import is_attachment, is_rule
from packages.derivation.validation.closure import _SUPPORTED_SEMANTIC_SCHEMAS
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import _version_at_least
from packages.derivation.validation.walkers import _corpus_key
from packages.kernel.schema_registry import SchemaValidationError
from packages.tax.schedule1_adjustments_succession import (
    MIGRATION_ID,
    NO_RRB_ID,
    NON_SCHEDULE1_SCOPE_IDS,
    PREDECESSOR_IDS,
    SUCCESSOR_BUNDLE_ID,
    SUCCESSOR_IDS,
)


def resolve_members(ctx: ValidationContext) -> None:
    """Resolve each member pin to a schema-valid corpus citizen and index the result.

    A member that is absent, schema-invalid, unsupported, unpublished or
    checksum-mismatched becomes an issue and is skipped; the rest still resolve.
    """
    from packages.derivation.package_validation import MemberIssue, citizen_checksum

    package = ctx.package
    corpus = ctx.corpus
    schemas = ctx.schemas
    published_citizen_checksums = ctx.published_citizen_checksums
    corpus_checksums = ctx.corpus_checksums
    issues = ctx.issues
    resolved = ctx.resolved
    parsed_rules = ctx.parsed_rules
    parsed_attachments = ctx.parsed_attachments

    for pin in package["members"]:
        key = _corpus_key(pin["id"], pin["version"])
        citizen = corpus.get(key)
        if citizen is None:
            issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_ABSENT", "member not present in corpus"))
            continue
        try:
            schemas.validate_declared(citizen)
        except SchemaValidationError as exc:
            issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_SCHEMA_INVALID", str(exc)))
            continue

        declared_schema = citizen["schema"]
        if declared_schema not in _SUPPORTED_SEMANTIC_SCHEMAS:
            issues.append(MemberIssue(
                pin["id"],
                pin["version"],
                "MEMBER_SCHEMA_UNSUPPORTED",
                f"member {pin['id']!r} declares unsupported semantic schema {declared_schema!r}",
            ))
            continue

        if published_citizen_checksums is not None:
            expected_checksum = published_citizen_checksums.get(key)
            if expected_checksum is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_UNPUBLISHED", "member not in publication registry"))
                continue
            actual_checksum = (corpus_checksums or {}).get(key) or citizen_checksum(citizen)
            if expected_checksum != actual_checksum:
                issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_CHECKSUM_MISMATCH", "member bytes do not match publication registry"))
                continue

        resolved.append((pin, citizen))
        if is_rule(citizen):
            parsed_rules[key] = parsed_rule(citizen)
        elif is_attachment(citizen):
            parsed_attachments[key] = parsed_attachment(citizen)

    member_ids = {pin["id"] for pin in package["members"]}
    citation_keys = {
        _corpus_key(pin["id"], pin["version"])
        for pin, citizen in resolved
        if citizen["schema"] == "citation.v1" and pin["role"] == "citation"
    }
    parameter_keys = {
        _corpus_key(pin["id"], pin["version"])
        for pin, citizen in resolved
        if citizen["schema"] == "parameter-declaration.v1"
    }
    parameter_versions_by_id: dict[str, set[str]] = {}
    for param_id, param_version in parameter_keys:
        parameter_versions_by_id.setdefault(param_id, set()).add(param_version)
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        parsed = parsed_rules[_corpus_key(pin["id"], pin["version"])]
        ambiguous_ids = {
            param_id
            for param_id in parsed.facts.parameter_and_table_ids
            if len(parameter_versions_by_id.get(param_id, ())) > 1
        }
        if not ambiguous_ids:
            continue
        roots = [parsed.when, parsed.value]
        if parsed.selection is not None:
            arms = [
                *parsed.selection.paths,
                *([parsed.selection.default] if parsed.selection.default is not None else []),
            ]
            # Preserve exact walk multiplicity across the selection block and each arm.
            for arm in arms:
                roots.extend((arm.when, arm.value))
            for arm in arms:
                roots.extend((arm.when, arm.value))
        for root in roots:
            for node in walk(root):
                if isinstance(node, ParameterExpr):
                    param_id = node.parameter_id
                elif isinstance(node, RangeLookupExpr | BracketFoldExpr):
                    param_id = node.table_id
                else:
                    continue
                if param_id in ambiguous_ids:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "AMBIGUOUS_UNVERSIONED_PARAMETER",
                        f"unversioned parameter/table reader {param_id!r} resolves multiple versions; use an exact-version operation or remove the ambiguous reader",
                    ))
    resolved_by_key = {
        (pin["id"], pin["version"]): citizen for pin, citizen in resolved
    }

    ctx.member_ids = member_ids
    ctx.citation_keys = citation_keys
    ctx.parameter_keys = parameter_keys
    ctx.resolved_by_key = resolved_by_key


def compile_fact_surface(ctx: ValidationContext) -> None:
    """Pass 1: compile the fact surface Q(P) from bundles and fact-type members."""
    resolved = ctx.resolved

    fact_surface: set[tuple[str, str]] = set()
    fact_types_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    fact_quantities: dict[str, dict[str, Any]] = {}
    # Track 5c Round 2 (Defect 4, same class as Defect 2): keyed by the exact
    # ``(id, version)``, never by id alone. An id-only map lets whichever
    # declaration is processed last (bundle or standalone, in resolved-member
    # order) silently answer for every version of that id -- a binding that
    # pins a version with no default declared would validate anyway, because
    # some other version's default happened to occupy the id-only slot.
    fact_defaults: dict[tuple[str, str], dict[str, Any]] = {}

    for pin, citizen in resolved:
        if citizen["schema"] == "bundle.v1":
            for ft in citizen.get("fact_types", []):
                fact_surface.add((ft["id"], ft.get("version", "v1")))
                fact_types_by_key[(ft["id"], ft.get("version", "v1"))] = ft
                if "quantity" in ft:
                    fact_quantities[ft["id"]] = ft["quantity"]
                if "optional_default" in ft:
                    fact_defaults[(ft["id"], ft.get("version", "v1"))] = ft["optional_default"]["parameter"]
        elif citizen["schema"] == "fact-type.v1":
            fact_surface.add((citizen["id"], citizen["version"]))
            fact_types_by_key[(citizen["id"], citizen["version"])] = citizen
            if "quantity" in citizen:
                fact_quantities[citizen["id"]] = citizen["quantity"]
            if "optional_default" in citizen:
                fact_defaults[(citizen["id"], citizen["version"])] = citizen["optional_default"]["parameter"]

    ctx.fact_surface = fact_surface
    ctx.fact_types_by_key = fact_types_by_key
    ctx.fact_quantities = fact_quantities
    ctx.fact_defaults = fact_defaults


def apply_migrations(ctx: ValidationContext) -> None:
    """Pass 1b: an adopted migration artifact retires named predecessors from F(P)."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    package_id = ctx.package_id
    issues = ctx.issues
    resolved = ctx.resolved
    parsed_rules = ctx.parsed_rules
    parsed_attachments = ctx.parsed_attachments
    fact_surface = ctx.fact_surface
    fact_types_by_key = ctx.fact_types_by_key

    # 1b. An adopted migration artifact retires named predecessors from
    # F(P) (admission and binding). This is not a currency root; findings
    # already in a lattice displace only when the migration act is taken
    # up. Successors named by the artifact must remain in the surface.
    migrations = [
        (pin, citizen)
        for pin, citizen in resolved
        if citizen.get("schema") == "migration-artifact.v1"
    ]
    retired_predecessor_ids: set[str] = set()
    for pin, citizen in migrations:
        pairs = citizen.get("pairs") or []
        predecessors = [pair.get("predecessor") for pair in pairs]
        successors = [pair.get("successor") for pair in pairs]
        if citizen.get("id") == MIGRATION_ID:
            if tuple(predecessors) != PREDECESSOR_IDS or tuple(successors) != SUCCESSOR_IDS:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_PREDECESSOR_SET_INVALID",
                    "this succession must name exactly the T0-1 thirteen "
                    "predecessors and their thirteen successors; "
                    "no-rrb-or-foreign-social-benefit and the other nine "
                    "ss-benefits-scope members are not this migration",
                ))
            forbidden_predecessors = set(predecessors) & set(NON_SCHEDULE1_SCOPE_IDS)
            if NO_RRB_ID in predecessors or forbidden_predecessors:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_FORBIDDEN_PREDECESSOR",
                    "migration predecessor list names a type this succession "
                    "must not retire",
                ))
        for pair in pairs:
            predecessor_id = pair.get("predecessor")
            successor_id = pair.get("successor")
            if predecessor_id:
                retired_predecessor_ids.add(str(predecessor_id))
            if successor_id and not any(ft_id == successor_id for ft_id, _ver in fact_surface):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_SUCCESSOR_NOT_ADMITTED",
                    f"migration successor {successor_id!r} is not in the "
                    f"package fact surface",
                ))
    if retired_predecessor_ids:
        fact_surface = {
            (ft_id, ver) for ft_id, ver in fact_surface
            if ft_id not in retired_predecessor_ids
        }
        fact_types_by_key = {
            key: value for key, value in fact_types_by_key.items()
            if key[0] not in retired_predecessor_ids
        }

    member_ids_for_succession = {pin["id"] for pin, _citizen in resolved}
    claims_succession = (
        any(citizen.get("id") == MIGRATION_ID for _pin, citizen in resolved)
        or SUCCESSOR_BUNDLE_ID in member_ids_for_succession
        or any(
            is_rule(citizen)
            and citizen.get("id") == "tax.us.2025.rule.ss-benefits-worksheet"
            and _version_at_least(citizen.get("version"), 3)
            for _pin, citizen in resolved
        )
    )
    if claims_succession:
        has_migration = any(citizen.get("id") == MIGRATION_ID for _pin, citizen in resolved)
        has_successor_bundle = SUCCESSOR_BUNDLE_ID in member_ids_for_succession
        has_worksheet_v3 = any(
            pin["id"] == "tax.us.2025.rule.ss-benefits-worksheet" and _version_at_least(pin["version"], 3)
            for pin, _citizen in resolved
        )
        if not (has_migration and has_successor_bundle and has_worksheet_v3):
            issues.append(MemberIssue(
                package_id, str(package.get("version", "")),
                "SUCCESSION_PACKAGE_INCOMPLETE",
                "a package that claims this succession must pin the migration "
                "citizen, the successor vocabulary bundle, and worksheet v3 or later",
            ))

    ctx.fact_surface = fact_surface
    ctx.fact_types_by_key = fact_types_by_key
