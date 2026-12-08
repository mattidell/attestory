"""The adopted Form 1040 line 7b field and its producer on the current core."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import (
    ResolvedGraph,
    resolve_production_package,
)
from tests import core_v1
from tests.helpers.current_core_upgrade import finish
from tests.test_capital_gain_distributions_line7a_t2_coordinator import (
    C4,
    SCOPE,
    LINE7B_RULE,
    _cgd_t2_acts,
)
LINE7B_FIELD_ID = "tax.us.2025.form1040.line-7b"
LINE7B_SYMBOL = "tax.us.2025.form1040.line7b-schedule-d-not-required"
REPO = Path(__file__).resolve().parent.parent
USER = "demo.user.filer-1"


def _run_at_boundary(
    acts: list[dict[str, object]],
    *,
    run_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=REPO,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope=SCOPE,
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert result.refusal is None, result.refusal
        assert result.output_path is not None and result.presentation_path is not None
        return (
            json.loads(result.output_path.read_text("utf-8")),
            json.loads(result.presentation_path.read_text("utf-8")),
        )


def _row(report: dict[str, Any]) -> dict[str, Any]:
    return next(
        row for row in report["dispositions"] if row["artifact_id"] == LINE7B_RULE
    )


class ResolvedGraphAndDispositions(unittest.TestCase):
    def test_core_resolves_exactly_one_line7b_field(self) -> None:
        acts = _cgd_t2_acts()
        resolved = resolve_production_package(
            acts,
            run_scope=SCOPE,
            scope_user=USER,
            workspace_revision=len(acts),
            surface=core_v1.SURFACE,
        )
        self.assertIsInstance(resolved, ResolvedGraph)
        assert isinstance(resolved, ResolvedGraph)
        self.assertEqual(resolved.package["version"], core_v1.PACKAGE_VERSION)
        fields = [
            member
            for member in resolved.resolved_members
            if member["id"] == LINE7B_FIELD_ID
        ]
        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0]["version"], core_v1.member_version(LINE7B_FIELD_ID))
        rule = next(
            member
            for member in resolved.resolved_members
            if member["id"] == LINE7B_RULE
        )
        self.assertEqual(fields[0]["binds_symbol"], rule["publishes"])
        self.assertEqual(rule["publishes"], LINE7B_SYMBOL)

    def test_live_run_exposes_line7b_dispositions(self) -> None:
        cases: tuple[tuple[str, dict[str, str | None], str], ...] = (
            (
                "eligible",
                {"C1": "yes", "C2": "yes", "C3": "yes", "C4": "yes"},
                "published",
            ),
            (
                "missing-authority",
                {"C1": "yes", "C2": "yes", "C3": "yes", "C4": None},
                "blocked",
            ),
            (
                "conclusion-yes",
                {"C1": "yes", "C2": "yes", "C3": "yes", "C4": "no"},
                "inapplicable",
            ),
        )
        for name, components, expected in cases:
            with self.subTest(name=name):
                run_id = f"demo.cgd.line7b-prerequisite.{name}"
                acts = cast(list[dict[str, object]], finish(
                    _cgd_t2_acts(components=components), note=run_id, actor=USER, withhold=(C4,),
                ))
                report, model = _run_at_boundary(acts, run_id=run_id)
                row = _row(report)
                self.assertEqual(row["disposition"], expected)
                if expected != "published":
                    self.assertNotIn("value", row)
                fields = [
                    section["field"]
                    for section in model["sections"]
                    if section["field"]["id"] == LINE7B_FIELD_ID
                ]
                self.assertEqual(
                    [(field["version"], field["binds_symbol"]) for field in fields],
                    [(core_v1.member_version(LINE7B_FIELD_ID), LINE7B_SYMBOL)],
                )
                self.assertEqual(
                    fields[0]["dispositions"]["published_value"]["render"],
                    "checked",
                )



if __name__ == "__main__":
    unittest.main()
