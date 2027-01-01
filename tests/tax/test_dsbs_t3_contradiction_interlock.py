"""A declaration and an amount that contradicts it are never both current.

The pair is a demo answer, "no tax-exempt interest on any Form 1099-INT", and an
amount in box 8 of one. The tax content declares no such pair now. Whichever comes second is refused, in one batch or two.
"""

from __future__ import annotations

import unittest
from typing import Any

from packages.kernel.contribution import ContributionError, apply_contribution_batch
from packages.kernel.findings import FindingModelError, project
from packages.tax.loader import tax_registry
from tests import core_v1

NONE_EXEMPT = "demo.dsbs.t3.no-tax-exempt-interest"
BOX8 = "tax.us.2025.f1099int.box8-tax-exempt-interest"
PAYER = "demo.dsbs.t3.payer.alpha"
STATEMENT = "demo.dsbs.t3.stmt.alpha-1"
DECLARATION_FACT_ID = f"{NONE_EXEMPT}|tax-year=2025"
BOX8_FACT_ID = f"{BOX8}|payer={PAYER},statement={STATEMENT},tax-year=2025"
FAMILY_B8 = {"id": "tax.us.2025.f1099int.b8", "version": "v1"}
SCOPE = {"tax-year": "2025"}
H0 = "demo.dsbs.t3.box8.h0"
H1 = "demo.dsbs.t3.box8.h1"


def _act(index: int, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.dsbs.t3.act.{index:03d}",
        "kind": kind,
        "actor": "demo.dsbs.t3.user",
        "at": f"2026-07-20T00:00:{index:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _finding(finding_id: str, fact_id: str, value: Any, **extra: Any) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }
    finding.update(extra)
    return finding


def _declaration_act(index: int, finding_id: str, value: str, **extra: Any) -> dict[str, Any]:
    return _act(index, "assertion", {"finding": _finding(finding_id, DECLARATION_FACT_ID, value, **extra)})


def _box8_member_act(index: int, finding_id: str, amount: float, *, predecessor: str, successor: str, **extra: Any) -> dict[str, Any]:
    finding = _finding(finding_id, BOX8_FACT_ID, amount, **extra)
    return _act(index, "member-transition", {
        "family": FAMILY_B8,
        "scope": SCOPE,
        "member": {"action": "assert", "finding": finding},
        "successor": {"id": successor, "predecessor": predecessor},
    })


class InterlockFixture(unittest.TestCase):
    """Base acts: both vocabularies, the family horizon, and a statement."""

    def setUp(self) -> None:
        self.registry = tax_registry()
        self.registry.declaration_signal_contradictions.append({
            "declaration_fact_type": NONE_EXEMPT, "declaration_value": "yes", "signal_fact_type": BOX8})
        declaration_bundle = {
            "schema": "bundle.v1", "id": "demo.dsbs.t3.vocabulary", "version": "v1", "label": "Demo answer",
            "fact_types": [{
                "schema": "fact-type.v1", "id": NONE_EXEMPT, "version": "v1", "title": "No tax-exempt interest",
                "nature": "determinable", "identity_keys": [{"kind": "literal", "name": "tax-year", "values": ["2025"]}],
                "value_schema": {"enum": ["yes", "no"]}, "supersession": {"policy": "free"}}]}
        box8_bundle = core_v1.load_content("f1099int-box8.bundle.json")
        self.base: tuple[dict[str, Any], ...] = (
            _act(0, "bundle-adoption", {"bundle": declaration_bundle}),
            _act(1, "bundle-adoption", {"bundle": box8_bundle}),
            _act(2, "entity-introduced", {"entity": {
                "schema": "entity.v1", "id": PAYER, "kind": "tax.us.interest-payer", "label": "Demo payer",
            }}),
            _act(3, "entity-introduced", {"entity": {
                "schema": "entity.v1", "id": STATEMENT, "kind": "tax.us.1099int-statement", "label": "Demo statement",
            }}),
            _act(4, "horizon-genesis", {
                "family": FAMILY_B8,
                "scope": SCOPE,
                "horizon_id": H0,
            }),
            _act(5, "entity-introduced", {"entity": {
                "schema": "entity.v1", "id": "demo.dsbs.t3.payer.other", "kind": "tax.us.interest-payer", "label": "Demo other payer",
            }}),
        )
        # family citizen is loaded via tax_registry family_member_predicates
        project(self.base, self.registry)


class DeclarationFirstOrder(InterlockFixture):
    def test_signal_contribution_after_a_current_yes_declaration_rejects(self) -> None:
        decl = _declaration_act(6, "demo.dsbs.t3.finding.decl", "yes")
        state_after_decl = project((*self.base, decl), self.registry)
        self.assertIn("demo.dsbs.t3.finding.decl", state_after_decl.findings)

        signal = _box8_member_act(7, "demo.dsbs.t3.finding.box8", 125.5, predecessor=H0, successor=H1)
        with self.assertRaisesRegex(FindingModelError, "contradiction"):
            project((*self.base, decl, signal), self.registry)

    def test_a_declared_no_never_contradicts_the_signal(self) -> None:
        decl = _declaration_act(6, "demo.dsbs.t3.finding.decl", "no")
        signal = _box8_member_act(7, "demo.dsbs.t3.finding.box8", 125.5, predecessor=H0, successor=H1)
        state = project((*self.base, decl, signal), self.registry)
        self.assertIn("demo.dsbs.t3.finding.decl", state.findings)
        self.assertIn("demo.dsbs.t3.finding.box8", state.findings)


class SignalFirstOrder(InterlockFixture):
    def test_declaration_contribution_after_a_current_signal_rejects(self) -> None:
        signal = _box8_member_act(6, "demo.dsbs.t3.finding.box8", 125.5, predecessor=H0, successor=H1)
        state_after_signal = project((*self.base, signal), self.registry)
        self.assertIn("demo.dsbs.t3.finding.box8", state_after_signal.findings)

        decl = _declaration_act(7, "demo.dsbs.t3.finding.decl", "yes")
        with self.assertRaisesRegex(FindingModelError, "contradiction"):
            project((*self.base, signal, decl), self.registry)


class ViolatingPairNeverRecorded(InterlockFixture):
    def test_the_rejecting_runs_second_finding_never_lands_in_a_fresh_projection(self) -> None:
        decl = _declaration_act(6, "demo.dsbs.t3.finding.decl", "yes")
        signal = _box8_member_act(7, "demo.dsbs.t3.finding.box8", 125.5, predecessor=H0, successor=H1)
        with self.assertRaises(FindingModelError):
            project((*self.base, decl, signal), self.registry)
        clean = project((*self.base, decl), self.registry)
        self.assertNotIn("demo.dsbs.t3.finding.box8", clean.findings)


class SameBatchOrdering(InterlockFixture):
    def _batch_state(self) -> Any:
        evidence_act = _act(6, "evidence-submitted", {"evidence": {
            "schema": "evidence.v1", "id": "demo.dsbs.t3.evidence", "kind": "demo.statement",
            "label": "Demo interlock evidence", "content": {"synthetic": True},
        }})
        return project((*self.base, evidence_act), self.registry)

    def _contribution_act(self, index: int, contribution_id: str) -> dict[str, Any]:
        return _act(index, "contribution", {"contribution": {
            "schema": "contribution.v1", "id": contribution_id,
            "evidence_id": "demo.dsbs.t3.evidence", "content": {"mode": "manual-entry", "synthetic": True},
        }})

    def _box8_batch_signal(
        self, index: int, finding_id: str, amount: float, *, contribution_id: str
    ) -> dict[str, Any]:
        return _box8_member_act(
            index,
            finding_id,
            amount,
            predecessor=H0,
            successor=H1,
            contribution_id=contribution_id,
            evidence_ids=["demo.dsbs.t3.evidence"],
        )

    def test_declaration_then_signal_in_one_batch_fails_closed(self) -> None:
        state = self._batch_state()
        contribution_id = "demo.dsbs.t3.contribution"
        contribution_act = self._contribution_act(7, contribution_id)
        decl = _declaration_act(
            8, "f.decl", "yes", contribution_id=contribution_id, evidence_ids=["demo.dsbs.t3.evidence"]
        )
        signal = self._box8_batch_signal(9, "f.box8", 125.5, contribution_id=contribution_id)
        with self.assertRaisesRegex(ContributionError, "contradiction"):
            apply_contribution_batch(
                state, contribution_act=contribution_act, successor_acts=[decl, signal],
                registry=self.registry, record_id="demo.dsbs.t3.record",
            )

    def test_signal_then_declaration_in_one_batch_fails_closed(self) -> None:
        state = self._batch_state()
        contribution_id = "demo.dsbs.t3.contribution"
        contribution_act = self._contribution_act(7, contribution_id)
        signal = self._box8_batch_signal(8, "f.box8", 125.5, contribution_id=contribution_id)
        decl = _declaration_act(
            9, "f.decl", "yes", contribution_id=contribution_id, evidence_ids=["demo.dsbs.t3.evidence"]
        )
        with self.assertRaisesRegex(ContributionError, "contradiction"):
            apply_contribution_batch(
                state, contribution_act=contribution_act, successor_acts=[signal, decl],
                registry=self.registry, record_id="demo.dsbs.t3.record",
            )

    def test_conforming_pair_in_one_batch_completes(self) -> None:
        state = self._batch_state()
        contribution_id = "demo.dsbs.t3.contribution"
        contribution_act = self._contribution_act(7, contribution_id)
        decl = _declaration_act(
            8, "f.decl", "no", contribution_id=contribution_id, evidence_ids=["demo.dsbs.t3.evidence"]
        )
        signal = self._box8_batch_signal(9, "f.box8", 125.5, contribution_id=contribution_id)
        result = apply_contribution_batch(
            state, contribution_act=contribution_act, successor_acts=[decl, signal],
            registry=self.registry, record_id="demo.dsbs.t3.record",
        )
        self.assertEqual(result.terminal_record["phase"], "completed")
        self.assertIn("f.decl", result.state.findings)
        self.assertIn("f.box8", result.state.findings)


if __name__ == "__main__":
    unittest.main()
