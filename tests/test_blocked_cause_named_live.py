"""A blocked line names the closure or question it can already know.

On core v1, with the matching answers withheld from the synthetic demo.*
base return:

* line 25a names the W-2 wage closure and the W-2 box 2 closure together
  (box 2 is the first ``require_closed`` in the arm);
* line 25b names the Form 1099-B no-sale box 4 question when that answer
  is the one left out;
* line 25b names a statement family's closure, ``SOURCE_SET_UNCLOSED``,
  when that closure is the one left out. A later family in the same arm
  is not listed while an earlier closure is still open, so each family is
  withheld on its own.

The sale audit harness no longer imports (its bundle files are gone), so
these runs call ``live_coordinate_run`` on acts ``_finish`` adopted onto v1.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
LINE_25A = P + "form1040.line-25a"
LINE_25B = P + "form1040.line-25b"
RULE_25A = P + "rule.form1040-line25a"
RULE_25B = P + "rule.form1040-line25b"
W2 = P + "w2"
W2_BOX2 = P + "w2-box2"
W2_CLOSURE = P + "w2.closure-check"
NO_SALE_PRESENT = P + "f1099b.no-sale-box4-present"
NO_SALE_EFFECTIVE = P + "f1099b.no-sale-box4-effective-presence"
W2_CLOSURES = (P + "w2.source-closure", P + "w2-box2.source-closure")
STATEMENT_CLOSURES = (
    (P + "f1099div.1a", P + "f1099div.1a.source-closure", "closure-mapping.f1099div-1a.v2.json"),
    (P + "f1099g.1", P + "f1099g.1.source-closure", "closure-mapping.f1099g-1.v2.json"),
    (
        P + "f1099r.ira-fully-taxable",
        P + "f1099r.ira-fully-taxable.source-closure",
        "closure-mapping.f1099r-ira-fully-taxable.v3.json",
    ),
)


def _drop(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(finding, dict) and str(finding.get("fact_id", "")).split("|", 1)[0] in types for finding in candidates):
            continue
        kept.append(json.loads(json.dumps(act)))
    return kept


def _coordinate(name: str, withheld: tuple[str, ...]) -> dict[str, Any]:
    finished = _finish(
        _drop(base_return(), set(withheld)), note="demo.bcn.track1." + name, withhold=withheld,
    )
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id="demo.bcn.track1." + name,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None and outcome.output_path is not None
        return {
            "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
            "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
        }


@cache
def _saved(name: str) -> dict[str, Any]:
    withheld = {
        "w2": W2_CLOSURES,
        "present": (NO_SALE_PRESENT,),
    }.get(name)
    if withheld is None:
        withheld = (name,)
    return _coordinate(name.replace(".", "-"), withheld)


def _row(report: dict[str, Any], rule_id: str) -> dict[str, Any]:
    rows = [row for row in report["dispositions"] if row.get("artifact_id") == rule_id]
    assert len(rows) == 1, rule_id
    assert rows[0]["disposition"] == "blocked"
    row: dict[str, Any] = rows[0]
    return row


def _sentences(model: dict[str, Any], field_id: str) -> list[str]:
    found = [
        section for section in model.get("sections") or []
        if (section.get("field") or {}).get("id") == field_id
    ]
    assert len(found) == 1, field_id
    assert found[0]["resolved"]["disposition"] == "blocked"
    return [str(reason["sentence"]) for reason in found[0]["resolved"].get("reasons") or []]


def test_line_25a_names_the_wage_and_box_2_closures_in_round_one() -> None:
    saved = _saved("w2")
    missing = _row(saved["report"], RULE_25A)["missing"]
    # The requires symbol is named, and both family closures past it.
    # Box 2's closure is the first require_closed in the arm.
    assert W2_CLOSURE in missing
    assert W2_BOX2 in missing and W2 in missing
    assert missing.index(W2_BOX2) < missing.index(W2)
    page = _sentences(saved["model"], LINE_25A)
    assert core_v1.load_content("closure-mapping.w2.v4.json")["closure_question"] in page
    assert core_v1.load_content("closure-mapping.w2-box2.v2.json")["closure_question"] in page


def test_line_25b_names_the_no_sale_box_4_question_beside_its_amounts() -> None:
    saved = _saved("present")
    question = core_v1.load_content("input-question.f1099b-no-sale-box4-present.v1.json")["question"]
    missing = _row(saved["report"], RULE_25B)["missing"]
    assert NO_SALE_EFFECTIVE in missing
    assert question in _sentences(saved["model"], LINE_25B)


@pytest.mark.parametrize("family,fact,mapping", STATEMENT_CLOSURES)
def test_line_25b_names_each_statement_closure_past_a_settles_true_arm(
    family: str, fact: str, mapping: str,
) -> None:
    saved = _saved(fact)
    row = _row(saved["report"], RULE_25B)
    assert row["code"] == "SOURCE_SET_UNCLOSED"
    assert family in row["missing"]
    assert core_v1.load_content(mapping)["closure_question"] in _sentences(saved["model"], LINE_25B)
