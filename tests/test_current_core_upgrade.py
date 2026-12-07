"""Unit tests for ``tests.helpers.current_core_upgrade``.

Guards the two invariants that prevent the upgrade helper from silently masking
test assertions:

1. ``withhold`` applies before copying baseline family members and
   horizon-keyed closures (so omitting W-2 wages and/or its closure actually
   leaves them absent).
2. ``complete=False`` does not inject unrequested bundles (and even when
   injecting bundles, fact types already declared by an adopted bundle do not
   pull in a second bundle such as the Form 1098 successor bundle).

Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import unittest

from tests import core_v1
from tests.helpers import current_core_upgrade as u


def _finding_fact_ids(acts: list[dict[str, object]]) -> list[str]:
    out: list[str] = []
    for act in acts:
        payload = act.get("payload")
        if not isinstance(payload, dict):
            continue
        finding = u._finding(payload)
        if finding is not None:
            out.append(str(finding["fact_id"]))
    return out


def _adopted_bundle_ids(acts: list[dict[str, object]]) -> list[str]:
    out: list[str] = []
    for act in acts:
        if act.get("kind") != "bundle-adoption":
            continue
        payload = act.get("payload")
        if isinstance(payload, dict) and isinstance(payload.get("bundle"), dict):
            out.append(str(payload["bundle"]["id"]))
    return out


class CurrentCoreUpgradeTests(unittest.TestCase):
    def test_withhold_omits_baseline_w2_wages_and_closure(self) -> None:
        minimal = [
            {
                "schema": "act.v1",
                "act_id": "demo.upgrade.test.fs",
                "kind": "assertion",
                "actor": "demo.user",
                "at": "2026-01-01T00:00:00Z",
                "committed_against": 0,
                "payload": {
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.upgrade.test.fs.f",
                        "fact_id": "tax.us.2025.filing-status|tax-year=2025",
                        "value": "single",
                        "basis": "attested",
                        "evidence_ids": [],
                    }
                },
            }
        ]
        upgraded = u.upgrade(
            minimal,
            withhold=(
                "tax.us.2025.w2.box1-wages",
                "tax.us.2025.w2.source-closure",
            ),
        )
        fact_ids = _finding_fact_ids(upgraded)
        self.assertFalse(
            any(fid.startswith("tax.us.2025.w2.box1-wages|") for fid in fact_ids),
            fact_ids,
        )
        self.assertFalse(
            any(fid.startswith("tax.us.2025.w2.source-closure|") for fid in fact_ids),
            fact_ids,
        )

    def test_withhold_omits_only_closure_when_closure_named(self) -> None:
        minimal = [
            {
                "schema": "act.v1",
                "act_id": "demo.upgrade.test.fs",
                "kind": "assertion",
                "actor": "demo.user",
                "at": "2026-01-01T00:00:00Z",
                "committed_against": 0,
                "payload": {
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.upgrade.test.fs.f",
                        "fact_id": "tax.us.2025.filing-status|tax-year=2025",
                        "value": "single",
                        "basis": "attested",
                        "evidence_ids": [],
                    }
                },
            }
        ]
        upgraded = u.upgrade(minimal, withhold=("tax.us.2025.w2.source-closure",))
        fact_ids = _finding_fact_ids(upgraded)
        self.assertTrue(
            any(fid.startswith("tax.us.2025.w2.box1-wages|") for fid in fact_ids),
            fact_ids,
        )
        self.assertFalse(
            any(fid.startswith("tax.us.2025.w2.source-closure|") for fid in fact_ids),
            fact_ids,
        )

    def test_complete_false_does_not_inject_extra_bundles(self) -> None:
        f1098_bundle = core_v1.load_content("f1098.bundle.json")
        acts = [
            {
                "schema": "act.v1",
                "act_id": "demo.upgrade.test.b",
                "kind": "bundle-adoption",
                "actor": "demo.user",
                "at": "2026-01-01T00:00:00Z",
                "committed_against": 0,
                "payload": {"bundle": f1098_bundle},
            },
            {
                "schema": "act.v1",
                "act_id": "demo.upgrade.test.b9",
                "kind": "assertion",
                "actor": "demo.user",
                "at": "2026-01-01T00:00:00Z",
                "committed_against": 1,
                "payload": {
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.upgrade.test.b9.f",
                        "fact_id": "tax.us.2025.f1098.box9-property-count|lender=demo.l,statement=demo.s,tax-year=2025",
                        "value": 1,
                        "basis": "attested",
                        "evidence_ids": [],
                    }
                },
            },
        ]
        upgraded = u.upgrade(acts, complete=False)
        self.assertEqual(_adopted_bundle_ids(upgraded), [str(f1098_bundle["id"])])

        # Even with inject_bundles=True, box 9 is already declared by the
        # adopted bundle so no competing Form 1098 bundle is injected.
        upgraded_inject = u.upgrade(acts, complete=False, inject_bundles=True)
        self.assertEqual(_adopted_bundle_ids(upgraded_inject), [str(f1098_bundle["id"])])


if __name__ == "__main__":
    unittest.main()
