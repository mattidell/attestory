"""Migrate recorded act lists onto the current sale-only core.

The migration itself is ``packages.tax.sale_only_adoption``: the same acts a
live workspace appends when it adopts the core. Stage 2A left one core (v1),
which already records each sale amount once. This module names that core and
supplies its member bodies. A recorded list that still carries a retired
companion is moved by appending acts, as before.
"""

from __future__ import annotations

from copy import deepcopy
from functools import cache
import json
from typing import Any, cast

from packages.kernel.findings import companion_registry_for_package, project
from packages.derivation.loader import DerivationSchemas
from packages.tax.core import CORE_VERSION
from packages.tax.loader import (
    install_domain_companion_equalities, install_domain_companion_presence,
    install_domain_declaration_signal_contradictions, retired_sale_companions,
)
from packages.tax.sale_only_adoption import (
    RetiredSurface, current_retired_findings, retired_surface, sale_only_migration,
)
from tools import recorded_replay as replay
from tools.package_successor import load_corpus

CORE_ID = "tax.us.2025.package.core-calculations"
# The removed v109 and v110 pins both resolve to the one current core.
LEGACY_VERSION = CORE_VERSION
SALE_ONLY_VERSION = CORE_VERSION
COMPANIONS = retired_sale_companions(CORE_ID, SALE_ONLY_VERSION)
MIGRATION_PREFIX = "demo.sale-only-adoption"
MIGRATION_AT = "2026-11-29T00:00:00Z"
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


@cache
def migration_surface() -> RetiredSurface:
    return retired_surface((CORE_ID, SALE_ONLY_VERSION), members(LEGACY_VERSION), members(SALE_ONLY_VERSION))


@cache
def registry() -> Any:
    """The registry the live coordinator folds a workspace with."""
    schemas = DerivationSchemas()
    install_domain_companion_presence(schemas.registry)
    install_domain_companion_equalities(schemas.registry)
    install_domain_declaration_signal_contradictions(schemas.registry)
    return schemas.registry


def act_finding(act: Json) -> Json:
    payload = act["payload"]
    return payload.get("finding") or payload.get("member", {}).get("finding") or {}


def current_retired(acts: replay.Acts) -> list[Json]:
    """Current findings of a retired sale fact type, folded under the current core."""
    successor = companion_registry_for_package(registry(), (CORE_ID, SALE_ONLY_VERSION))
    return current_retired_findings(project(tuple(acts), successor), migration_surface().retired_facts)


def migrate_recorded_acts(acts: replay.Acts) -> replay.Acts:
    """The recorded list followed by the acts the product appends to adopt the current core.

    Nothing recorded is rewritten or dropped. The harness then appends the
    current package adoption, as ``adopt_sale_only_core`` does in one save.
    """
    appended = sale_only_migration(
        acts, package=(CORE_ID, SALE_ONLY_VERSION), predecessor=members(LEGACY_VERSION),
        successor=members(SALE_ONLY_VERSION), registry=registry(),
        actor=replay._get_harness().ccr.USER, at=MIGRATION_AT, act_prefix=MIGRATION_PREFIX,
    )
    return cast(replay.Acts, [*deepcopy(list(acts)), *appended])
