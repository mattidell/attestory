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
from tests import test_other_dependents_credit_track1 as odc
from tests import test_w2g_gambling as w2g
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover
from tests.test_form_1099_withholding import YEAR, _social_security_withholding, _unemployment_withholding
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _finish
from tests.test_refund_or_amount_owed_track1 import _load as _release_load

ROOT = Path(__file__).resolve().parents[1]
P = ccr.P
SCOPE = P + "f1098-scope.no-mortgage-statement"
INT = P + "line2a-scope.no-f1099int-tax-exempt"
OD = P + "ctc.no-other-dependent"
F1116 = P + "direct-ftc-scope.no-form-1116-required"
OID = P + "line2a-scope.no-f1099oid-tax-exempt"
CG_DIST = P + "capital-gain-distributions"
EXC = (
    P + "exception1.only-box2a-capital-gains",
    P + "exception1.no-capital-losses",
    P + "exception1.no-qof-deferral",
    P + "exception1.no-boxes-2b-2c-2d",
)
M1 = "Did you receive a Form 1098"
FTC = "any other reason you must file Form 1116"
OID_Q = "Form 1099-OID"
EXC_Q = "box 2b, 2c or 2d"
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


def _odc(answer: str | None) -> list[dict[str, object]]:
    answers: dict[str, str] = {}
    if answer is not None:
        answers[OD] = answer
    child = "demo-child-odc"
    acts = odc.build(wages=50000.0, children={child: odc.odc_child()}, return_answers=answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _release_load("dtb-questions.bundle.json")}))
    for question, value in ccr._TIE_BREAKER_ANSWERS.items():
        fid = f"{P}dtb.child.{question}|child={child},tax-year=2025"
        acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.t1.dtb.{question}.{child}", fid, value)}))
    if answer is None:
        acts = miq.drop(acts, OD)
    acts = odc._complete(acts)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    w2g._w2g(acts, [])
    if answer is None:
        acts = miq.Dropped(acts)
        acts.withheld = (OD,)
    return acts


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
        return miq.drop(ccr.add_foreign_tax_1099div(_return(), [30.0]), F1116)
    if kind == "ftc-400":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(), [400.0]), F1116)
    if kind == "ftc-30-yes":
        return ccr.add_foreign_tax_1099div(_return(), [30.0])
    if kind == "ftc-400-yes":
        return ccr.add_foreign_tax_1099div(_return(), [400.0])
    if kind == "ftc-joint-500":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(joint=True), [500.0]), F1116)
    if kind == "ftc-joint-700":
        return miq.drop(ccr.add_foreign_tax_1099div(_return(joint=True), [700.0]), F1116)
    if kind == "ftc-joint-700-yes":
        return ccr.add_foreign_tax_1099div(_return(joint=True), [700.0])
    if kind == "l2a-proved":
        return miq.drop(ccr.add_tax_exempt_interest_1099int(_return(), [125.0]), INT)
    if kind == "ctc-proved":
        return _odc(None)
    if kind == "ctc-contradict":
        return _odc("yes")
    if kind == "oid-silent":
        return miq.drop(_return(), OID)
    if kind == "oid-box1":
        return miq.drop(ccr._record_members(_return(), P + "f1099oid.b1", [75.0], tag="oid1"), OID)
    if kind == "exc-silent":
        return miq.drop(_return(), *EXC)
    if kind == "exc-box2a":
        return miq.drop(ccr._record_members(_set(_return(), CG_DIST, "yes"), P + "f1099div.2a", [40.0], tag="b2a"), *EXC)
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


def test_line_12e_and_the_direct_credit_read_the_derived_answers() -> None:
    rule = core_v1.load_content("rule.form1040-line12e.json")
    assert SCOPE not in rule["requires"]
    assert "f1098.box1-mortgage-interest" in json.dumps(rule["value"])
    ftc = core_v1.load_content("rule.schedule3-line1-direct-ftc.json")
    sets = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("op") == "conditional_dependency_set":
                sets.append(F1116 + "-resolved" in [item.get("name") for item in node.get("members", [])])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(ftc["when"])
    assert sets == [False]
    assert F1116 + "-resolved" in json.dumps(ftc["when"])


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


def test_box_7_of_30_still_asks_and_the_answered_return_takes_the_credit() -> None:
    unanswered = go("ftc-30")
    assert _asks(unanswered, FTC)
    assert any(F1116 + "-resolved" in row.get("missing", []) for row in _rows(unanswered, "schedule3-line1-direct-ftc"))
    assert _dec(go("ftc-30-yes"), CREDIT) == Decimal("30")


def test_box_7_of_400_is_not_asked_and_matches_the_answered_return() -> None:
    proved, answered = go("ftc-400"), go("ftc-400-yes")
    assert _asks(proved, FTC) == []
    assert any(row.get("disposition") == "inapplicable" for row in _rows(proved, "schedule3-line1-direct-ftc"))
    assert _dec(proved, CREDIT) is None
    assert _money(answered) == {**_money(proved), F1116 + "-resolved": "yes"}


def test_the_joint_caps_are_500_and_700() -> None:
    under = go("ftc-joint-500")
    assert _asks(under, FTC)
    assert _dec(under, LINE12E) == Decimal("31500")
    over = go("ftc-joint-700")
    assert _asks(over, FTC) == []
    assert any(row.get("disposition") == "inapplicable" for row in _rows(over, "schedule3-line1-direct-ftc"))
    assert _dec(over, CREDIT) is None
    assert _dec(over, LINE12E) == Decimal("31500")
    assert _money(go("ftc-joint-700-yes")) == {**_money(over), F1116 + "-resolved": "yes"}


def test_a_contradicting_other_dependent_answer_is_a_layer_conflict() -> None:
    same = go("ctc-contradict")
    assert any(row.get("code") == "LAYER_CONFLICT" for row in _rows(same, "ctc.other-dependent-effective"))
    assert any(row.get("code") == "DEPENDENCY_ABSENT" for row in _rows(same, "odc-child-marked-conflict"))


def test_oid_and_exception_1_still_ask() -> None:
    for kind, fragment in (("oid-silent", OID_Q), ("oid-box1", OID_Q), ("exc-silent", EXC_Q), ("exc-box2a", EXC_Q)):
        assert _asks(go(kind), fragment), kind
