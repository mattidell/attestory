"""Two scope answers the record already proves (derived-answers Track 1, core v74).

Form 1098 and the Form 1116 cap are derived: a recorded statement or the box 7 amount
settles the answer, so the question is not asked. The box 8 answer and the
other-dependent answer were held at v74; core v111 proves both from the record
(tests/test_answers_record_proves_live.py). Every case runs through
``live_coordinate_run`` on the current core (v1); an answer a case drops is withheld
from the finish. The v73/v74 comparisons and package history were retired in Stage
2A-3. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests import test_input_questions as miq
from tests import test_w2g_gambling as w2g
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover
from tests.test_form_1099_withholding import YEAR
from tests.test_refund_or_amount_owed_track1 import _finish

ROOT = Path(__file__).resolve().parents[1]
P = ccr.P
SCOPE = P + "f1098-scope.no-mortgage-statement"
INT = P + "line2a-scope.no-f1099int-tax-exempt"
ELECTION = P + "direct-ftc.election"
EXC = (
    P + "exception1.only-box2a-capital-gains",
    P + "exception1.no-capital-losses",
    P + "exception1.no-qof-deferral",
    P + "exception1.no-boxes-2b-2c-2d",
)
M1 = "Did you receive a Form 1098"
FTC = "Do you want to claim the foreign tax on your Forms 1099-DIV and 1099-INT as a credit"
EXC_Q = "box 2b, 2c or 2d"
SOLD_Q = "you had no capital gains or losses in 2025 other than"
LINE12E = P + "deductions.line-12e"
LINE8A = P + "schedule-a.line8a"
CREDIT = P + "schedule3.line1-direct-ftc"
LINE2A = P + "tax-exempt-interest.line2a-total"
LINE6 = P + "ctc.sch8812.line-6"


class Run:
    def __init__(self, pubs: dict[str, dict[str, Any]], dispositions: list[dict[str, Any]], model: dict[str, Any]) -> None:
        self.pubs, self.dispositions, self.model = pubs, dispositions, model


def _set(acts: list[dict[str, object]], fact: str, value: object) -> list[dict[str, object]]:
    out = copy.deepcopy(acts)
    w2g._set_answer(out, fact, value)
    return out


def _return(joint: bool = False) -> list[dict[str, object]]:
    return w2g._w2g_return([], joint=joint)


def _acts(kind: str) -> list[dict[str, object]]:
    if kind == "base":
        return _return()
    if kind == "m1-silent":
        return miq.drop(_return(), SCOPE)
    if kind == "m1-proved":
        return miq.drop(ccr.add_mortgage_itemizer(_return(), 40000.0), SCOPE)
    if kind == "m1-open":
        return miq.drop(ccr.add_mortgage_itemizer(_return(), 40000.0), SCOPE, P + "f1098.source-closure")
    if kind == "m1-agreed":
        return ccr.add_mortgage_itemizer(_return(), 40000.0)
    if kind == "m1-contradict":
        return _set(ccr.add_mortgage_itemizer(_return(), 40000.0), SCOPE, True)
    if kind == "m1-joint":
        return miq.drop(ccr.add_mortgage_itemizer(_return(joint=True), 40000.0), SCOPE)
    if kind == "ftc-30":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(), [30.0]), ELECTION)
    if kind == "ftc-400":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(), [400.0]), ELECTION)
    if kind == "ftc-30-yes":
        return ccr.add_foreign_tax_1099div(_return(), [30.0])
    if kind == "ftc-400-yes":
        return ccr.add_foreign_tax_1099div(_return(), [400.0])
    if kind == "ftc-joint-500":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(joint=True), [500.0]), ELECTION)
    if kind == "ftc-joint-700":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(joint=True), [700.0]), ELECTION)
    if kind == "ftc-joint-700-yes":
        return ccr.add_foreign_tax_1099div(_return(joint=True), [700.0])
    if kind == "l2a-proved":
        return miq.drop(ccr.add_tax_exempt_interest_1099int(_return(), [125.0]), INT)
    if kind == "exc-silent":
        return miq.drop(_return(), *EXC)
    if kind == "exc-box2a":
        return miq.drop(ccr._record_members(_return(), P + "f1099div.2a", [40.0], tag="b2a"), *EXC)
    if kind == "exc-box2a-only":
        return miq.drop(ccr._record_members(_return(), P + "f1099div.2a", [40.0], tag="b2a"), *EXC[1:])
    raise KeyError(kind)


_CACHE: dict[str, Run] = {}


def go(kind: str) -> Run:
    """One case on the current core; the answers ``_acts`` dropped are withheld from the finish."""
    if kind not in _CACHE:
        acts = _acts(kind)
        surface = core_v1.SURFACE
        finished = _handover(
            _finish(copy.deepcopy(list(acts)), note=f"demo.t1.{kind}", withhold=tuple(getattr(acts, "withheld", ()))),
            surface=surface, reconfirm=True)
        with TemporaryDirectory() as tmp:
            outcome = live_coordinate_run(
                WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT, authoritative_acts=finished,
                workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": YEAR},
                scope_user=ccr.USER, request={"schema": "run-request.v1"}, run_id=f"demo.t1.{kind}",
                governance_pins=[], surface=surface, output_name="out.json")
            assert outcome.refusal is None, outcome.refusal
            assert outcome.output_path is not None and outcome.presentation_path is not None
            pubs = {str(item.finding["symbol"]): item.finding for item in outcome.publications or ()}
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
        _CACHE[kind] = Run(pubs, list(report.get("dispositions", [])), model)
    return _CACHE[kind]


def _asks(run: Run, fragment: str) -> list[str]:
    blocked = miq.blocked(run.model)
    return sorted(
        line for line, reasons in blocked.items()
        if reasons and any(fragment in sentence for sentence in reasons)
    )


def _money(run: Run) -> dict[str, object]:
    out: dict[str, object] = {}
    for symbol, finding in run.pubs.items():
        raw = finding.get("value")
        if isinstance(raw, bool):
            out[symbol] = raw
        elif isinstance(raw, (int, float, str)):
            try:
                out[symbol] = Decimal(str(raw))
            except Exception:
                out[symbol] = raw
        else:
            out[symbol] = json.dumps(raw, sort_keys=True)
    return out


def _dec(run: Run, symbol: str) -> Decimal | None:
    finding = run.pubs.get(symbol)
    if finding is None:
        return None
    return Decimal(str(finding["value"]))


def _rows(run: Run, token: str) -> list[dict[str, Any]]:
    return [row for row in run.dispositions if str(row.get("artifact_id", "")).endswith("rule." + token)]


def test_line_12e_reads_the_derived_answer() -> None:
    rule = core_v1.load_content("rule.form1040-line12e.json")
    assert SCOPE not in rule["requires"]
    assert "f1098-scope.mortgage-statement-effective" in json.dumps(rule["when"])


def test_a_recorded_form_1098_publishes_without_the_question_at_the_agreed_amounts() -> None:
    proved, agreed = go("m1-proved"), go("m1-agreed")
    assert _asks(proved, M1) == []
    assert _dec(proved, LINE12E) == Decimal("40000")
    assert _dec(proved, LINE8A) == Decimal("40000")
    assert _money(proved) == _money(agreed)


def test_no_recorded_form_1098_still_asks_the_question() -> None:
    assert "12e" in _asks(go("m1-silent"), M1)


def test_an_open_form_1098_family_blocks_without_the_question() -> None:
    run = go("m1-open")
    assert miq.blocked(run.model)
    assert _asks(run, M1) == []
    assert _dec(run, LINE12E) is None


def test_a_contradicting_form_1098_answer_blocks_line_12e_on_the_contradiction() -> None:
    # Under layered rules, an explicit "no statement" shortcut beside a recorded
    # Form 1098 statement blocks LAYER_CONFLICT on mortgage-statement-effective.
    contradicted = go("m1-contradict")
    scope_row, = _rows(contradicted, "f1098-scope.mortgage-statement-effective")
    assert (scope_row["disposition"], scope_row.get("code")) == ("blocked", "LAYER_CONFLICT")
    row, = _rows(contradicted, "form1040-line12e")
    assert (row["disposition"], row.get("code")) == ("blocked", "DEPENDENCY_ABSENT")
    assert _dec(contradicted, LINE12E) is None
    assert _dec(contradicted, LINE8A) == Decimal("40000")


def test_a_joint_return_with_one_form_1098_publishes_line_12e() -> None:
    run = go("m1-joint")
    assert _asks(run, M1) == []
    assert _dec(run, LINE12E) == Decimal("40000")
    assert _dec(run, LINE8A) == Decimal("40000")


def test_the_base_return_publishes_the_standard_deduction() -> None:
    assert _dec(go("base"), LINE12E) == Decimal("15750")


def test_box_7_asks_only_the_choice_to_claim_the_credit() -> None:
    for kind in ("ftc-30", "ftc-400", "ftc-joint-500", "ftc-joint-700"):
        assert _asks(go(kind), FTC), kind
    assert _dec(go("ftc-30-yes"), CREDIT) == Decimal("30")


def test_foreign_tax_above_the_limit_waits_on_the_choice() -> None:
    for kind in ("ftc-400-yes", "ftc-joint-700-yes"):
        over = go(kind)
        assert _asks(over, FTC), kind
        assert _dec(over, CREDIT) is None
        row, = _rows(over, "schedule3-line1-direct-ftc")
        assert (row["code"], row["missing"]) == ("DEPENDENCY_INVALID", [ELECTION])


def test_exception_1_asks_first_whether_anything_was_sold() -> None:
    for kind in ("exc-silent", "exc-box2a"):
        assert _asks(go(kind), SOLD_Q), kind
        assert _asks(go(kind), EXC_Q) == [], kind


def test_exception_1_asks_about_boxes_2b_to_2d_beside_box_2a() -> None:
    assert _asks(go("exc-box2a-only"), EXC_Q)
