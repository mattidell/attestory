"""Adopt the sale-only core: move a saved return's sale amounts onto the sale.

ADR 0092 Decision 5. Core v110 records each Form 8949 amount once, on the
sale object, and retires the separate per-column companion facts, their
families and their closure answers. A saved return that recorded both forms
moves to v110 by appending acts, never by rewriting its history:

1. the Schedule 8812 line 2b question vocabulary is adopted when declared
   by the successor, and revised vocabulary already in the journal is adopted
   again at its successor body;
2. each current companion that is a family member is removed by a member
   transition at its family's current horizon;
3. each other current finding of a retired fact type (a companion closure
   answer, an amounts-agree answer) is retracted.

The sale is never touched, so where the two copies disagree the sale's amount
is what v110 reads, with no note. A companion with no current sale is simply
removed. The appended acts precede the v110 package adoption in one save.

A companion written after adoption stays current, and the live run refuses
it (``RETIRED_SALE_COMPANION``). Older cores retire nothing, so adopting one
appends only the adoption.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.findings import FindingState, companion_registry_for_package, project
from packages.kernel.horizons import current_horizon_id
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import (
    code_b_scalar_presence_pairs,
    no1099b_scalar_presence_pairs,
    noncovered_scalar_presence_pairs,
    retired_sale_companions,
)

Json = dict[str, Any]
Members = Mapping[str, Mapping[str, Any]]
BUNDLE_ROLE = "fact-type-bundle"
SCH8812_LINE_2B_BUNDLE = "tax.us.2025.sch8812-line2b-questions.vocabulary"


class SaleOnlyAdoptionError(ValueError):
    """The successor cannot be adopted from this saved return as declared."""


@dataclass(frozen=True)
class RetiredSurface:
    """What the successor core no longer declares, read from the two packages."""

    successor_bundles: Mapping[str, Mapping[str, Any]]
    retired_facts: frozenset[str]
    retired_members: frozenset[str]


def _bundle_facts(members: Members) -> set[str]:
    return {
        fact["id"] for member in members.values()
        if member.get("role", BUNDLE_ROLE) == BUNDLE_ROLE
        for fact in member.get("fact_types", ())
    }


def _legacy_sale_facts(companions: frozenset[str]) -> frozenset[str]:
    """The companion facts and their retired closure and check vocabulary."""
    closure_answers = {
        f"{sale.removesuffix('-txn')}-{column}.source-closure"
        for fact in companions
        for sale, _, column in (fact.rpartition("."),)
    }
    checked_sales = {
        sale
        for pairs in (noncovered_scalar_presence_pairs(), no1099b_scalar_presence_pairs(),
                      code_b_scalar_presence_pairs())
        for fact, sale in pairs.items() if fact in companions
    }
    check_facts = {
        f"{sale}.{suffix}" for sale in checked_sales
        for suffix in ("amounts-agree", "amounts-check-inert-path-unwritten")
    }
    return companions | closure_answers | check_facts


def retired_surface(package: tuple[str, str], predecessor: Members, successor: Members) -> RetiredSurface:
    """The successor's bundles and every fact type and member it retires.

    Package member and vocabulary differences come from the supplied pair.
    The target's legacy sale vocabulary is included independently, so passing
    a sale-only predecessor still retires the full v109 sale surface.
    """
    successor_facts = _bundle_facts(successor)
    legacy_sale_facts = _legacy_sale_facts(retired_sale_companions(*package))
    if legacy_sale_facts & successor_facts:
        raise SaleOnlyAdoptionError("the successor must retire every legacy sale fact")
    retired_facts = legacy_sale_facts | (_bundle_facts(predecessor) - successor_facts)
    return RetiredSurface(
        successor_bundles={
            name: body for name, body in successor.items() if "fact_types" in body
        },
        retired_facts=retired_facts,
        retired_members=frozenset(predecessor.keys() - successor.keys()),
    )


def _adopted_bundles(acts: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    adopted: dict[str, Mapping[str, Any]] = {}
    for act in acts:
        if act.get("kind") == "bundle-adoption":
            bundle = act["payload"]["bundle"]
            adopted[bundle["id"]] = bundle
    return adopted


def _member_families(acts: Sequence[Mapping[str, Any]]) -> dict[str, tuple[Json, Json]]:
    """Finding id -> (family pin, scope) of the member transition that asserted it."""
    families: dict[str, tuple[Json, Json]] = {}
    for act in acts:
        if act.get("kind") != "member-transition":
            continue
        payload = act["payload"]
        finding = payload.get("member", {}).get("finding")
        if isinstance(finding, dict):
            families[finding["id"]] = (dict(payload["family"]), dict(payload["scope"]))
    return families


def current_retired_findings(state: FindingState, retired_facts: frozenset[str]) -> list[Json]:
    current = compute_currency(state).current_finding_ids
    return [
        dict(state.findings[fid]) for fid in sorted(current)
        if fid in state.findings and state.findings[fid]["fact_id"].partition("|")[0] in retired_facts
    ]


def sale_only_migration(
    acts: Sequence[Mapping[str, Any]],
    *,
    package: tuple[str, str],
    predecessor: Members,
    successor: Members,
    registry: SchemaRegistry,
    actor: str,
    at: str,
    act_prefix: str,
) -> list[Json]:
    """The acts to append before adopting ``package`` on ``acts``.

    Returns an empty list when ``package`` retires no sale companion. The
    returned acts carry ``committed_against`` from ``len(acts)`` onward.
    """
    if not retired_sale_companions(*package):
        return []
    surface = retired_surface(package, predecessor, successor)
    # Fold under the successor's companion maps, as the log is folded once the
    # adoption is appended: v110 no longer pairs a companion with its sale.
    registry = companion_registry_for_package(registry, package)
    recorded = tuple(dict(act) for act in acts)
    appended: list[Json] = []

    def append(kind: str, payload: Json) -> None:
        index = len(acts) + len(appended)
        appended.append({
            "schema": "act.v1", "act_id": f"{act_prefix}.{len(appended):03d}", "kind": kind,
            "actor": actor, "at": at, "committed_against": index, "payload": payload,
        })

    adopted_bundles = _adopted_bundles(acts)
    for name, body in sorted(surface.successor_bundles.items()):
        if (name in adopted_bundles or name == SCH8812_LINE_2B_BUNDLE) and adopted_bundles.get(name) != body:
            append("bundle-adoption", {"bundle": dict(body)})

    state = project((*recorded, *appended), registry)
    families = _member_families(acts)
    horizons: dict[tuple[str, str, tuple[tuple[str, str], ...]], str] = {}
    for finding in current_retired_findings(state, surface.retired_facts):
        if finding["fact_id"] in state.withdrawn_fact_ids or finding["id"] not in families:
            continue
        family, scope = families[finding["id"]]
        chain = (family["id"], family["version"], tuple(sorted(scope.items())))
        predecessor_horizon = horizons.get(chain) or current_horizon_id(state.horizon_state, family, scope)
        if predecessor_horizon is None:
            raise SaleOnlyAdoptionError(f"retired family {family['id']} has no current horizon")
        horizon = f"{act_prefix}.{len(appended):03d}.horizon"
        append("member-transition", {
            "family": family, "scope": scope,
            "member": {"action": "remove", "fact_id": finding["fact_id"]},
            "successor": {"id": horizon, "predecessor": predecessor_horizon},
        })
        horizons[chain] = horizon

    state = project((*recorded, *appended), registry)
    for finding in current_retired_findings(state, surface.retired_facts):
        append("finding-retracted", {"finding_id": finding["id"]})
    return appended


def adopt_sale_only_core(
    log: ActLog,
    adoption: Mapping[str, Any],
    *,
    predecessor: Members,
    successor: Members,
    expected_revision: int,
    act_prefix: str,
) -> int:
    """Append the migration and the package adoption to ``log`` as one save.

    ``adoption`` is the package-adoption act for the successor core. The
    migration acts take its actor and time. Nothing is written on refusal.
    """
    contents = log.read()
    if contents.revision != expected_revision:
        raise SaleOnlyAdoptionError("adoption was prepared at a different workspace revision")
    pin = adoption["payload"]["package"]
    package = (pin["id"], pin["version"])
    migration = sale_only_migration(
        contents.acts, package=package,
        predecessor=predecessor, successor=successor, registry=log.registry,
        actor=adoption["actor"], at=adoption["at"], act_prefix=act_prefix,
    )
    final = {**adoption, "committed_against": expected_revision + len(migration)}
    legacy_sale_facts = _legacy_sale_facts(retired_sale_companions(*package))
    if legacy_sale_facts:
        registry = companion_registry_for_package(log.registry, package)
        candidate = project((*contents.acts, *migration, final), registry)
        if current_retired_findings(candidate, legacy_sale_facts):
            raise SaleOnlyAdoptionError("adoption would leave a current retired sale fact")
    return log.append_batch([*migration, final], expected_revision=expected_revision)
