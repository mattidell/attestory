"""Succession of an answer set recorded before the dependent tie-breaker.

Under Contract item 5 (as amended): a core v57 answer set (one recorded
before the tie-breaker existed) is asked the one root question, 'another
person could also claim this child', for each child, and blocks naming it
until answered; with 'no' on every child it then publishes the lines it
published before. Core v57 is gone, so the test runs the answer set on the
current core (v1) and checks Form 1040 lines 19, 27a and 28 against the hand
values instead of a v57 run.

Hand values (2025): single, wages $30,000, standard deduction $15,750, taxable
income $14,250, tax $1,475 (Tax Table, single column).
- Two qualifying children: Schedule 8812 line 12 = 2 x 2,200 = 4,400, line 14 =
  min(4,400, 1,475) = 1,475 (line 19); line 16a = 4,400 - 1,475 = 2,925, line
  16b = 2 x 1,700 = 3,400, line 20 = 15% x (30,000 - 2,500) = 4,125, so line 28
  = 2,925. EIC Table row 30,000-30,050, single, 2 children: 5,746 (line 27a).
- No child, wages $15,000: taxable income 0, so lines 19 and 28 are 0; EIC
  Table row 15,000-15,050, single, no child: 312 (line 27a).
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unittest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.test_other_dependents_credit_track1 import (
    LINE19,
    _complete,
    build,
    ctc_child,
)
from tests.test_refund_or_amount_owed_track1 import (
    _act,
    _attested,
    _finish,
    _load,
)

ROOT = Path(__file__).resolve().parents[1]

OD = "tax.us.2025.ctc.no-other-dependent"
LINE27A = "tax.us.2025.payments.line27a"
LINE28 = "tax.us.2025.ctc.form1040-line28"
ROOT_QUESTION = "tax.us.2025.dtb.child.another-could-claim"
DTB_RULE = "tax.us.2025.rule.dtb-child.tie-breaker-clear"


def _run(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    finished = _finish(acts, note=run_id)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user="demo.user.filer-1",
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        pubs = {str(pub.finding["symbol"]): pub.finding for pub in outcome.publications or ()}
        assert outcome.output_path is not None
        report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
    return pubs, report


def _lines(pubs: dict[str, Any]) -> tuple[str, str, str]:
    return (str(pubs[LINE19]["value"]), str(pubs[LINE27A]["value"]), str(pubs[LINE28]["value"]))


class V57SuccessionTest(unittest.TestCase):
    def test_v57_answer_set_blocks_only_on_root_question_and_recovers_the_hand_lines(self) -> None:
        kids = {
            "demo-child-1": ctc_child(),
            "demo-child-2": ctc_child(),
        }
        acts = _complete(build(wages=30000.0, children=kids, return_answers={OD: "yes"}))

        # The answer set as recorded: each child's tie-breaker waits on the root question.
        pubs_raw, report_raw = _run(acts, "v57-unanswered")
        dtb_blocks = [
            disp for disp in report_raw.get("dispositions", [])
            if disp.get("artifact_id") == DTB_RULE
        ]
        self.assertEqual(len(dtb_blocks), len(kids))
        for disp in dtb_blocks:
            self.assertEqual(disp.get("disposition"), "blocked")
            self.assertEqual(disp.get("code"), "DEPENDENCY_ABSENT")
            self.assertEqual(disp.get("missing"), [ROOT_QUESTION])
        for line in (LINE19, LINE27A, LINE28):
            self.assertNotIn(line, pubs_raw)

        # 'no' to the root question for each child.
        acts_with_dtb = list(acts)
        acts_with_dtb.append(_act(len(acts_with_dtb), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
        for child in kids:
            fid = f"{ROOT_QUESTION}|child={child},tax-year=2025"
            acts_with_dtb.append(_act(len(acts_with_dtb), "assertion", {
                "finding": _attested(f"demo.dtb.ans.{child}", fid, "no")
            }))
        pubs_answered, _report = _run(acts_with_dtb, "v57-answered")
        self.assertEqual(_lines(pubs_answered), ("1475", "5746", "2925"))

    def test_v57_childless_return_asks_no_tie_breaker_question(self) -> None:
        """A childless answer set is asked no tie-breaker question and its lines publish."""
        return_answers = {
            OD: "yes",
            "tax.us.2025.eic.age-25-under-65": "yes",
            "tax.us.2025.eic.main-home-in-us": "yes",
        }
        acts = _complete(build(wages=15000.0, children={}, return_answers=return_answers))
        pubs, report = _run(acts, "v57-childless")
        dtb_blocks = [
            disp for disp in report.get("dispositions", [])
            if disp.get("artifact_id") == DTB_RULE
        ]
        self.assertEqual(len(dtb_blocks), 0)
        self.assertEqual(_lines(pubs), ("0", "312", "0"))
