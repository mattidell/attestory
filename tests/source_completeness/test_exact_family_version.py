"""Exact source-family version authority on the current core.

A closure recorded for one family version must not authorize a different
version, and two mappings that name different versions of one family are
refused. The current tree has one version of each family (the covered
short-term wash-sale family is v2, admitted by its v3 mapping). Coexistence
of a removed v1 chain with that family is history.
"""

from __future__ import annotations

import copy
import unittest
from typing import Any

from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import marshal_closure_authority
from packages.derivation.source_authority import (
    SourceAuthorityError,
    resolve_closure_admissions,
)
from packages.kernel import findings
from packages.kernel.currency import compute_currency
from packages.tax.coverage import CLOSED, OPEN, coverage_report
from packages.tax.loader import load_closure_mappings, load_source_families, tax_registry
from tests import core_v1

FAMILY = "family.f1099b-covered-w-st.json"
MAPPING = "closure-mapping.f1099b-covered-w-st.json"
OTHER_FAMILY = "family.f1099b-covered-w-lt.json"
BUNDLE = "f1099b-covered-w-st.bundle.json"
SCOPE = {"tax-year": "2025", "subject": "demo.primary"}
UNADOPTED = "v9"


def _act(index: int, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "act.v1",
        "act_id": f"act-{index:04d}",
        "kind": kind,
        "actor": "user",
        "at": f"2026-10-18T20:{index % 60:02d}:00Z",
        "committed_against": index,
        "payload": payload,
    }


def _finding(finding_id: str, fact_id: str, value: Any) -> dict[str, Any]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }


class ExactFamilyVersionAuthorityTests(unittest.TestCase):
    registry: Any
    schemas: DerivationSchemas
    canon: Any
    families: Any
    mappings: Any
    family: dict[str, Any]
    mapping: dict[str, Any]
    family_id: str
    version: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = tax_registry()
        cls.schemas = DerivationSchemas()
        cls.canon = load_canon(cls.schemas)
        cls.families = load_source_families(cls.registry)
        cls.mappings = load_closure_mappings(cls.registry)
        cls.family = core_v1.load_content(FAMILY)
        cls.mapping = core_v1.load_content(MAPPING)
        cls.family_id = str(cls.family["id"])
        cls.version = str(cls.family["version"])

    def _bundle_act(self) -> dict[str, Any]:
        bundle = core_v1.load_content(BUNDLE)
        return _act(0, "bundle-adoption", {"bundle": bundle})

    def _genesis(self, index: int, version: str, horizon_id: str, scope: dict[str, str]) -> dict[str, Any]:
        return _act(index, "horizon-genesis", {
            "family": {"id": self.family_id, "version": version},
            "scope": scope,
            "horizon_id": horizon_id,
        })

    def _closure(self, index: int, horizon_id: str, finding_id: str) -> dict[str, Any]:
        return _act(index, "assertion", {
            "finding": _finding(
                finding_id,
                f"{self.family_id}.source-closure|family-horizon={horizon_id},tax-year=2025",
                True,
            )
        })

    def test_unadopted_version_does_not_authorize_the_current_mapping(self) -> None:
        """A horizon on a version the mapping does not adopt admits nothing.

        Another family's chain in another scope does not appear either.
        """
        other = core_v1.load_content(OTHER_FAMILY)
        acts = [
            self._bundle_act(),
            self._genesis(1, UNADOPTED, "demo.wst.unadopted.h0", SCOPE),
            self._closure(2, "demo.wst.unadopted.h0", "demo.closure.wst.unadopted"),
            _act(3, "horizon-genesis", {
                "family": {"id": other["id"], "version": other["version"]},
                "scope": {"tax-year": "2025", "subject": "demo.other"},
                "horizon_id": "demo.wlt.h0",
            }),
        ]
        state = findings.project(tuple(acts), self.registry)
        currency = compute_currency(state)
        records, current_horizons = marshal_closure_authority(state, currency, [self.mapping])
        self.assertEqual(current_horizons, {})
        admissions = resolve_closure_admissions(
            [self.mapping], [self.family], records, current_horizons
        )
        self.assertNotIn(self.family_id, admissions)

        adopted = [
            self._bundle_act(),
            self._genesis(1, self.version, "demo.wst.h0", SCOPE),
            self._closure(2, "demo.wst.h0", "demo.closure.wst"),
        ]
        state = findings.project(tuple(adopted), self.registry)
        currency = compute_currency(state)
        _records, horizons = marshal_closure_authority(state, currency, [self.mapping])
        self.assertEqual(horizons, {self.family_id: "demo.wst.h0"})

    def test_multiple_scopes_for_the_current_version_refuses(self) -> None:
        acts = [
            self._genesis(0, self.version, "demo.wst.h0.primary", SCOPE),
            self._genesis(
                1, self.version, "demo.wst.h0.secondary",
                {"tax-year": "2025", "subject": "demo.secondary"},
            ),
        ]
        state = findings.project(tuple(acts), self.registry)
        currency = compute_currency(state)
        with self.assertRaises(SourceAuthorityError) as ctx:
            marshal_closure_authority(state, currency, [self.mapping])
        self.assertIn("multiple scopes", str(ctx.exception))

    def test_malformed_mapping_versions_are_refused(self) -> None:
        """Two mappings that name different versions of one family are refused."""
        state = findings.project(tuple([self._bundle_act()]), self.registry)
        currency = compute_currency(state)
        other = copy.deepcopy(self.mapping)
        other["version"] = UNADOPTED
        other["family"] = {"id": self.family_id, "version": UNADOPTED}
        with self.assertRaises(SourceAuthorityError) as ctx:
            marshal_closure_authority(state, currency, [self.mapping, other])
        self.assertIn("ambiguous mapping versions", str(ctx.exception))

    def test_coverage_follows_the_current_version(self) -> None:
        """A closed horizon is closed; a member transition reopens it; re-attesting closes it."""
        families = {self.family_id: self.family}
        mappings = {self.mapping["id"]: self.mapping}
        horizon = "demo.wst.h0"
        acts = [
            self._bundle_act(),
            self._genesis(1, self.version, horizon, SCOPE),
            self._closure(2, horizon, "demo.closure.wst"),
        ]
        state = findings.project(tuple(acts), self.registry)
        currency = compute_currency(state)
        closed = coverage_report(state, currency, families, mappings)
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0].status, CLOSED)
        self.assertEqual(closed[0].current_horizon, horizon)

        value = {
            "covered_security": "yes",
            "basis_reported_to_irs": "yes",
            "box_1f_market_discount": "no",
            "ordinary_indicated": "no",
            "qof_indicated": "no",
            "taxpayer_side_adjustment": "no",
            "collectibles_or_special_rate": "no",
            "proceeds": 1000.0,
            "basis": 800.0,
            "long_term": "no",
            "box_1g_wash_sale_adjustment": "yes",
            "box_1g_wash_sale_disallowed_amount": 50.0,
        }
        successor = "demo.wst.h1"
        moved = list(acts) + [
            _act(3, "entity-introduced", {
                "entity": {"schema": "entity.v1", "id": "demo.broker", "kind": "tax.us.f1099b-broker", "label": "Broker"}
            }),
            _act(4, "entity-introduced", {
                "entity": {"schema": "entity.v1", "id": "demo.b-stmt", "kind": "tax.us.f1099b-statement", "label": "Statement"}
            }),
            _act(5, "entity-introduced", {
                "entity": {"schema": "entity.v1", "id": "demo.txn.1", "kind": "tax.us.f1099b-transaction", "label": "Txn 1"}
            }),
            _act(6, "member-transition", {
                "family": {"id": self.family_id, "version": self.version},
                "scope": SCOPE,
                "member": {
                    "action": "assert",
                    "finding": _finding(
                        "f.txn.1",
                        f"{self.family_id}-txn|broker=demo.broker,statement=demo.b-stmt,transaction=demo.txn.1,tax-year=2025",
                        value,
                    ),
                },
                "successor": {"id": successor, "predecessor": horizon},
            }),
        ]
        state = findings.project(tuple(moved), self.registry)
        currency = compute_currency(state)
        opened = coverage_report(state, currency, families, mappings)
        self.assertEqual(opened[0].status, OPEN)
        self.assertEqual(opened[0].current_horizon, successor)

        reclosed_acts = list(moved) + [self._closure(7, successor, "demo.closure.wst.h1")]
        state = findings.project(tuple(reclosed_acts), self.registry)
        currency = compute_currency(state)
        reclosed = coverage_report(state, currency, families, mappings)
        self.assertEqual(reclosed[0].status, CLOSED)
        self.assertEqual(reclosed[0].current_horizon, successor)


if __name__ == "__main__":
    unittest.main()
