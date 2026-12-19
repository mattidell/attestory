"""Closed-package validation as a contained, recorded outcome.

ADR-0006 decisions 6 and 7. A package is a closed manifest: exact member
versions, scope cross-checked per member as content (year/jurisdiction never
in ids), closure in both directions, and unique output ownership. This
validator wires those checks to the *published* schemas and, crucially,
never lets one bad member abort the whole run (decision 3): a schema-invalid
or absent member becomes a recorded issue while the rest of the package is
still checked. The result is data the derivation record can carry.

The it2 attack corpus is the acceptance bar (round-2 adversary parity):
- parity 1 (blast radius): one invalid member is contained, not fatal.
- parity 3 (duplicate output): two members publishing one symbol is rejected.
- parity 6 (package closure): a referenced parameter/table not in the
  package is rejected.
- attack 5 (year identity): a member whose scope disagrees with the package
  scope is rejected; identity never rides in the id.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from packages.kernel.schema_registry import SchemaValidationError
from packages.derivation.loader import DerivationSchemas, PACKAGE_SCHEMA
from packages.derivation.shapes import (
    has_adjustment_rows,
    has_conditional_parts,
    has_declared_shape,
    has_derived_rows,
    is_attachment,
    is_group_mapping,
    is_rule,
)
from packages.derivation.validation.closure import (
    ANSWER_EXPLANATION_SCHEMAS as ANSWER_EXPLANATION_SCHEMAS,
    CITATION_NAME_SCHEMAS as CITATION_NAME_SCHEMAS,
    CLOSURE_MAPPING_SCHEMAS as CLOSURE_MAPPING_SCHEMAS,
    FAMILY_BLOCK_EXPLANATION_SCHEMAS as FAMILY_BLOCK_EXPLANATION_SCHEMAS,
    INPUT_QUESTION_SCHEMAS as INPUT_QUESTION_SCHEMAS,
    _SCOPE_KEYS,
    _SUPPORTED_SEMANTIC_SCHEMAS as _SUPPORTED_SEMANTIC_SCHEMAS,
    _V11_ADJUSTMENT_SLOTS,
    _V3_ADJUSTMENT_BINDINGS,
    _is_constrained,
    _predicate_depth,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.graph import (
    check_validation_graph as check_validation_graph,
    compile_validation_graph as compile_validation_graph,
)
from packages.derivation.validation.walkers import (
    _citation_name_fact_members,
    _corpus_key,
    _exact_pin_key,
    _iter_bound_source_names,
    _iter_collect_exprs,
    _iter_collect_source_sets,
    _iter_link_count_nodes,
    _iter_link_coverage_nodes as _iter_link_coverage_nodes,
    _iter_parameter_and_table_refs,
    _iter_ref_names,
    _iter_require_paired_nodes,
    _iter_shared_key_count_nodes,
    _iter_source_sets,
    _require_paired_names,
)
from packages.derivation.validation.passes import PASSES_1_TO_7
from packages.derivation.validation.selection import (
    _derived_attachment_authority_matches,
    _v13_selection_issues as _v13_selection_issues,
    selection_activity_fact_pins as selection_activity_fact_pins,
    subject_result_read_symbols as subject_result_read_symbols,
    v13_selection_declarations as v13_selection_declarations,
)
from packages.derivation.validation.expressions import (
    FIELD_REF_NOT_OBJECT as FIELD_REF_NOT_OBJECT,
    FIELD_REF_UNKNOWN_FIELD as FIELD_REF_UNKNOWN_FIELD,
    _fact_type_for_pin,
    _is_yes_no_domain,
    _iter_category_literal_fact_type_pins,
    _iter_category_literal_fact_types,
    _iter_cds_member_names,
    _rule_expression_nodes,
    check_field_ref_bindings as check_field_ref_bindings,
)


def _families_reached(
    citizen: Mapping[str, Any], families_by_subtotal: Mapping[str, str]
) -> set[tuple[str, str]]:
    """(family_id, relationship) pairs this citizen structurally touches."""
    reached: set[tuple[str, str]] = set()
    if is_rule(citizen):
        for symbol in citizen.get("requires", []):
            if symbol in families_by_subtotal:
                reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for expression in _rule_expression_nodes(citizen):
            for family_id in _iter_source_sets(expression):
                reached.add((family_id, "itemizes_members"))

    elif is_attachment(citizen):
        requirement = citizen.get("requirement", {})
        for symbol in requirement.get("subtotals", []):
            if symbol in families_by_subtotal:
                reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for trigger in requirement.get("triggers", []):
            if not isinstance(trigger, dict):
                continue
            for symbol in trigger.get("subtotals", []):
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for item in citizen.get("itemizations", []):
            for family_id in _iter_source_sets(item):
                reached.add((family_id, "itemizes_members"))
            for row_set in item.get("row_sets", []):
                symbol = row_set.get("subtotal_symbol")
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))
            tie = item.get("tie_out", {})
            for symbol in [tie.get("line_symbol")] + list(tie.get("positive_subtotals", [])):
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))

    return reached



@dataclass(frozen=True)
class MemberIssue:
    """One thing wrong with one member, named so a record can carry it."""

    member_id: str
    version: str
    code: str
    detail: str


@dataclass(frozen=True)
class CitationResolution:
    """One exact package citation resolved without external legal claims."""

    citation_id: str
    version: str
    status: str = "statically_resolved"


@dataclass(frozen=True)
class PackageValidation:
    """A contained validation outcome for one package against a corpus."""

    package_id: str
    ok: bool
    issues: tuple[MemberIssue, ...]
    output_owners: dict[str, str]
    citation_resolutions: tuple[CitationResolution, ...]
    resolved_members: tuple[dict[str, Any], ...] = ()


class PackageIntegrityError(ValueError):
    """An offered package is not the immutable published instance."""


def package_instance_checksum(package: Mapping[str, Any]) -> str:
    """Return the SHA-256 of canonical package bytes, excluding its checksum.

    ``package_checksum`` records the checksum rather than participating in its
    own digest. The published-package registry pins that same digest by exact
    package id/version, so recomputing the field after an in-place edit cannot
    rewrite an already published package version.
    """
    body = {key: value for key, value in package.items() if key != "package_checksum"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


_CITIZEN_CHECKSUM_OBSERVER: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar(
    "citizen_checksum_observer", default=None,
)


@contextmanager
def observing_citizen_checksums(observer: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Call ``observer`` with each citizen body hashed in this scope. A test seam."""
    token = _CITIZEN_CHECKSUM_OBSERVER.set(observer)
    try:
        yield
    finally:
        _CITIZEN_CHECKSUM_OBSERVER.reset(token)


def citizen_checksum(citizen: dict[str, Any]) -> str:
    """Return the SHA-256 of canonical citizen bytes."""
    observer = _CITIZEN_CHECKSUM_OBSERVER.get()
    if observer is not None:
        observer(citizen)
    canonical = json.dumps(citizen, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_published_package_checksums(path: Path) -> dict[tuple[str, str], str]:
    """Load the small publication registry for immutable package instances."""
    document: dict[str, Any] = json.loads(path.read_text("utf-8"))
    entries = document.get("packages")
    if not isinstance(entries, list):
        raise PackageIntegrityError(f"{path}: packages must be an array")
    registry: dict[tuple[str, str], str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise PackageIntegrityError(f"{path}: package entry must be an object")
        package_id = entry.get("id")
        version = entry.get("version")
        checksum = entry.get("checksum")
        if not isinstance(package_id, str) or not isinstance(version, str):
            raise PackageIntegrityError(f"{path}: package entry needs string id and version")
        if not isinstance(checksum, str) or len(checksum) != 64:
            raise PackageIntegrityError(f"{path}: package entry {package_id}@{version} has invalid checksum")
        key = (package_id, version)
        if key in registry:
            raise PackageIntegrityError(f"{path}: duplicate package entry {package_id}@{version}")
        registry[key] = checksum
    return registry


def load_published_citizen_checksums(path: Path) -> dict[tuple[str, str], str]:
    """Load the publication registry for immutable citizen bytes."""
    document: dict[str, Any] = json.loads(path.read_text("utf-8"))
    entries = document.get("citizens", [])
    if not isinstance(entries, list):
        raise PackageIntegrityError(f"{path}: citizens must be an array")
    registry: dict[tuple[str, str], str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise PackageIntegrityError(f"{path}: citizen entry must be an object")
        citizen_id = entry.get("id")
        version = entry.get("version")
        checksum = entry.get("checksum")
        if not isinstance(citizen_id, str) or not isinstance(version, str):
            raise PackageIntegrityError(f"{path}: citizen entry needs string id and version")
        if not isinstance(checksum, str) or len(checksum) != 64:
            raise PackageIntegrityError(f"{path}: citizen entry {citizen_id}@{version} has invalid checksum")
        key = (citizen_id, version)
        if key in registry:
            raise PackageIntegrityError(f"{path}: duplicate citizen entry {citizen_id}@{version}")
        registry[key] = checksum
    return registry


def verify_published_package(
    package: Mapping[str, Any], published_checksums: Mapping[tuple[str, str], str]
) -> None:
    """Reject an unpublished, corrupted, or rewritten package instance."""
    package_id = package.get("id")
    version = package.get("version")
    recorded = package.get("package_checksum")
    if not isinstance(package_id, str) or not isinstance(version, str):
        raise PackageIntegrityError("package needs string id and version")
    if not isinstance(recorded, str):
        raise PackageIntegrityError(f"{package_id}@{version}: package_checksum is missing")
    actual = package_instance_checksum(package)
    if recorded != actual:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_CHECKSUM_MISMATCH")
    published = published_checksums.get((package_id, version))
    if published is None:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_UNPUBLISHED")
    if actual != published:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_VERSION_REWRITE")


def validate_package(
    package: dict[str, Any],
    corpus: dict[tuple[str, str], dict[str, Any]],
    schemas: DerivationSchemas,
    published_citizen_checksums: Mapping[tuple[str, str], str] | None = None,
    *,
    corpus_checksums: Mapping[tuple[str, str], str] | None = None,
) -> PackageValidation:
    """Validate a package against a corpus of (id, version) -> citizen.

    Never raises for citizen-level defects: each becomes a MemberIssue and
    validation continues, so the caller can record every problem at once and
    let unaffected members proceed.

    ``corpus_checksums`` optionally gives, per corpus key, the canonical
    ``citizen_checksum`` of that exact corpus body, already computed by the
    caller from the bytes the body was parsed from (the production
    resolver's member cache). A key it does not name is checksummed here.
    It changes no verdict: it only spares recomputing a digest the caller
    holds for the same bytes.

"""
    package_id = str(package.get("id", "<unidentified>"))

    try:
        schemas.validate_declared(package)
    except SchemaValidationError as exc:
        return PackageValidation(
            package_id=package_id,
            ok=False,
            issues=(MemberIssue(package_id, str(package.get("version", "")), "PACKAGE_SCHEMA_INVALID", str(exc)),),
            output_owners={},
            citation_resolutions=(),
            resolved_members=(),
        )

    ctx = ValidationContext(
        package=package,
        corpus=corpus,
        schemas=schemas,
        published_citizen_checksums=published_citizen_checksums,
        corpus_checksums=corpus_checksums,
        package_id=package_id,
        package_scope={key: package["scope"].get(key) for key in _SCOPE_KEYS},
        admitted=package.get("admitted_schemas", []),
        has_admitted="admitted_schemas" in package,
    )
    for validation_pass in PASSES_1_TO_7:
        validation_pass(ctx)

    issues = ctx.issues
    resolved = ctx.resolved
    member_ids = ctx.member_ids
    citation_keys = ctx.citation_keys
    parameter_keys = ctx.parameter_keys
    produced = ctx.produced
    resolved_by_key = ctx.resolved_by_key
    fact_types_by_key = ctx.fact_types_by_key
    citation_names = ctx.citation_names
    # Passes 8-12 reuse this name for pins of several shapes.
    fact_pin: Any

    # 8. Inbound Reachability validation (ADR-0027 decision 4)
    if "entrypoints" in package:
        # Entrypoints are exact {id, version} member pins.
        members_by_key = {
            (pin["id"], pin["version"]): pin for pin in package["members"]
        }
        members_by_id = {pin["id"]: pin for pin in package["members"]}
        for entry in package.get("entrypoints", []):
            entry_id = entry.get("id")
            entry_version = entry.get("version")
            if not isinstance(entry_id, str) or not isinstance(entry_version, str):
                issues.append(MemberIssue(
                    str(entry_id or package_id),
                    str(entry_version or ""),
                    "ENTRYPOINT_MALFORMED",
                    f"entrypoint must declare string id and version, got {entry!r}",
                ))
                continue
            if (entry_id, entry_version) in members_by_key:
                continue
            if entry_id not in members_by_id:
                issues.append(MemberIssue(
                    entry_id,
                    entry_version,
                    "ENTRYPOINT_DANGLING",
                    f"entrypoint {entry_id}@{entry_version} names no package member",
                ))
            else:
                actual = members_by_id[entry_id]["version"]
                issues.append(MemberIssue(
                    entry_id,
                    entry_version,
                    "ENTRYPOINT_VERSION_MISMATCH",
                    f"entrypoint {entry_id}@{entry_version} does not match member version {actual}",
                ))

        adj: dict[str, set[str]] = {m_id: set() for m_id in member_ids}
        exact_surface = bool(citation_names)
        adj_by_pin: dict[tuple[str, str], set[str]] = {}
        citation_edges: dict[tuple[str, str], set[tuple[str, str]]] = {}
        citation_fact_members = (
            _citation_name_fact_members(
                ((pin["id"], pin["version"]), citizen) for pin, citizen in resolved
            ) if exact_surface else {}
        )
        bundles_for_fact: dict[str, set[str]] = {}
        for bundle_pin, bundle in resolved:
            if bundle["schema"] != "bundle.v1":
                continue
            for fact in bundle.get("fact_types", []):
                bundles_for_fact.setdefault(fact["id"], set()).add(bundle_pin["id"])
        binding_fact_types = {
            binding["symbol"]: binding["fact_type"]["id"]
            for binding in package.get("input_bindings", [])
        }
        role_canons = {
            pin["id"] for pin, citizen in resolved
            if citizen["schema"] == "role-canon.v1"
        }
        # Source-family edges look members up by bundle id and closure mappings
        # by listed fact type. Index them once (linear) instead of scanning the
        # resolved members inside every family's scan; the insertion order of
        # each list follows ``resolved`` exactly as the scans did.
        bundle_fact_type_ids: dict[str, set[str]] = {}
        closure_ids_by_fact_type: dict[Any, list[str]] = {}
        closure_v4_ids_by_fact_type: dict[Any, list[str]] = {}
        fbe_ids_by_family: dict[str, list[str]] = {}
        for _p2, c2 in resolved:
            if c2["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS and isinstance(c2.get("family_id"), str):
                fbe_ids_by_family.setdefault(c2["family_id"], []).append(c2["id"])
            if c2["schema"] == "bundle.v1":
                bundle_fact_type_ids.setdefault(c2["id"], set()).update(
                    ft["id"] for ft in c2.get("fact_types", [])
                )
            if c2["schema"] in CLOSURE_MAPPING_SCHEMAS:
                if is_group_mapping(c2):
                    for listed_id in dict.fromkeys(
                        (row.get("member_fact_type") or {}).get("id")
                        for row in c2.get("families") or []
                        if isinstance(row, dict)
                    ):
                        closure_ids_by_fact_type.setdefault(listed_id, []).append(c2["id"])
                        closure_v4_ids_by_fact_type.setdefault(listed_id, []).append(c2["id"])
                else:
                    closure_ids_by_fact_type.setdefault(
                        c2.get("member_fact_type", {}).get("id"), []
                    ).append(c2["id"])
        for pin, citizen in resolved:
            m_id = pin["id"]
            member_key = (m_id, pin["version"])
            member_edges = adj_by_pin.setdefault(member_key, set()) if exact_surface else adj[m_id]
            # The immutable role canon is authority for every package pin.  It
            # is therefore an inbound dependency of every other member, not a
            # decorative co-located document.
            if citizen["schema"] != "role-canon.v1":
                member_edges.update(role_canons)
            if is_rule(citizen):
                declared_refs = set(citizen.get("requires", []))
                # Only v3/v4 can declare refs outside `requires`: conditional
                # dependency members are nested `ref` expressions in `when`.
                # v1/v2 keep their requires-only edge computation unchanged.
                # v4/v5 is v3's expression grammar plus `count`/`block`, so it
                # carries the same declared-refs-outside-requires capability.
                # v6 is v4's grammar plus `multiply`/`divide`/
                # `collect_categorical_all_equal` (Form 1098-E Student Loan
                # Interest Deduction milestone Tracks 1/6b), an additive
                # expression-language extension only -- it carries the same
                # declared-refs-outside-requires capability. v11 is v10's
                # grammar plus subject/joined/direction, none of which are
                # `ref` expressions; it carries the same capability.
                if is_rule(citizen):
                    declared_refs.update(
                        ref for expression in _rule_expression_nodes(citizen)
                        for ref in _iter_ref_names(expression)
                    )
                for req in declared_refs:
                    for p_id in produced.get(req, []):
                        member_edges.add(p_id)
                    member_edges.update(bundles_for_fact.get(binding_fact_types.get(req, ""), set()))
                bound_names = {
                    name for expression in _rule_expression_nodes(citizen)
                    for name in _iter_bound_source_names(expression)
                }
                for bound_name in bound_names:
                    declaring = bundles_for_fact.get(bound_name)
                    if not declaring:
                        issues.append(MemberIssue(
                            pin["id"],
                            pin["version"],
                            "BOUND_SOURCE_TARGET_UNDECLARED",
                            f"bound_sources name {bound_name!r} is not a fact type of an admitted bundle",
                        ))
                    else:
                        member_edges.update(declaring)
                for source_set in {
                    value for expression in _rule_expression_nodes(citizen)
                    for value in _iter_collect_source_sets(expression)
                }:
                    for p2, c2 in resolved:
                        if c2["schema"] == "source-family.v1" and c2["id"] == source_set:
                            member_edges.add(p2["id"])
                for pid in {
                    name for expression in _rule_expression_nodes(citizen)
                    for name in _iter_parameter_and_table_refs(expression)
                }:
                    if pid in member_ids:
                        member_edges.add(pid)
                comp = citizen.get("composition")
                if comp and comp["id"] in member_ids:
                    member_edges.add(comp["id"])
                for citation in citizen.get("citations", []):
                    if _corpus_key(citation["id"], citation["version"]) in citation_keys:
                        member_edges.add(citation["id"])
                # link_coverage names a predecessor by publishes, not by ref.
                # The edge is what makes that rule a predecessor. The link
                # fact type and the empty parameter are reached the same way.
                # v11 admits the same link_coverage node; same edges.
                if is_rule(citizen):
                    for node in _iter_link_coverage_nodes(citizen.get("value")):
                        links_name = node.get("links")
                        reductions_name = node.get("reductions")
                        if isinstance(reductions_name, str):
                            for producer_id in produced.get(reductions_name, []):
                                if producer_id != m_id:
                                    member_edges.add(producer_id)
                        if isinstance(links_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v1" and fact.get("id") == links_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(links_name, set()))
                        empty = node.get("empty")
                        parameter = empty.get("parameter") if isinstance(empty, dict) else None
                        if isinstance(parameter, dict) and parameter.get("id") in member_ids:
                            member_edges.add(parameter["id"])
                if is_rule(citizen):
                    for node in _iter_link_count_nodes(citizen.get("value")):
                        links_name = node.get("links")
                        if isinstance(links_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v1" and fact.get("id") == links_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(links_name, set()))
                # ADR 0077 Part 1 (and ADR 0078's v14, unchanged here): the
                # counted fact type is reached the same way a link_count's
                # links fact type is.
                if is_rule(citizen):
                    for node in _iter_shared_key_count_nodes(citizen.get("value")):
                        counted_name = node.get("fact_type")
                        if isinstance(counted_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v1" and fact.get("id") == counted_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(counted_name, set()))
                if is_rule(citizen):
                    for expression in _rule_expression_nodes(citizen):
                        for node in _iter_require_paired_nodes(expression):
                            for fact_name in _require_paired_names(node):
                                for fact_pin, fact in resolved:
                                    if fact.get("schema") == "fact-type.v1" and fact.get("id") == fact_name:
                                        member_edges.add(fact_pin["id"])
                                member_edges.update(bundles_for_fact.get(fact_name, set()))
                # v9 declarations carry exact dependency pins outside the
                # ordinary expression tree. Keep the closed-package graph in
                # lockstep with the authorization-closure graph: the selected
                # source family/fact surface and the aggregate's exact
                # producer must all be reachable from the line-2b entrypoint.
                if has_declared_shape(citizen):
                    selection = citizen.get("selection")
                    if isinstance(selection, dict):
                        for path in selection.get("paths", []):
                            if not isinstance(path, dict):
                                continue
                            activity = path.get("activity", {})
                            if not isinstance(activity, dict):
                                continue
                            family_pin = activity.get("source_family")
                            if isinstance(family_pin, dict):
                                family_key = _corpus_key(
                                    family_pin.get("id", ""),
                                    family_pin.get("version", ""),
                                )
                                if family_key in resolved_by_key:
                                    member_edges.add(family_key[0])
                            for pin_key in ("member_fact_type", "fact_type"):
                                fact_pin = activity.get(pin_key)
                                if not isinstance(fact_pin, dict):
                                    continue
                                fact_id = fact_pin.get("id")
                                fact_version = fact_pin.get("version")
                                if not isinstance(fact_id, str) or not isinstance(fact_version, str):
                                    continue
                                fact_key = (fact_id, fact_version)
                                if fact_key in resolved_by_key:
                                    member_edges.add(fact_id)
                                else:
                                    member_edges.update(bundles_for_fact.get(fact_id, set()))
                    aggregation = citizen.get("aggregation")
                    if isinstance(aggregation, dict):
                        source_fact = aggregation.get("source_fact_type")
                        if isinstance(source_fact, dict):
                            fact_id = source_fact.get("id")
                            fact_version = source_fact.get("version")
                            if isinstance(fact_id, str) and isinstance(fact_version, str):
                                fact_key = (fact_id, fact_version)
                                if fact_key in resolved_by_key:
                                    member_edges.add(fact_id)
                                else:
                                    member_edges.update(bundles_for_fact.get(fact_id, set()))
                        source_rule = aggregation.get("source_rule")
                        if isinstance(source_rule, dict):
                            source_id = source_rule.get("id")
                            source_version = source_rule.get("version")
                            if (
                                isinstance(source_id, str)
                                and isinstance(source_version, str)
                                and (source_id, source_version) in resolved_by_key
                            ):
                                member_edges.add(source_id)
                # ADR 0077 Parts 3 and 4: a v13 selection reaches the
                # publishers of its declared reads and the facts and family
                # its activity names. authorization_closure adds the same edges.
                for declaration in v13_selection_declarations(citizen):
                    for symbol in subject_result_read_symbols(declaration):
                        member_edges.update(produced.get(symbol, []))
                    activity = declaration.get("activity")
                    if not isinstance(activity, Mapping):
                        continue
                    family_pin = activity.get("source_family")
                    if isinstance(family_pin, Mapping):
                        family_key = _corpus_key(str(family_pin.get("id", "")), str(family_pin.get("version", "")))
                        if family_key in resolved_by_key:
                            member_edges.add(family_key[0])
                    for fact_pin in selection_activity_fact_pins(activity):
                        fact_id, fact_version = fact_pin.get("id"), fact_pin.get("version")
                        if not isinstance(fact_id, str) or not isinstance(fact_version, str):
                            continue
                        if (fact_id, fact_version) in resolved_by_key:
                            member_edges.add(fact_id)
                        else:
                            member_edges.update(bundles_for_fact.get(fact_id, set()))
            elif citizen["schema"] == "form-field.v1":
                symbol = citizen["binds_symbol"]
                for p_id in produced.get(symbol, []):
                    member_edges.add(p_id)
                cit = citizen.get("citation")
                if cit and cit["id"] in member_ids:
                    member_edges.add(cit["id"])
            elif citizen["schema"] in CLOSURE_MAPPING_SCHEMAS:
                closure_pins: list[Any] = []
                if is_group_mapping(citizen):
                    closure_pins.append(citizen.get("closure_fact_type"))
                    for family_row in citizen.get("families") or []:
                        if isinstance(family_row, dict):
                            closure_pins.append(family_row.get("member_fact_type"))
                else:
                    for mapping_key in ("member_fact_type", "closure_fact_type"):
                        closure_pins.append(citizen.get(mapping_key))
                for ft_pin in closure_pins:
                    if ft_pin and ft_pin["id"] in member_ids:
                        member_edges.add(ft_pin["id"])
                    elif ft_pin:
                        member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] in CITATION_NAME_SCHEMAS:
                citation_fact_key = _exact_pin_key(citizen.get("fact_type"))
                if citation_fact_key is not None:
                    citation_edges[member_key] = citation_fact_members.get(citation_fact_key, set())
            elif citizen["schema"] in INPUT_QUESTION_SCHEMAS | ANSWER_EXPLANATION_SCHEMAS:
                ft_pin = citizen.get("fact_type")
                if ft_pin and ft_pin["id"] in member_ids:
                    member_edges.add(ft_pin["id"])
                elif ft_pin:
                    member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
                if citizen["family_id"] in member_ids:
                    member_edges.add(citizen["family_id"])
                ft_pin = citizen.get("fact_type")
                if ft_pin and ft_pin["id"] in member_ids:
                    member_edges.add(ft_pin["id"])
                elif ft_pin:
                    member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] == "taxable-interest-composition.v1":
                for c in citizen.get("constituents", []):
                    sf_id = c["source_family"]["id"]
                    if sf_id in member_ids:
                        member_edges.add(sf_id)
            elif citizen["schema"] == "source-family.v1":
                ft_id = citizen["member_predicate"]["fact_type"]
                for p_id in member_ids:
                    if ft_id in bundle_fact_type_ids.get(p_id, ()):
                        member_edges.add(p_id)
                # ALSO depend on source-closure-mapping for this family
                for closure_id in closure_ids_by_fact_type.get(ft_id, ()):
                    member_edges.add(closure_id)
                member_edges.update(fbe_ids_by_family.get(citizen["id"], ()))
            elif citizen["schema"] == "source-family.v1":
                ft_id = citizen["member_predicate"]["fact_type"]
                for closure_id in closure_v4_ids_by_fact_type.get(ft_id, ()):
                    member_edges.add(closure_id)
                member_edges.update(fbe_ids_by_family.get(citizen["id"], ()))
            elif is_attachment(citizen):
                for part in citizen.get("itemizations", []):
                    authority = part.get("authority", {})
                    if authority.get("kind") == "composition":
                        composition_pin = authority.get("composition", {})
                        if composition_pin.get("id") in member_ids:
                            member_edges.add(composition_pin["id"])
                    for row_set in part.get("row_sets", []):
                        rows = row_set.get("rows", {})
                        family_pin = rows.get("source_family", {})
                        if family_pin.get("id") in member_ids:
                            member_edges.add(family_pin["id"])
                        member_pin = rows.get("member_fact_type", {})
                        if member_pin.get("id") in member_ids:
                            member_edges.add(member_pin["id"])
                        if rows.get("op") == "collect_subject_results":
                            publisher_id = rows["publisher"]["id"]
                            if publisher_id in member_ids:
                                member_edges.add(publisher_id)
                            member_edges.update(produced.get(row_set["subtotal_symbol"], []))
                    for adjustment in part.get("adjustment_rows", []):
                        row_specs: list[dict[str, Any]] = []
                        selection = adjustment.get("selection")
                        if isinstance(selection, dict):
                            row_specs.extend(
                                path.get("rows", {})
                                for path in selection.get("paths", [])
                                if isinstance(path, dict)
                            )
                        else:
                            row_specs.append(adjustment.get("rows", {}))
                        for rows in row_specs:
                            if not isinstance(rows, dict):
                                continue
                            for pin_key in ("source_family", "member_fact_type", "fact_type"):
                                dependency_pin = rows.get(pin_key, {})
                                if dependency_pin.get("id") in member_ids:
                                    member_edges.add(dependency_pin["id"])
                    if has_conditional_parts(citizen):
                        # v12: a conditional part's tie-out line and a limited
                        # part's limit symbol are read at run time, so their
                        # producers are inbound edges of the attachment.
                        tie = part.get("tie_out", {})
                        v12_symbols = [tie.get("line_symbol")]
                        if isinstance(tie.get("limited_to"), dict):
                            v12_symbols.append(tie["limited_to"].get("symbol"))
                        for v12_symbol in v12_symbols:
                            for p_id in produced.get(v12_symbol, []):
                                member_edges.add(p_id)
                for answer in citizen.get("completeness", {}).get("required_answers", []):
                    fact_pin = answer.get("fact_type", {})
                    if fact_pin.get("id") in member_ids:
                        member_edges.add(fact_pin["id"])
                requirement = citizen.get("requirement", {})
                for subtotal in requirement.get("subtotals", []):
                    for p_id in produced.get(subtotal, []):
                        member_edges.add(p_id)
                citation_pin = requirement.get("citation", {})
                if citation_pin.get("id") in member_ids:
                    member_edges.add(citation_pin["id"])
                threshold_pin = requirement.get("threshold_parameter", {})
                if threshold_pin.get("id") in member_ids:
                    member_edges.add(threshold_pin["id"])
                for trigger in requirement.get("triggers", []):
                    if not isinstance(trigger, dict):
                        continue
                    # attachment-rule.v11 threshold triggers nest their
                    # subtotal symbols under the trigger object.  Preserve
                    # inbound reachability to those producers just as the
                    # historical top-level requirement did.
                    for subtotal in trigger.get("subtotals", []):
                        for p_id in produced.get(subtotal, []):
                            member_edges.add(p_id)
                    for pin_key in ("citation", "threshold_parameter", "fact_type"):
                        dependency_pin = trigger.get(pin_key, {})
                        if dependency_pin.get("id") in member_ids:
                            member_edges.add(dependency_pin["id"])
            elif citizen["schema"] == "bundle.v1":
                for ft in citizen.get("fact_types", []):
                    if "quantity" in ft:
                        q_id = ft["quantity"]["id"]
                        if q_id in member_ids:
                            member_edges.add(q_id)
                    optional_default = ft.get("optional_default")
                    if isinstance(optional_default, dict):
                        parameter = optional_default.get("parameter")
                        if isinstance(parameter, dict) and parameter.get("id") in member_ids:
                            member_edges.add(parameter["id"])

        if exact_surface:
            # Citation names target exact members. Leave id-only dependencies
            # with their existing meaning, even when an id has several pins.
            pins_by_id: dict[str, set[tuple[str, str]]] = {}
            for pin in package["members"]:
                pins_by_id.setdefault(pin["id"], set()).add((pin["id"], pin["version"]))
            roots_by_pin = {
                (pin["id"], pin["version"]) for pin in package.get("entrypoints", [])
                if (pin["id"], pin["version"]) in pins_by_id.get(pin["id"], ())
            }
            roots_by_pin.update(
                (pin["id"], pin["version"]) for pin, citizen in resolved
                if citizen["schema"] == "form-field.v1"
            )
            pending = list(roots_by_pin)
            visited_pins = set(pending)
            while pending:
                current = pending.pop()
                neighbors = citation_edges.get(current, set()).union(
                    neighbor for ident in adj_by_pin.get(current, ())
                    for neighbor in pins_by_id.get(ident, ())
                )
                new_pins = neighbors - visited_pins
                visited_pins.update(new_pins)
                pending.extend(new_pins)
            for pin in package["members"]:
                if (pin["id"], pin["version"]) not in visited_pins:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "MEMBER_UNREACHABLE",
                        f"member {pin['id']} is unreachable from package entrypoints or form fields",
                    ))
        else:
            roots = set()
            for entry in package.get("entrypoints", []):
                roots.add(entry["id"])
            for pin, citizen in resolved:
                if citizen["schema"] == "form-field.v1":
                    roots.add(pin["id"])

            queue = list(roots & member_ids)
            visited = set(queue)
            while queue:
                curr = queue.pop(0)
                for neighbor in adj.get(curr, []):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)

            for m_id in member_ids:
                if m_id not in visited:
                    m_pin = next(p for p in package["members"] if p["id"] == m_id)
                    issues.append(MemberIssue(m_id, m_pin["version"], "MEMBER_UNREACHABLE",
                                             f"member {m_id} is unreachable from package entrypoints or form fields"))

    # 9. Universe guard (ADR-0035): no rule may consume recorded-non-composable
    # content named by a dividend-universe citizen.
    source_family_members = {
        citizen["id"]: citizen["member_predicate"]["fact_type"]
        for _, citizen in resolved
        if citizen["schema"] == "source-family.v1"
    }
    recorded_non_composable: set[str] = set()
    composable_box2a_members: set[str] = set()
    composable_box12_members: set[str] = set()
    composable_box8_members: set[str] = set()
    composable_box7_members: set[str] = set()
    historical_recorded_boxes_v1 = False
    successor_box2a_member = False
    historical_recorded_box12 = False
    successor_box12_member = False
    historical_recorded_box7 = False
    successor_box7_member = False
    historical_line2a_v1 = False
    successor_box8_member = False
    for _, citizen in resolved:
        if citizen["schema"] == "dividend-universe.v1":
            recorded_non_composable.add(citizen["recorded_boxes_fact_type"]["id"])
            for box in citizen.get("composable_boxes", []):
                family = box.get("family") or {}
                family_id = family.get("id")
                member = source_family_members.get(str(family_id))
                if member and box.get("box") == "2a":
                    composable_box2a_members.add(member)
                if member and box.get("box") == "12":
                    composable_box12_members.add(member)
                if member and box.get("box") == "7":
                    composable_box7_members.add(member)
        elif citizen["schema"] == "source-family.v1":
            if citizen.get("id") == "tax.us.2025.f1099div.12":
                composable_box12_members.add(citizen["member_predicate"]["fact_type"])
            if citizen.get("id") == "tax.us.2025.f1099int.b8":
                composable_box8_members.add(citizen["member_predicate"]["fact_type"])
                successor_box8_member = True
            if citizen.get("id") == "tax.us.2025.f1099div.7":
                composable_box7_members.add(citizen["member_predicate"]["fact_type"])
                successor_box7_member = True
        if citizen["schema"] == "fact-type.v1":
            if (
                citizen.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                and citizen.get("version") == "v1"
            ):
                historical_recorded_boxes_v1 = True
            if citizen.get("id") == "tax.us.2025.f1099div.box2a-capital-gain-distribution":
                successor_box2a_member = True
                composable_box2a_members.add(citizen["id"])
        if is_rule(citizen):
            if (
                citizen.get("id") == "tax.us.2025.rule.form1040-line2a"
                and citizen.get("version") == "v1"
            ):
                historical_line2a_v1 = True
        if citizen["schema"] == "bundle.v1":
            for fact_type in citizen.get("fact_types", []):
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and fact_type.get("version") == "v1"
                ):
                    historical_recorded_boxes_v1 = True
                if fact_type.get("id") == "tax.us.2025.f1099div.box2a-capital-gain-distribution":
                    successor_box2a_member = True
                    composable_box2a_members.add(fact_type["id"])
                if fact_type.get("id") == "tax.us.2025.f1099div.box12-exempt-interest-dividends":
                    successor_box12_member = True
                if fact_type.get("id") == "tax.us.2025.f1099int.box8-tax-exempt-interest":
                    successor_box8_member = True
                    composable_box8_members.add(fact_type["id"])
                if fact_type.get("id") == "tax.us.2025.f1099div.box7-foreign-tax-paid":
                    successor_box7_member = True
                    composable_box7_members.add(fact_type["id"])
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and "12" in fact_type.get("value_schema", {}).get("properties", {})
                ):
                    historical_recorded_box12 = True
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and "7" in fact_type.get("value_schema", {}).get("properties", {})
                ):
                    historical_recorded_box7 = True
    # ADR-0050 decision 3: reject mixed historical recorded box-2a content and
    # successor family members in one adopted package graph.
    if historical_recorded_boxes_v1 and successor_box2a_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX2A_GRAPH",
            "package admits both historical recorded-boxes v1 (property 2a) and "
            "successor box-2a family members; exclusive graphs only",
        ))
    if historical_recorded_box12 and successor_box12_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX12_GRAPH",
            "package admits both historical recorded-boxes content with box 12 "
            "and successor box-12 family members; exclusive graphs only",
        ))
    if historical_recorded_box7 and successor_box7_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX7_GRAPH",
            "package admits both historical recorded-boxes content with box 7 "
            "and successor box-7 family members; exclusive graphs only",
        ))
    # B8-C3: historical box-12-only line-2a@v1 is exclusive against the box-8
    # multi-family successor graph.
    if historical_line2a_v1 and successor_box8_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_LINE2A_GRAPH",
            "package admits both historical rule.form1040-line2a@v1 and successor "
            "box-8 family members; exclusive graphs only",
        ))
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        collect_names: set[str] = set()
        for expression in _rule_expression_nodes(citizen):
            for collect in _iter_collect_exprs(expression):
                name = collect.get("name")
                if isinstance(name, str):
                    collect_names.add(name)
        consumed = collect_names | set(citizen.get("requires", []))
        consumed.update(
            ref for expression in _rule_expression_nodes(citizen)
            for ref in _iter_ref_names(expression)
        )
        consumed.update(
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_bound_source_names(expression)
        )
        for forbidden in sorted(consumed & recorded_non_composable):
            issues.append(MemberIssue(pin["id"], pin["version"], "RECORDED_NON_COMPOSABLE_INPUT",
                                      f"rule consumes recorded-non-composable content {forbidden!r}; the dividend universe does not compose residual recorded boxes"))
        # ADR-0050 decision 6/7: line 9 and line 16 successors consume selected
        # publications only — never raw box-2a members via collect/ref.
        publishes = citizen.get("publishes", "")
        if publishes in {
            "tax.us.2025.income.total-income",
            "tax.us.2025.tax.total-tax",
        }:
            raw_box2a = sorted(consumed & composable_box2a_members)
            if raw_box2a:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX2A_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-2a members "
                    f"{raw_box2a}; selected line-7a publication only",
                ))
            raw_box12 = sorted(consumed & composable_box12_members)
            if raw_box12:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX12_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-12 members "
                    f"{raw_box12}; exempt-interest dividends remain reported-only",
                ))
            raw_box8 = sorted(consumed & composable_box8_members)
            if raw_box8:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX8_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-8 members "
                    f"{raw_box8}; tax-exempt interest remains reported-only",
                ))
            raw_box7 = sorted(consumed & composable_box7_members)
            if raw_box7:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX7_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-7 members "
                    f"{raw_box7}; foreign tax paid is a credit source, never income",
                ))

    # 10. Attachment answer encoding guard (ADR-0036 production condition 2).
    # Completeness is presence-semantics only because every answer value is
    # truthy: the categorical all-truthy string domain pin is load-bearing, so
    # a boolean or otherwise falsy-encodable Part III answer fact type on an
    # attachment is rejected at admission.
    for pin, citizen in resolved:
        if not is_attachment(citizen):
            continue
        answers = list(citizen["completeness"]["required_answers"])
        for branch in citizen["completeness"].get("branch_requirements", []):
            answers.extend(branch.get("adds_required", []))
        for answer in answers:
            answer_pin = answer["fact_type"]
            answer_key = _corpus_key(answer_pin["id"], answer_pin["version"])
            fact_type = fact_types_by_key.get(answer_key)
            if fact_type is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT",
                                          f"answer fact type {answer_key} not in package fact surface"))
                continue
            value_schema = fact_type.get("value_schema", {})
            domain = value_schema.get("enum")
            categorical = (
                list(value_schema) == ["enum"]
                and isinstance(domain, list)
                and len(domain) > 0
                and all(isinstance(v, str) and v for v in domain)
            )
            if not categorical:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_NOT_CATEGORICAL",
                                          f"answer fact type {answer_pin['id']!r} must declare a categorical all-truthy string domain "
                                          f"(e.g. yes/no); boolean or falsy-valued encodings can short-circuit completeness"))
            # ADR-0055 Decision 1: a "value"-checked answer's `equals` must
            # itself be a value the fact type's own declared domain admits -
            # a required equality against an impossible value can never be
            # satisfied, so completeness could never be reached honestly.
            elif answer.get("check") == "value" and answer.get("equals") not in domain:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_EQUALS_NOT_IN_DOMAIN",
                                          f"answer fact type {answer_pin['id']!r} check:value equals "
                                          f"{answer.get('equals')!r}, not in its own declared domain {domain}"))

        requirement = citizen.get("requirement", {})
        # attachment-rule.v1 (and the same top-level shape on later
        # versions) names threshold_parameter on the requirement itself.
        # The any_trigger loop below only sees pins nested under triggers.
        top_threshold = requirement.get("threshold_parameter")
        if isinstance(top_threshold, dict) and top_threshold:
            threshold_key = _corpus_key(
                top_threshold.get("id", ""),
                top_threshold.get("version", ""),
            )
            # Track 5d is bounded to version authority: reject when another
            # version of this parameter id is resolved but the pinned one is
            # not, so no sibling can stand in for it. A top-level threshold
            # whose parameter is absent altogether was never checked here;
            # runtime blocks it DEPENDENCY_ABSENT. That wider gap is reported
            # to the owner, not closed by this track.
            sibling_resolved = any(
                key[0] == threshold_key[0] for key in parameter_keys
            )
            if threshold_key not in parameter_keys and sibling_resolved:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TRIGGER_PARAMETER_ABSENT",
                    f"threshold parameter {threshold_key} is not a package parameter member",
                ))
        triggers = requirement.get("triggers", []) if requirement.get("kind") == "any_trigger" else []
        for trigger in triggers:
            if not isinstance(trigger, dict):
                continue
            if trigger.get("kind") == "derived_activity":
                fact_pin = trigger.get("fact_type", {})
                fact_key = _corpus_key(fact_pin.get("id", ""), fact_pin.get("version", ""))
                if fact_key not in fact_types_by_key:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_TRIGGER_FACT_TYPE_ABSENT",
                        f"derived_activity fact type {fact_key} not in package fact surface",
                    ))
            citation_pin = trigger.get("citation", {})
            citation_key = _corpus_key(citation_pin.get("id", ""), citation_pin.get("version", ""))
            if citation_key not in citation_keys:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TRIGGER_CITATION_ABSENT",
                    f"trigger citation {citation_key} is not an exact citation package member",
                ))
            threshold_pin = trigger.get("threshold_parameter", {})
            if threshold_pin:
                threshold_key = _corpus_key(threshold_pin.get("id", ""), threshold_pin.get("version", ""))
                if threshold_key not in parameter_keys:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_TRIGGER_PARAMETER_ABSENT",
                        f"trigger threshold parameter {threshold_key} is not a package parameter member",
                    ))

    # 10b. attachment-rule.v2 authority and row-set admission. Schema shape
    # alone cannot prove that a row set belongs to its declared family or that
    families_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] == "source-family.v1"
    }
    compositions_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] == "taxable-interest-composition.v1"
    }
    row_publishers: dict[str, list[dict[str, Any]]] = {}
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
    derived_row_families: dict[str, set[str]] = {}
    derived_subtotal_families: dict[str, str] = {}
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
                if actual_slots != authority_slots:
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

    # 10c. attachment-rule.v6 keeps the v2 positive row contract and adds a
    # closed, typed subtractive surface.  The schema fixes the vocabulary;
    # admission fixes the joins and the signed whole-part surface.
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

    # 10a. Declared-absence CMDN member domain guard (ADR-0038 production
    # condition 1): a conditional_dependency_set member fact type that the
    # *same rule* also reads categorically (a category_literal naming it)
    # must declare the categorical {yes, no} domain, never boolean or an
    # open string domain - the same categorical-domain-pin load-bearing
    # pattern check 10 established for attachment answers, generalized to
    # CMDN's second declared-absence consumer. Scoped to category_literal-
    # referenced members only, never every CMDN member unconditionally:
    # ADR-0037's own generic substrate members are ordinary numeric/other
    # reads with no categorical shape at all, and must stay domain-agnostic
    # (this guard is additive to ADR-0038's own instantiation, not a
    # retroactive constraint on the substrate ADR-0037 already committed
    # and reviewed). A member's symbol name resolves to its fact type id
    # through a package input_binding when one is declared, falling back to
    # the legacy demo-path convention (symbol == fact type id) every other
    # unbound rule-artifact.v3 ref already relies on (see marshal.py).
    binding_fact_types_local = {
        binding["symbol"]: binding["fact_type"]["id"]
        for binding in package.get("input_bindings", [])
    }
    binding_versions = {
        binding["symbol"]: binding["fact_type"]["version"]
        for binding in package.get("input_bindings", [])
        if isinstance(binding.get("fact_type"), dict)
        and isinstance(binding["fact_type"].get("version"), str)
    }
    for pin, citizen in resolved:
        # v6 is v4's grammar plus multiply/divide/collect_categorical_all_equal
        # (Form 1098-E Student Loan Interest Deduction milestone Tracks
        # 1/6b); the conditional_dependency_set/category_literal domain-match
        # check applies identically. v11 is v10's grammar plus
        # subject/joined/direction; the same when/value shape applies.
        if not is_rule(citizen):
            continue
        member_names = {
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_cds_member_names(expression)
        }
        categorical_fact_types = {
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_category_literal_fact_types(expression)
        }
        for name in sorted(member_names):
            fact_type_id = binding_fact_types_local.get(name, name)
            if fact_type_id not in categorical_fact_types:
                continue
            fact_type = _fact_type_for_pin(
                fact_type_id,
                binding_versions.get(name),
                {},
                fact_types_by_key,
            )
            if fact_type is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT",
                                          f"conditional_dependency_set member {name!r} names no fact type "
                                          f"in the package fact surface"))
                continue
            if not _is_yes_no_domain(fact_type.get("value_schema", {})):
                issues.append(MemberIssue(pin["id"], pin["version"], "CONDITIONAL_DEPENDENCY_MEMBER_NOT_YES_NO",
                                          f"conditional_dependency_set member fact type {fact_type_id!r} must "
                                          f"declare the categorical {{yes, no}} domain, never boolean or an "
                                          f"open string domain"))

    # 10b. category_literal exact-pin fidelity: a category_literal node names
    # a fact type by (id, version) - an exact pin, the same as any other pin
    # in this corpus. If the package's selected fact surface does not
    # actually contain that exact (id, version) as a member, the citizen's
    # own declared bytes claim a dependency the package silently replaced -
    # execution then validates against whatever version the package *does*
    # select, while the artifact still says it depends on the one that is no
    # longer there. This is a version-fidelity check independent of 10a's
    # domain-shape guard: a fact type can satisfy 10a's {yes, no} domain
    # while still not being the exact version the citizen's category_literal
    # names.
    for pin, citizen in resolved:
        pinned = {
            pin for expression in _rule_expression_nodes(citizen)
            for pin in _iter_category_literal_fact_type_pins(expression)
        }
        for fact_type_id, fact_type_version in sorted(pinned):
            if (fact_type_id, fact_type_version) not in fact_types_by_key:
                issues.append(MemberIssue(pin["id"], pin["version"], "CATEGORY_LITERAL_PIN_STALE",
                                          f"category_literal names {fact_type_id!r} version "
                                          f"{fact_type_version!r}, which is not a member of this "
                                          f"package's fact surface"))

    # 10c. Field-ref load-time check (ADR-0067 Decision 4): a `ref` node's
    # optional `field` must name a property on the bound fact type's
    # value_schema.properties. Misspelled fields and field-on-scalar are
    # rejected here, never as a silent None/zero at evaluation.
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        for expression in _rule_expression_nodes(citizen):
            field_rule = dict(citizen)
            field_rule["when"] = expression
            field_rule["value"] = None
            issues.extend(check_field_ref_bindings(
                field_rule, {}, binding_fact_types_local,
                fact_types_by_key=fact_types_by_key,
                binding_versions=binding_versions,
            ))

    # 11. Unique output ownership (decision 7)
    declared_conflicts = {c["symbol"] for c in package.get("conflict_semantics", [])}
    output_owners: dict[str, str] = {}
    for symbol, owners in sorted(produced.items()):
        if len(owners) > 1 and symbol not in declared_conflicts:
            issues.append(MemberIssue(owners[1], "", "OUTPUT_OWNERSHIP_CONFLICT",
                                      f"symbol {symbol!r} published by {sorted(owners)}"))
        output_owners[symbol] = owners[0]

    # 12. Declarative Constraints (ADR-0066)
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
        {**member, "recorded_column_family": family_id}
        if (family_id := derived_subtotal_families.get(member.get("publishes", ""))) is not None
        and not _is_constrained(families_by_id[family_id])
        else member
        for member in final_resolved
    ]
    issues.extend(check_validation_graph(
        final_resolved, families_by_id, families_by_subtotal, package_id,
        derived_row_families=derived_row_families,
    ))

    return PackageValidation(
        package_id=package_id,
        ok=not issues,
        issues=tuple(issues),
        output_owners=output_owners,
        citation_resolutions=tuple(
            CitationResolution(citation_id=citation_id, version=version)
            for citation_id, version in sorted(citation_keys)
        ),
        resolved_members=tuple(final_resolved),
    )
