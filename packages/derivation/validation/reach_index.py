"""The lookup tables that inbound reachability builds its member graph from."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from packages.derivation.rule_ast import ParsedRuleArtifact
from packages.derivation.validation.closure import CLOSURE_MAPPING_SCHEMAS, FAMILY_BLOCK_EXPLANATION_SCHEMAS
from packages.derivation.validation.context import ValidationContext
from packages.derivation.shapes import is_group_mapping
from packages.derivation.validation.walkers import _citation_name_fact_members


@dataclass(slots=True)
class ReachIndex:
    """Indexes over the resolved members, built once and read by every edge step.

    ``adj`` (by member id) and ``adj_by_pin`` (by exact pin) are the two edge
    stores: the exact-surface walk reads the second, the legacy walk the first.
    """

    package: dict[str, Any]
    package_id: str
    issues: list[Any]
    resolved: list[tuple[dict[str, Any], dict[str, Any]]]
    resolved_by_key: dict[tuple[str, str], dict[str, Any]]
    parsed_rules: dict[tuple[str, str], ParsedRuleArtifact]
    member_ids: set[str]
    produced: dict[str, list[str]]
    citation_keys: set[tuple[str, str]]
    exact_surface: bool
    adj: dict[str, set[str]]
    adj_by_pin: dict[tuple[str, str], set[str]]
    citation_edges: dict[tuple[str, str], set[tuple[str, str]]]
    citation_fact_members: dict[tuple[str, str], set[tuple[str, str]]]
    bundles_for_fact: dict[str, set[str]]
    binding_fact_types: dict[str, str]
    role_canons: set[str]
    bundle_fact_type_ids: dict[str, set[str]]
    closure_ids_by_fact_type: dict[Any, list[str]]
    fbe_ids_by_family: dict[str, list[str]]


def build_reach_index(ctx: ValidationContext) -> ReachIndex:
    """Index the resolved members for the edge steps."""
    package = ctx.package
    resolved = ctx.resolved
    member_ids = ctx.member_ids
    citation_names = ctx.citation_names

    adj: dict[str, set[str]] = {m_id: set() for m_id in member_ids}
    exact_surface = bool(citation_names)
    adj_by_pin: dict[tuple[str, str], set[str]] = {}
    citation_edges: dict[tuple[str, str], set[tuple[str, str]]] = {}
    citation_fact_members = (
        _citation_name_fact_members(
            ((pin["id"], pin["version"]), citizen) for pin, citizen in resolved
        ) if exact_surface or any(parsed.layered is not None for parsed in ctx.parsed_rules.values()) else {}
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
            else:
                closure_ids_by_fact_type.setdefault(
                    c2.get("member_fact_type", {}).get("id"), []
                ).append(c2["id"])

    return ReachIndex(
        package=package,
        package_id=ctx.package_id,
        issues=ctx.issues,
        resolved=resolved,
        resolved_by_key=ctx.resolved_by_key,
        parsed_rules=ctx.parsed_rules,
        member_ids=member_ids,
        produced=ctx.produced,
        citation_keys=ctx.citation_keys,
        exact_surface=exact_surface,
        adj=adj,
        adj_by_pin=adj_by_pin,
        citation_edges=citation_edges,
        citation_fact_members=citation_fact_members,
        bundles_for_fact=bundles_for_fact,
        binding_fact_types=binding_fact_types,
        role_canons=role_canons,
        bundle_fact_type_ids=bundle_fact_type_ids,
        closure_ids_by_fact_type=closure_ids_by_fact_type,
        fbe_ids_by_family=fbe_ids_by_family,
    )
