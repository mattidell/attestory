"""Live witnesses for Stage 2B-4e: capital gains on standing defaults.

Input paths: the posture recorder and plain-answer recorder through ActLog for a
box 2a only return, and a recorded covered sale through the live coordinator.
Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.helpers.current_core_upgrade import finish
from tests.test_capital_gain_distributions_line7a_t2_coordinator import C1, C2, C3, C4, SCOPE, USER, _cgd_t2_acts, _run
from tools import recorded_replay as rr

pytestmark = pytest.mark.live

P = "tax.us.2025."
ASKED = (C1, C2, C3, C4)
POSTURE = P + "posture.ordinary-defaults"


def _with_posture(acts: list[dict[str, object]], *, completeness: bool = False) -> list[dict[str, object]]:
    bundle = core_v1.load_content("workspace-posture.bundle.json")
    out = list(acts)
    names = [POSTURE, *([P + "posture.source-completeness"] if completeness else [])]
    for kind, payload in (
        ("bundle-adoption", {"bundle": bundle}),
        *(("assertion", {"finding": {
            "schema": "finding.v1", "id": f"demo.cg.{name}", "fact_id": f"{name}|tax-year=2025",
            "value": {"default": "on", "overrides": []}, "basis": "attested", "evidence_ids": [],
        }}) for name in names),
    ):
        out.append({
            "schema": "act.v1", "act_id": f"demo.cg.act.{len(out)}", "kind": kind, "actor": "demo.user.filer-1",
            "at": "2026-01-01T00:00:00Z", "committed_against": len(out), "payload": payload,
        })
    return out


def _asked(report: dict[str, Any]) -> set[str]:
    return {name for row in report["dispositions"] if row["disposition"] == "blocked"
            for name in row.get("missing", [])}


def _none_answered(**extra: Any) -> list[dict[str, object]]:
    return _cgd_t2_acts(components={"C1": None, "C2": None, "C3": None, "C4": None}, **extra)


def test_box2a_only_return_takes_line7a_without_an_exception1_question(tmp_path: Path) -> None:
    report = _run(_with_posture(_none_answered()), "demo.cg.box2a", tmp_path)
    rows = {row["artifact_id"]: row for row in report["dispositions"]}
    assert rows[P + "rule.form1040-line7a"]["disposition"] == "published"
    assert rows[P + "rule.schedule-d-required.conclusion"]["disposition"] == "published"
    assert _asked(report).isdisjoint(ASKED)


def test_the_same_return_without_defaults_asks_whether_anything_was_sold_first(tmp_path: Path) -> None:
    report = _run(_none_answered(), "demo.cg.box2a-off", tmp_path)
    assert _asked(report) & set(ASKED) == {C1}


def test_with_nothing_sold_box2a_still_asks_the_question_about_it(tmp_path: Path) -> None:
    """Selling nothing covers a loss (C2), and having no opportunity fund covers a gain put off (C3)."""
    report = _run(_cgd_t2_acts(components={"C1": "yes", "C2": None, "C3": None, "C4": None}), "demo.cg.box2a-c1", tmp_path)
    assert _asked(report) & set(ASKED) == {C4}


def _covered_sale(root: Path) -> dict[str, Any]:
    h = rr._get_harness()
    core = rr.resolve_core(core_v1.PACKAGE_VERSION)
    acts = h.sale(h.opened(), "covered", "st", proceeds=5000, basis=4000, tag="cg.live")
    answers = h.honest({"covered"})
    answers = {name: value for name, value in answers.items() if value is not None and name != "box7"}
    acts = h.renumber(h.answer(acts, **answers))
    withheld = (
        *ASKED, P + "f1099b.statement-box7-loss-not-allowed", P + "f1099b.no-sale-box4-present",
        P + "f1099b.noncovered-sold.source-closure", P + "f8949.no1099b-sold.source-closure",
        P + "f1099b.code-b-sold.source-closure",
        *(P + "schedule-d-boundary." + name for name in (
            "no-form8949-sources", "no-inbound-capital-loss-carryovers", "no-other-schedule-d-sources",
            "no-lines-18-19-sources", "no-1099da-or-qof",
        )),
    )
    with h.loader_entries(core):
        finished = h._handover(h._finish(
            acts, package_path=core.package_path, package_version=core.version, release_path=core.release_path,
            release_version=core.release_version, note="demo.cg.covered", withhold=withheld,
        ), surface=core.surface(), reconfirm=True)
        for fact in withheld:
            finished = h.strip(finished, fact)
        finished = _with_posture(cast(list[dict[str, object]], h.renumber(finished)), completeness=True)
        outcome = live_coordinate_run(
            WorkspaceCapability(root / "L"), repo_root=core_v1.ROOT, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope=SCOPE, scope_user=h.ccr.USER,
            request={"schema": "run-request.v1"}, run_id="demo.cg.covered", governance_pins=[],
            surface=core.surface(), output_name="out.json",
        )
    assert outcome.refusal is None and outcome.output_path is not None
    return cast(dict[str, Any], json.loads(outcome.output_path.read_text()))


def test_covered_sale_reaches_schedule_d_on_assumptions(tmp_path: Path) -> None:
    report = _covered_sale(tmp_path)
    rows = {row["artifact_id"]: row for row in report["dispositions"]}
    for rule in ("schedule-d-line1a-gain", "schedule-d-line16", "form1040-line7a", "form1040-line16"):
        assert rows[f"{P}rule.{rule}"]["disposition"] == "published", rule
    # A blank box 4 is assumed to mean nothing was withheld.
    assert _asked(report).isdisjoint({
        *ASKED, P + "f1099b.statement-box7-loss-not-allowed", P + "f1099b.statement-box4-withholding",
    })



def test_a_recorded_sale_changes_what_is_assumed(tmp_path: Path) -> None:
    report = _covered_sale(tmp_path)
    rows = {row["artifact_id"]: row for row in report["dispositions"]}
    # With a sale recorded, "only box 2a capital gains" defaults to no, so Schedule D is required.
    assert rows[P + "rule.schedule-d-required.conclusion"]["disposition"] == "published"
    assert rows[P + "rule.form1040-line7b"]["disposition"] != "published"


def _with_recorded(tmp_path: Path, run_id: str, fact_id: str, value: object, bundle: str) -> dict[str, Any]:
    """The box 2a only return with nothing answered but ``fact_id``."""
    acts = _none_answered()
    for kind, payload in (
        ("bundle-adoption", {"bundle": core_v1.load_content(bundle)}),
        ("assertion", {"finding": {
            "schema": "finding.v1", "id": "demo." + run_id, "basis": "attested", "evidence_ids": [],
            "value": value, "fact_id": fact_id,
        }}),
    ):
        acts.append({
            "schema": "act.v1", "act_id": f"demo.cg.act.{len(acts)}", "kind": kind, "actor": "demo.user.filer-1",
            "at": "2026-01-01T00:00:00Z", "committed_against": len(acts), "payload": payload,
        })
    carryover = P + "schedule-d-boundary.no-inbound-capital-loss-carryovers"
    answered = fact_id.partition("|")[0]
    finished = cast(list[dict[str, object]], finish(
        _with_posture(acts), note=run_id, actor=USER,
        withhold=tuple(name for name in (*ASKED, carryover, P + "schedule-d-boundary.no-form8949-sources")
                       if name != answered),
    ))
    result = live_coordinate_run(
        WorkspaceCapability(tmp_path / "L"), repo_root=core_v1.ROOT, authoritative_acts=finished,
        workspace_revision=len(finished), run_scope=SCOPE, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
        surface=core_v1.SURFACE, output_name="out.json",
    )
    assert result.refusal is None and result.output_path is not None
    return cast(dict[str, Any], json.loads(result.output_path.read_text()))


@pytest.mark.parametrize("line", ["7", "15", "16", "21"])
def test_a_recorded_2024_schedule_d_line_waits_for_the_other_lines(line: str, tmp_path: Path) -> None:
    report = _with_recorded(
        tmp_path, "demo.cg.prior" + line, f"{P}prior-return.schedule-d.line-{line}|tax-year=2025,source-tax-year=2024",
        -3000, "prior-return.bundle.json",
    )
    others = {f"{P}prior-return.schedule-d.line-{other}" for other in ("7", "15", "16", "21") if other != line}
    assert others <= _asked(report)
    assert _asked(report).isdisjoint({P + "schedule-d-boundary.no-inbound-capital-loss-carryovers", C2})


@pytest.mark.parametrize(("fact", "bundle"), [
    ("schedule-d-boundary.no-inbound-capital-loss-carryovers", "schedule-d-boundary.bundle.json"),
    ("schedule-d-boundary.no-form8949-sources", "schedule-d-boundary.bundle.json"),
])
def test_a_contrary_answer_elsewhere_keeps_line7b_unchecked(fact: str, bundle: str, tmp_path: Path) -> None:
    report = _with_recorded(tmp_path, "demo.cg.contrary", f"{P}{fact}|tax-year=2025", "no", bundle)
    rows = {row["artifact_id"]: row for row in report["dispositions"]}
    assert rows[P + "rule.form1040-line7b"]["disposition"] != "published"
