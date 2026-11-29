"""Prepare recorded act lists for adoption of the v110 sale-only core."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from functools import cache
import json
from typing import Any, cast

from packages.tax.loader import retired_sale_companions
from tools import recorded_replay as replay
from tools.package_successor import load_corpus

CORE_ID = "tax.us.2025.package.core-calculations"
LEGACY_VERSION = "v109"
SALE_ONLY_VERSION = "v110"
COMPANIONS = retired_sale_companions(CORE_ID, SALE_ONLY_VERSION)
Json = dict[str, Any]


@cache
def members(version: str) -> dict[str, Json]:
    core = replay.resolve_core(version)
    corpus, _ = load_corpus(core.content)
    return {
        pin["id"]: corpus[(pin["id"], pin["version"])]
        for pin in json.loads(core.package_path.read_bytes())["members"]
    }


def bundle_facts(members_by_id: dict[str, Json]) -> set[str]:
    return {
        fact["id"] for member in members_by_id.values()
        for fact in member.get("fact_types", ())
    }


@dataclass(frozen=True)
class MigrationSurface:
    source: dict[str, Json]
    successor: dict[str, Json]
    retired_facts: frozenset[str]
    retired_members: frozenset[str]


@cache
def migration_surface() -> MigrationSurface:
    source = members(LEGACY_VERSION)
    successor = members(SALE_ONLY_VERSION)
    retired_facts = frozenset(bundle_facts(source) - bundle_facts(successor))
    if not COMPANIONS <= retired_facts:
        raise ValueError("sale-only core still declares a companion fact")
    return MigrationSurface(source, successor, retired_facts, frozenset(source.keys() - successor.keys()))


def act_finding(act: Json) -> Json:
    payload = act["payload"]
    return payload.get("finding") or payload.get("member", {}).get("finding") or {}


def migrate_recorded_acts(acts: replay.Acts) -> replay.Acts:
    """Copy the recorded list for the replay harness's ordinary adoption.

    Resolve the adopted vocabularies against v110 and discard the retired
    companion findings, family acts and closure answers. The old list
    continues to be usable under its original adoption.
    """
    surface = migration_surface()
    retained = []
    for source in acts:
        payload = source["payload"]
        bundle = payload.get("bundle")
        if bundle and bundle["id"] in surface.source:
            if bundle["id"] in surface.retired_members:
                continue
            payload = {**payload, "bundle": surface.successor[bundle["id"]]}
        if payload.get("family", {}).get("id") in surface.retired_members:
            continue
        if act_finding(source).get("fact_id", "").partition("|")[0] in surface.retired_facts:
            continue
        retained.append(deepcopy({**source, "payload": payload}))
    return cast(replay.Acts, replay._get_harness().renumber(retained))
