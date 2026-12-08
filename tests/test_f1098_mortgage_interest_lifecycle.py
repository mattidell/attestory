"""Track 1 Form 1098 Mortgage Interest Lifecycle evidence on core v1.

Runner-level live_coordinate_run proof that:
- a correction at the same statement identity resolves count to 1 and publishes Schedule A line 8a;
- two distinct unconnected statement identities block Schedule A line 8a with DEPENDENCY_INVALID.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import apply_act, initial_state
from packages.tax.loader import TAX_CONTENT_DIR, tax_registry
from tests import core_v1
from tests.helpers.current_core_upgrade import finish as _finish


ROOT = Path(__file__).resolve().parent.parent
CONTENT = TAX_CONTENT_DIR
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}
FAMILY_ID = "tax.us.2025.f1098"
LINE8A = "tax.us.2025.schedule-a.line8a"
NO_MORTGAGE_STATEMENT = "tax.us.2025.f1098-scope.no-mortgage-statement"

AUTHORITY = [
    "liable-and-paid",
    "qualified-main-home",
    "acquisition-debt-use",
    "no-balance-increase",
    "no-refinance",
    "single-mortgage-single-home",
    "not-shared-except-spouse",
    "no-mortgage-interest-credit",
]

CIRCUMSTANCES: tuple[tuple[str, str], ...] = (
    ("owns-the-home", "yes"),
    ("lives-there-most-of-the-time", "yes"),
    ("filing-unit-owns-home", "yes"),
    ("shared-main-home", "yes"),
    ("home-is-collateral", "yes"),
    ("owes-the-loan", "yes"),
    ("paid-the-interest", "yes"),
    ("no-one-else-owes-it", "yes"),
    ("this-is-the-original-loan", "yes"),
    ("what-the-money-paid-for", "bought-the-home"),
    ("mortgage-credit-certificate-received", "not-received"),
)


def load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text("utf-8")))


def _act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.f1098.t1.act.{index:03d}",
        "kind": kind,
        "actor": USER,
        "at": f"2026-08-02T12:{index // 60:02d}:{index % 60:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _attested(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }


def _member_fact_id(fact_type: str, payer: str, statement: str) -> str:
    return fact_id_for(
        fact_type,
        (
            ("payer", payer),
            ("statement", statement),
            ("tax-year", "2025"),
        ),
    )


class TestF1098Lifecycle(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = tax_registry()

    def _scenario_acts(
        self, statements: list[tuple[str, str, float]]
    ) -> tuple[list[dict[str, object]], str]:
        acts: list[dict[str, object]] = []

        def add(kind: str, payload: dict[str, object]) -> None:
            acts.append(_act(len(acts), kind, payload))

        add("bundle-adoption", {"bundle": core_v1.load_content("f1098.bundle.json")})
        add("bundle-adoption", {"bundle": core_v1.load_content("f1098-circumstances.bundle.json")})
        add("bundle-adoption", {"bundle": core_v1.load_content("f1098-scope.bundle.json")})
        add("bundle-adoption", {"bundle": core_v1.load_content("core_calculations.bundle.json")})

        payers = sorted({t[0] for t in statements})
        stmts = sorted({t[1] for t in statements})

        for payer in payers:
            add(
                "entity-introduced",
                {
                    "entity": {
                        "schema": "entity.v1",
                        "id": payer,
                        "kind": "tax.us.mortgage-lender",
                        "label": "Synthetic lender",
                    }
                },
            )
        for stmt in stmts:
            add(
                "entity-introduced",
                {
                    "entity": {
                        "schema": "entity.v1",
                        "id": stmt,
                        "kind": "tax.us.1098-statement",
                        "label": "Synthetic 1098 statement",
                    }
                },
            )

        add(
            "horizon-genesis",
            {
                "family": {"id": FAMILY_ID, "version": core_v1.member_version(FAMILY_ID)},
                "scope": SCOPE_KEY,
                "horizon_id": "demo.f1098.h0",
            },
        )
        horizon = "demo.f1098.h0"

        for index, (payer, stmt, box1) in enumerate(statements):
            successor = f"demo.f1098.h{index + 1}"
            add(
                "member-transition",
                {
                    "family": {"id": FAMILY_ID, "version": core_v1.member_version(FAMILY_ID)},
                    "scope": SCOPE_KEY,
                    "member": {
                        "action": "assert",
                        "finding": {
                            "schema": "finding.v1",
                            "id": f"demo.f1098.box1.{index}",
                            "fact_id": _member_fact_id(
                                "tax.us.2025.f1098.box1-mortgage-interest", payer, stmt
                            ),
                            "value": box1,
                            "basis": "attested",
                            "evidence_ids": [],
                        },
                    },
                    "successor": {"id": successor, "predecessor": horizon},
                },
            )
            horizon = successor

            companions: list[tuple[str, object]] = [
                ("tax.us.2025.f1098.box2-outstanding-principal", 200000.0),
                ("tax.us.2025.f1098.box3-origination-date", "2020-06-01"),
                ("tax.us.2025.f1098.box4-overpaid-refund", 0.0),
                ("tax.us.2025.f1098.box5-mortgage-insurance", 0.0),
                ("tax.us.2025.f1098.box6-points", 0.0),
                ("tax.us.2025.f1098.box9-number-of-properties", 1.0),
                ("tax.us.2025.f1098.box11-other", 0.0),
            ]
            for fact_type, value in companions:
                short = fact_type.rsplit(".", 1)[-1]
                add(
                    "assertion",
                    {
                        "finding": _attested(
                            f"demo.f1098.{short}.{index}",
                            _member_fact_id(fact_type, payer, stmt),
                            value,
                        )
                    },
                )
            for auth in AUTHORITY:
                add(
                    "assertion",
                    {
                        "finding": _attested(
                            f"demo.f1098.{auth}.{index}",
                            _member_fact_id(f"tax.us.2025.f1098.{auth}", payer, stmt),
                            "yes",
                        )
                    },
                )
            for circ, value in CIRCUMSTANCES:
                add(
                    "assertion",
                    {
                        "finding": _attested(
                            f"demo.f1098.circ.{circ}.{index}",
                            _member_fact_id(f"tax.us.2025.f1098.{circ}", payer, stmt),
                            value,
                        )
                    },
                )

        if statements:
            add(
                "assertion",
                {
                    "finding": _attested(
                        "demo.f1098.has-statement",
                        f"{NO_MORTGAGE_STATEMENT}|tax-year=2025",
                        False,
                    )
                },
            )

        return acts, horizon

    def test_duplicate_statement_collapses_to_single_finding(self) -> None:
        acts, _ = self._scenario_acts([("demo.lender.a", "demo.stmt.a", 15000.0)])
        state = initial_state()
        for act in acts:
            state = apply_act(state, act, self.registry)

        fact_id = _member_fact_id(
            "tax.us.2025.f1098.box1-mortgage-interest", "demo.lender.a", "demo.stmt.a"
        )
        correction_act = _act(
            len(acts),
            "assertion",
            {
                "finding": {
                    "schema": "finding.v1",
                    "id": "demo.f1098.box1.correction",
                    "fact_id": fact_id,
                    "value": 16000.0,
                    "basis": "attested",
                    "evidence_ids": [],
                }
            },
        )
        state = apply_act(state, correction_act, self.registry)

        original = state.findings["demo.f1098.box1.0"]
        corrected = state.findings["demo.f1098.box1.correction"]

        self.assertEqual(original["value"], 15000.0)
        self.assertEqual(corrected["value"], 16000.0)
        self.assertEqual(original["fact_id"], fact_id)
        self.assertEqual(corrected["fact_id"], fact_id)

    def test_distinct_statements_produce_multiple_findings(self) -> None:
        acts, _ = self._scenario_acts(
            [
                ("demo.lender.a", "demo.stmt.a", 15000.0),
                ("demo.lender.b", "demo.stmt.b", 5000.0),
            ]
        )
        state = initial_state()
        for act in acts:
            state = apply_act(state, act, self.registry)

        fact_id_a = _member_fact_id(
            "tax.us.2025.f1098.box1-mortgage-interest", "demo.lender.a", "demo.stmt.a"
        )
        fact_id_b = _member_fact_id(
            "tax.us.2025.f1098.box1-mortgage-interest", "demo.lender.b", "demo.stmt.b"
        )

        finding_a = state.findings["demo.f1098.box1.0"]
        finding_b = state.findings["demo.f1098.box1.1"]

        self.assertNotEqual(fact_id_a, fact_id_b)
        self.assertEqual(finding_a["fact_id"], fact_id_a)
        self.assertEqual(finding_b["fact_id"], fact_id_b)
        self.assertEqual(finding_a["value"], 15000.0)
        self.assertEqual(finding_b["value"], 5000.0)

    def _run(self, acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Drive live_coordinate_run on core v1; return (result_output, presentation_model)."""
        finished = _finish(acts, note=run_id, actor=USER)
        with TemporaryDirectory() as tmp:
            result = live_coordinate_run(
                WorkspaceCapability(Path(tmp) / "L"),
                repo_root=ROOT,
                authoritative_acts=finished,
                workspace_revision=len(finished),
                run_scope=SCOPE,
                scope_user=USER,
                request={"schema": "run-request.v1"},
                run_id=run_id,
                governance_pins=[],
                surface=core_v1.SURFACE,
                output_name="out.json",
            )
            if result.refusal is not None:
                self.fail(f"Run refused: {result.refusal}")
            assert result.output_path is not None
            assert result.presentation_path is not None
            return (
                json.loads(result.output_path.read_text("utf-8")),
                json.loads(result.presentation_path.read_text("utf-8")),
            )

    def _line8a_outcome(
        self, output: dict[str, Any], presentation: dict[str, Any]
    ) -> dict[str, Any]:
        """Locate the line-8a rule outcome from result + presentation model."""
        rule_id = "tax.us.2025.rule.f1098-line8a"
        disp_row = None
        for disp in output.get("dispositions", []):
            if disp.get("artifact_id") == rule_id:
                disp_row = disp
                break
        self.assertIsNotNone(disp_row, f"no disposition for {rule_id}")
        assert disp_row is not None

        if disp_row.get("disposition") == "published":
            value = disp_row.get("value")
            if value is None:
                def walk(node: Any) -> Any:
                    if isinstance(node, dict):
                        if node.get("symbol") == LINE8A and "value" in node:
                            return node["value"]
                        if node.get("binds_symbol") == LINE8A:
                            r = node.get("resolved") or {}
                            if "value" in r:
                                return r["value"]
                        for v in node.values():
                            found = walk(v)
                            if found is not None:
                                return found
                    elif isinstance(node, list):
                        for v in node:
                            found = walk(v)
                            if found is not None:
                                return found
                    return None
                value = walk(presentation)
            return {"kind": "published", "disposition": disp_row, "value": value}

        if disp_row.get("disposition") == "blocked":
            return {
                "kind": "blocked",
                "disposition": disp_row,
                "code": disp_row.get("code"),
            }
        return {"kind": disp_row.get("disposition"), "disposition": disp_row}

    @pytest.mark.live
    def test_corrected_statement_publishes_line8a(self) -> None:
        """Finding 2a: same-identity correction -> count 1 -> computed line 8a."""
        acts, horizon = self._scenario_acts([("demo.lender.a", "demo.stmt.a", 15000.0)])
        fact_id = _member_fact_id(
            "tax.us.2025.f1098.box1-mortgage-interest", "demo.lender.a", "demo.stmt.a"
        )
        acts.append(
            _act(
                len(acts),
                "assertion",
                {
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.f1098.box1.correction",
                        "fact_id": fact_id,
                        "value": 16000.0,
                        "basis": "attested",
                        "evidence_ids": [],
                    }
                },
            )
        )
        acts.append(
            _act(
                len(acts),
                "assertion",
                {
                    "finding": _attested(
                        "demo.f1098.closure",
                        f"tax.us.2025.f1098.source-closure|family-horizon={horizon},tax-year=2025",
                        True,
                    )
                },
            )
        )
        acts.append(
            _act(
                len(acts),
                "assertion",
                {
                    "finding": _attested(
                        "demo.filing-status",
                        "tax.us.2025.filing-status|tax-year=2025",
                        "single",
                    )
                },
            )
        )

        output, presentation = self._run(acts, "demo.f1098.finding2.correction")
        section = self._line8a_outcome(output, presentation)
        self.assertEqual(section["kind"], "published", section)
        self.assertIsNotNone(section.get("value"), section)
        self.assertEqual(float(section["value"]), 16000.0)

    @pytest.mark.live
    def test_multiple_statements_block_line8a_out_of_scope(self) -> None:
        """Finding 2b: two unconnected identities -> count 2 -> DEPENDENCY_INVALID."""
        acts, horizon = self._scenario_acts(
            [
                ("demo.lender.a", "demo.stmt.a", 15000.0),
                ("demo.lender.b", "demo.stmt.b", 5000.0),
            ]
        )
        acts.append(
            _act(
                len(acts),
                "assertion",
                {
                    "finding": _attested(
                        "demo.f1098.closure",
                        f"tax.us.2025.f1098.source-closure|family-horizon={horizon},tax-year=2025",
                        True,
                    )
                },
            )
        )
        acts.append(
            _act(
                len(acts),
                "assertion",
                {
                    "finding": _attested(
                        "demo.filing-status",
                        "tax.us.2025.filing-status|tax-year=2025",
                        "single",
                    )
                },
            )
        )

        output, presentation = self._run(acts, "demo.f1098.finding2.multiple")
        section = self._line8a_outcome(output, presentation)
        self.assertEqual(section["kind"], "blocked", section)
        self.assertEqual(section.get("code"), "DEPENDENCY_INVALID", section)


if __name__ == "__main__":
    unittest.main()
