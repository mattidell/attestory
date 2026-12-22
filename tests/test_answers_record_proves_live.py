"""The return stops asking what its record proves (answers-record-proves, core v111).

Every case is a real ``live_coordinate_run`` on the current core (v1) through the
sale audit harness; an answer a case drops is withheld from the finish, so the base
return cannot supply it. The v110 comparisons were retired in Stage 2A-3.
Synthetic ``demo.*`` returns only.

- Line 2a: current Form 1099-INT box 8 members summing above 0 answer the
  tax-exempt interest question; a recorded zero or no member still asks it;
  a proving member with the box 8 family open asks only its completeness.
- Other dependent: a current other-dependent box on either roster answers
  the question; none still asks it; a marked row with the roster open asks
  only the roster's completeness; an answer contradicting a marked row still
  blocks.
- Form 1098: an answer of "no statement" beside a recorded statement blocks
  ``F1098_SCOPE_CONTRADICTION`` again (as v73); with the family open the return
  asks only completeness.
"""
from __future__ import annotations

import copy
from functools import cache
from pathlib import Path
from typing import Any, Callable

import pytest

from packages.derivation.live_workspace import WorkspaceCapability, bootstrap_workspace
from packages.derivation.production_resolver import Refusal, resolve_adopted_surface
from packages.kernel.act_log import ActLog
from packages.tax.sale_only_adoption import adopt_sale_only_core
from tools import recorded_replay as rr

pytestmark = pytest.mark.live

P = "tax.us.2025."
SCOPE = P + "f1098-scope.no-mortgage-statement"
INT = P + "line2a-scope.no-f1099int-tax-exempt"
OD = P + "ctc.no-other-dependent"
CLOSURE = {
    "f1098": P + "f1098.source-closure",
    "b8": P + "f1099int.b8.source-closure",
    "child": P + "odc.child-roster.source-closure",
    "relative": P + "odc.relative-roster.source-closure",
}
Q_1098 = "Did you receive a Form 1098"
Q_2A = "tax-exempt interest on a Form 1099-INT"
Q_OD = "besides the children you counted"
C_1098 = "Have you recorded every mortgage interest amount in box 1"
C_B8 = "Have you recorded every tax-exempt interest amount"
C_CHILD = "Have you listed every child you claim"
LINE_2A = "tax-exempt-interest.line2a-total"
LINE_12E = "deductions.line-12e"
LINE_6 = "ctc.sch8812.line-6"
OWED = "payments.line37-amount-owed"
Acts = list[dict[str, Any]]


def test_fresh_workspace_and_sale_adoption_require_explicit_pins(tmp_path: Path) -> None:
    workspace = bootstrap_workspace(WorkspaceCapability(tmp_path / "demo.workspace"), repo_root=rr.REPO)
    log = ActLog(workspace.location, workspace.registry, read_only=True)
    contents = log.read()
    assert contents.acts == ()
    surface = resolve_adopted_surface(
        contents.acts, run_scope={"jurisdiction": "us", "year": "2025"}, scope_user="demo.user",
        workspace_revision=contents.revision, release_dir=rr.RELEASES, member_dir=rr.CONTENT,
    )
    assert isinstance(surface, Refusal)
    assert surface.reason == "ADOPTION_NONE_CURRENT"
    with pytest.raises(TypeError, match="missing 1 required positional argument: 'adoption'"):
        adopt_sale_only_core(  # type: ignore[call-arg]  # Exercise the call without a target.
            log, predecessor={}, successor={}, expected_revision=contents.revision, act_prefix="demo.adopt",
        )


# ---- synthetic returns (the P0 cases, made complete on v110) --------------------


def _complete(acts: Acts) -> Acts:
    """No sale on any sale family, the taxpayer's age and blindness stated, as the recorded corpus does."""
    from tests.helpers import current_core_returns as ccr
    h = rr._get_harness()
    acts = ccr.state_taxpayer_facts(copy.deepcopy(acts), core="v88")
    for name in h.OPEN_BUNDLES:
        h.adopt(acts, name)
    for kind in ("noncovered", "no1099b", "codeb"):
        for term in h.TERMS:
            for scalar in (None, *h.SALE_KINDS[kind]["kinds"]):
                fam = h.family_id(kind, term, scalar)
                h._add(acts, "horizon-genesis", {
                    "family": {"id": fam, "version": h.SALE_KINDS[kind]["version"]},
                    "scope": {"tax-year": h.YEAR, "subject": "demo.primary"},
                    "horizon_id": f"demo.arp.{fam.removeprefix(P)}.h0",
                })
    acts = h.renumber(acts)
    acts = h.answer(acts, **h.honest(set(), new_questions=True))
    said: Acts = h.say(acts, rr.PRESENT_NO_SALE_BOX4, "no", "arp.nosale")
    return said


def _base() -> Acts:
    from tests import test_derived_answers as t
    return t._return()


def _set(acts: Acts, fact: str, value: Any) -> Acts:
    from tests import test_w2g_gambling as w2g
    out = copy.deepcopy(acts)
    w2g._set_answer(out, fact, value)
    return out


def _drop(acts: Acts, *facts: str) -> Acts:
    from tests import test_input_questions as miq
    return miq.drop(acts, *facts)


def _odc(answer: str | None, *, child: bool = True, relative: bool = False) -> Acts:
    from tests import test_other_dependents_credit_track1 as odc
    from tests import test_w2g_gambling as w2g
    from tests.helpers import current_core_returns as ccr
    from tests.test_form_1099_withholding import _social_security_withholding, _unemployment_withholding
    from tests.test_refund_or_amount_owed_track1 import _act, _attested
    from tests.test_refund_or_amount_owed_track1 import _load as release_load
    answers = {OD: answer} if answer is not None else {}
    kid = "demo-child-odc"
    acts = odc.build(
        wages=50000.0,
        children={kid: odc.odc_child()} if child else None,
        relatives={"demo-dependent-odc": odc.relative()} if relative else None,
        return_answers=answers)
    if child:
        acts.append(_act(len(acts), "bundle-adoption", {"bundle": release_load("dtb-questions.bundle.json")}))
        for question, value in ccr._TIE_BREAKER_ANSWERS.items():
            fid = f"{P}dtb.child.{question}|child={kid},tax-year=2025"
            acts.append(_act(len(acts), "assertion",
                             {"finding": _attested(f"demo.arp.dtb.{question}.{kid}", fid, value)}))
    if answer is None:
        acts = _drop(acts, OD)
    acts = odc._complete(acts)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    w2g._w2g(acts, [])
    if answer is None:
        from tests import test_input_questions as miq
        acts = miq.Dropped(acts)
        acts.withheld = (OD,)
    return acts


def _box8(amounts: list[float]) -> Acts:
    from tests.helpers import current_core_returns as ccr
    return ccr.add_tax_exempt_interest_1099int(_base(), amounts)


def _mortgage(joint: bool = False) -> Acts:
    from tests.helpers import current_core_returns as ccr
    from tests import test_derived_answers as t
    from tests.test_form_1099_withholding import _assert
    acts = ccr.add_mortgage_itemizer(t._return(joint=joint), 40000.0)
    if joint:  # core v88 asks the spouse's age and blindness on a joint return
        for fact in ("spouse-over-65", "spouse-blind"):
            _assert(acts, f"demo.arp.{fact}", P + fact, (), False)
    return acts


CASES: dict[str, Callable[[], Acts]] = {
    "base": _base,
    "m1-none-silent": lambda: _drop(_base(), SCOPE),
    "m1-stmt-silent": lambda: _drop(_mortgage(), SCOPE),
    "m1-stmt-agreed": _mortgage,
    "m1-stmt-contradict": lambda: _set(_mortgage(), SCOPE, True),
    "m1-joint-stmt-silent": lambda: _drop(_mortgage(joint=True), SCOPE),
    "m1-stmt-open-contradict": lambda: _set(_drop(_mortgage(), CLOSURE["f1098"]), SCOPE, True),
    "m1-none-open-silent": lambda: _drop(_base(), SCOPE, CLOSURE["f1098"]),
    "l2a-none-silent": lambda: _drop(_base(), INT),
    "l2a-125-silent": lambda: _drop(_box8([125.0]), INT),
    "l2a-125-agreed": lambda: _box8([125.0]),
    "l2a-0-silent": lambda: _drop(_box8([0.0]), INT),
    "l2a-two-silent": lambda: _drop(_box8([0.0, 40.0]), INT),
    "l2a-none-open-answered": lambda: _drop(_base(), CLOSURE["b8"]),
    "l2a-none-open-silent": lambda: _drop(_base(), INT, CLOSURE["b8"]),
    "l2a-125-open-silent": lambda: _drop(_box8([125.0]), INT, CLOSURE["b8"]),
    "ctc-none-silent": lambda: _drop(_base(), OD),
    "ctc-child-silent": lambda: _odc(None),
    "ctc-child-agreed": lambda: _odc("no"),
    "ctc-child-contradict": lambda: _odc("yes"),
    "ctc-relative-silent": lambda: _odc(None, child=False, relative=True),
    "ctc-both-silent": lambda: _odc(None, relative=True),
    "ctc-none-open-answered": lambda: _drop(_base(), CLOSURE["child"], CLOSURE["relative"]),
    "ctc-none-open-silent": lambda: _drop(_base(), OD, CLOSURE["child"], CLOSURE["relative"]),
    "ctc-child-open-silent": lambda: _drop(_odc(None), CLOSURE["child"]),
}


def _short(name: Any) -> str:
    return str(name).replace(P + "rule.", "").replace(P, "")


def _recorded_ids(acts: Acts, fact_type: str) -> set[str]:
    return {
        finding["id"] for act in acts
        if (finding := (act["payload"].get("finding")
                        or act["payload"].get("member", {}).get("finding")))
        and finding["fact_id"].partition("|")[0] == fact_type
    }


def _withheld(acts: Acts) -> tuple[str, ...]:
    return tuple(getattr(acts, "withheld", ()))


@cache
def run(case: str) -> dict[str, Any]:
    acts = CASES[case]()
    return _run_acts(_complete(acts), case, withhold=_withheld(acts))


def _run_acts(acts: Acts, case: str, *, withhold: tuple[str, ...] = ()) -> dict[str, Any]:
    """One run on the current core. ``withhold`` keeps the answers a case dropped out of the finish."""
    import json
    from tempfile import TemporaryDirectory

    from tests import test_input_questions as miq

    h = rr._get_harness()
    core = h.CURRENT
    run_id = f"demo.arp.t1.{case}"
    with h.loader_entries(core):
        finished = h._handover(h._finish(
            copy.deepcopy(list(acts)), package_path=core.package_path, package_version=core.version,
            release_path=core.release_path, release_version=core.release_version, note=run_id, withhold=withhold,
        ), surface=core.surface(), reconfirm=True)
        with TemporaryDirectory() as tmp:
            outcome = h.live_coordinate_run(
                h.WorkspaceCapability(Path(tmp) / "L"), repo_root=rr.REPO, authoritative_acts=finished,
                workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
                scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id=run_id,
                governance_pins=[], surface=core.surface(), output_name="out.json")
            assert outcome.refusal is None, outcome.refusal
            saved = {
                "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
                "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
                "findings": {p.finding["id"]: p.finding for p in outcome.publications or ()},
            }
    blocked = miq.blocked(saved["model"])
    findings = {_short(f["symbol"]): f for f in saved["findings"].values()}
    values = {symbol: f["value"] for symbol, f in findings.items()}
    rows = {_short(r.get("artifact_id")): (r.get("disposition"), r.get("code"))
            for r in saved["report"].get("dispositions", [])}
    return {"blocked": blocked, "values": values, "rows": rows, "findings": findings}


def _pins(finding: dict[str, Any], role: str) -> set[str]:
    return {pin["id"] for pin in finding["pins"] if pin["role"] == role}


def _asks(result: dict[str, Any], line: str, text: str) -> bool:
    return any(text in sentence for sentence in result["blocked"].get(line) or [])


# ---- each answer's paths -------------------------------------------------------


def test_line2a_proved_by_box8_above_zero_is_not_asked() -> None:
    for case, amount in (("l2a-125-silent", "125"), ("l2a-two-silent", "40")):
        new = run(case)
        assert "2a" not in new["blocked"] and new["values"][LINE_2A] == amount
        assert new["values"]["line2a-scope.no-f1099int-tax-exempt-resolved"] == "no"
    agreed = run("l2a-125-agreed")
    assert agreed["values"][LINE_2A] == run("l2a-125-silent")["values"][LINE_2A] == "125"


def test_line2a_unproved_still_asks() -> None:
    for case in ("l2a-none-silent", "l2a-0-silent", "l2a-none-open-silent"):
        assert _asks(run(case), "2a", Q_2A), case


def test_line2a_proving_member_with_family_open_asks_completeness_only() -> None:
    new = run("l2a-125-open-silent")
    assert _asks(new, "2a", C_B8) and not _asks(new, "2a", Q_2A)


def test_line2a_answered_with_family_open_still_publishes() -> None:
    """The derived-answers hold case: the answered path reads nothing of the record."""
    result = run("l2a-none-open-answered")
    assert result["blocked"] == {} and result["values"][LINE_2A] == "0"


def test_other_dependent_proved_by_a_marked_row_is_not_asked() -> None:
    for case, line6, owed in (("ctc-child-silent", "1", "3310"), ("ctc-relative-silent", "1", "3375"),
                              ("ctc-both-silent", "2", "2810")):
        new = run(case)
        assert new["blocked"] == {}, case
        assert (new["values"][LINE_6], new["values"][OWED]) == (line6, owed), case
    agreed = run("ctc-child-agreed")
    assert (agreed["values"][LINE_6], agreed["values"][OWED]) == ("1", "3310")


def test_other_dependent_unproved_still_asks_and_contradiction_blocks() -> None:
    for case in ("ctc-none-silent", "ctc-none-open-silent"):
        assert _asks(run(case), "8812-6", Q_OD), case
    result = run("ctc-child-contradict")
    assert len(result["blocked"]) == 13
    assert result["rows"]["ctc.other-dependent-effective"] == ("blocked", "LAYER_CONFLICT")
    assert result["rows"]["odc-child-marked-conflict"] == ("blocked", "DEPENDENCY_ABSENT")


def test_other_dependent_marked_row_with_roster_open_asks_completeness_only() -> None:
    new = run("ctc-child-open-silent")
    assert _asks(new, "8812-6", C_CHILD) and not _asks(new, "8812-6", Q_OD)
    result = run("ctc-none-open-answered")
    assert result["blocked"] == {} and result["values"][LINE_6] == "0"


def test_form1098_contradiction_blocks_again() -> None:
    new = run("m1-stmt-contradict")
    assert len(new["blocked"]) == 19 and LINE_12E not in new["values"]
    assert new["rows"]["f1098-scope.mortgage-statement-effective"] == ("blocked", "LAYER_CONFLICT")
    assert new["rows"]["form1040-line12e"] == ("blocked", "DEPENDENCY_ABSENT")
    # Decision 10: the conflict block shows the generic text, not a question.
    assert not _asks(new, "12e", Q_1098) and not _asks(new, "12e", C_1098)
    # With the family open the closure is what is asked.
    assert _asks(run("m1-stmt-open-contradict"), "12e", C_1098)


def test_form1098_paths() -> None:
    """Recorded statement (single or joint), agreed, nothing recorded, and family open with nothing recorded."""
    for case in ("m1-stmt-silent", "m1-stmt-agreed", "m1-joint-stmt-silent"):
        result = run(case)
        assert result["blocked"] == {} and result["values"][LINE_12E] == "40000.0", case
    assert _asks(run("m1-none-silent"), "12e", Q_1098)
    # Decision 9: nothing recorded, family open, unanswered asks completeness only.
    open_new = run("m1-none-open-silent")
    assert _asks(open_new, "12e", C_1098) and not _asks(open_new, "12e", Q_1098)


def test_answered_base_publishes() -> None:
    base = run("base")
    assert base["blocked"] == {}
    assert base["values"][LINE_12E] == "15750"
    for line in (LINE_2A, LINE_6, OWED):
        assert base["values"][line] == "0", line


def test_provenance_of_each_effective_answer() -> None:
    base = run("base")["findings"]
    acts = _complete(CASES["base"]())
    for symbol, fact in (("ctc.other-dependent-effective", OD),
                         ("line2a-scope.no-f1099int-tax-exempt-resolved", INT),
                         ("f1098-scope.mortgage-statement-effective", SCOPE)):
        expected = _recorded_ids(acts, fact)
        assert len(expected) == 1
        read = {base["odc.other-dependent-marked-rows"]["id"]} if fact == OD else set()
        assert _pins(base[symbol], "input") == expected | read

    proved = run("l2a-two-silent")["findings"]
    box8 = proved["f1099int.b8-recorded-amount"]
    expected = _recorded_ids(_complete(CASES["l2a-two-silent"]()), P + "f1099int.box8-tax-exempt-interest")
    assert len(expected) == 2
    assert expected <= _pins(box8, "input")
    proof = proved["line2a-scope.f1099int-box8-proof"]
    assert _pins(proof, "input") == {box8["id"]}
    assert _pins(proved["line2a-scope.no-f1099int-tax-exempt-resolved"], "input") == {proof["id"]}

    marked = run("ctc-child-silent")["findings"]
    assert _pins(marked["ctc.other-dependent-effective"], "input") == {
        marked["odc.other-dependent-marked-rows"]["id"]
    }
    stmt_findings = run("m1-stmt-silent")["findings"]
    statement = stmt_findings["f1098-scope.mortgage-statement-effective"]
    recorded = stmt_findings["f1098-scope.statement-recorded"]
    acts = _complete(CASES["m1-stmt-silent"]())
    member_ids = _recorded_ids(acts, P + "f1098.box1-mortgage-interest")
    closure_ids = _recorded_ids(acts, CLOSURE["f1098"])
    assert len(member_ids) == len(closure_ids) == 1
    assert _pins(recorded, "input") == member_ids | closure_ids
    assert _pins(statement, "input") == {recorded["id"]}
    assert P + "f1098" in _pins(recorded, "package")


BOX_TYPES = {
    "child": P + "odc.child.other-dependent-box",
    "relative": P + "odc.dependent.other-dependent-box",
}


def _mark(acts: Acts, roster: str) -> dict[str, Any]:
    finding, = (member["finding"] for act in acts
                if (member := act["payload"].get("member", {})).get("finding", {})
                .get("fact_id", "").partition("|")[0] == BOX_TYPES[roster])
    assert isinstance(finding, dict)
    return finding


@pytest.mark.parametrize("roster", ["child", "relative"])
@pytest.mark.parametrize("answer", [None, "yes"])
def test_unchecked_roster_box_neither_proves_nor_contradicts(roster: str, answer: str | None) -> None:
    built = _odc(answer, child=roster == "child", relative=roster == "relative")
    acts = _complete(built)
    _mark(acts, roster)["value"] = "no"
    outcome = _run_acts(acts, f"{roster}-unchecked", withhold=_withheld(built))
    assert outcome["values"]["odc.other-dependent-marked-rows"] == "0"
    if answer is None:
        assert _asks(outcome, "8812-6", Q_OD)
        assert "ctc.other-dependent-effective" not in outcome["findings"]
    else:
        assert outcome["rows"][f"odc-{roster}-marked-conflict"][0] == "published"
        assert outcome["values"][LINE_6] == "0"


def test_other_dependent_correction_displaces_the_proof() -> None:
    from tempfile import TemporaryDirectory
    from pathlib import Path

    from packages.kernel.act_log import ActLog
    from tools.sale_amounts_migration import registry

    built = _odc(None)
    acts = _complete(built)
    current = _mark(acts, "child")
    before = _run_acts(acts, "before-mark-correction", withhold=_withheld(built))
    assert before["values"][LINE_6] == "1"
    h = rr._get_harness()
    core = h.CURRENT
    finished = h._finish(acts, package_path=core.package_path, package_version=core.version,
                         release_path=core.release_path, release_version=core.release_version,
                         note="demo.arp.mark-correction", withhold=_withheld(built))
    corrected = {**current, "id": "demo.arp.corrected-mark", "value": "no"}
    revision = len(finished)
    with TemporaryDirectory() as directory:
        log = ActLog(Path(directory), registry())
        log.append_batch(finished, expected_revision=0)
        h._add(finished, "assertion", {"finding": corrected})
        log.append(finished[-1], expected_revision=revision)
        saved = [dict(act) for act in log.read().acts if act["kind"] != "package-adoption"]
    after = _run_acts(saved, "after-mark-correction", withhold=_withheld(built))
    assert _asks(after, "8812-6", Q_OD)
    assert "ctc.other-dependent-effective" not in after["findings"]
    assert after["values"]["odc.other-dependent-marked-rows"] == "0"
    mark, = (f for key, f in after["findings"].items() if key.startswith("odc.child-affirmative-mark|"))
    assert _pins(mark, "input") == {corrected["id"]}


@pytest.mark.parametrize("roster", ["child", "relative"])
def test_affirmative_mark_with_open_roster_asks_only_completeness(roster: str) -> None:
    built = _drop(_odc(None, child=roster == "child", relative=roster == "relative"), CLOSURE[roster])
    acts = _complete(built)
    after = _run_acts(acts, f"{roster}-open", withhold=_withheld(built))
    assert _asks(after, "8812-6", f"Have you listed every {roster}")
    assert not _asks(after, "8812-6", Q_OD)


def test_rows_on_the_answered_path_are_published() -> None:
    rows = run("base")["rows"]
    for rule in ("form1040-line2a", "form1040-line12e", "ctc-sch8812-line-6", "odc-dependent-present",
                 "line2a-scope.no-f1099int-tax-exempt-resolved", "ctc.other-dependent-effective",
                 "f1098-scope.mortgage-statement-effective", "f1099int.b8-recorded-amount",
                 "odc.other-dependent-marked-rows"):
        assert rows[rule][0] == "published", rule
