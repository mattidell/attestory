"""Seven distinct lists, once each on core v1 through the saved model.

Stage 2A-3 runs these cases on core v1 and pins the expected Exception 1
question wording, no-answer explanations, and Schedule D boundary questions
directly here (never reading expected wording back out of current content).

Measured reason for the live marker: this module's seven distinct saved-model
cases measured 18.75–19.68 s per call at standard xdist concurrency, above
the 3.0 s fast-lane budget. Each case calls
live_coordinate_run and the real presentation projection.
Expected names are computed from the input findings, never the run result.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from tests import evidence_loader

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
MILESTONES = REPO / "docs/phases/engine-breadth/milestones"
EVIDENCE = MILESTONES / "line16-names-evidence"
BNQ = MILESTONES / "blocked-names-question-evidence"
P = "tax.us.2025."
EXC = tuple(P + name for name in (
    "exception1.only-box2a-capital-gains", "exception1.no-capital-losses",
    "exception1.no-qof-deferral", "exception1.no-boxes-2b-2c-2d",
))
FOUR = tuple(P + name for name in (
    "f1099b.noncovered-sold.source-closure", "f8949.no1099b-sold.source-closure",
    "schedule-d-boundary.no-form8949-sources", "schedule-d-boundary.sale-needs-other-adjustment",
))
FIELDS = ("form1040.line-16", "form1040.line-20", "form1040.line-7a")
CASES = ("one", "two", "four", "correct-one", "personal-loss", "boundary-unanswered", "computing")
Acts = list[dict[str, Any]]

# Pinned expected question and answer-explanation wording (independent of
# current content files so wording regressions fail here).
EXPECTED_QUESTIONS: dict[str, str] = {
    EXC[0]: (
        "Is it true that you had no capital gains or losses in 2025 other than capital gain "
        "distributions in box 2a of Form 1099-DIV, and that you had no sale in 2025 of "
        "stock, bonds, funds or other property that you must report on Form 8949 or "
        "Schedule D (even one with no gain or loss)? Sales inside an IRA or 401(k) do not "
        "count, and neither does a loss on a personal item unless you received a Form "
        "1099-S for it or you report it on Form 8949."
    ),
    EXC[1]: (
        "Is it true that you had no capital losses in 2025 "
        "(for example, no loss from selling stock, funds or other property)?"
    ),
    EXC[2]: (
        "Is it true that you did not defer any capital gain in 2025 "
        "by investing in a qualified opportunity fund?"
    ),
    EXC[3]: (
        "Is it true that none of your 2025 Forms 1099-DIV or substitute statements "
        "shows an amount in box 2b, 2c or 2d?"
    ),
    FOUR[0]: "Did you sell any securities whose basis was not reported to the IRS?",
    FOUR[1]: "Did you sell any stocks or other securities for which you did not receive a Form 1099-B or substitute statement, "
    "or any personal items for more than you paid (leave out a personal item you sold at a loss, "
    "which can't be deducted)?",
    FOUR[2]: "Is it true that you had no transaction or adjustment to report on Form 8949?",
    FOUR[3]: (
        "Does any of your sales need an adjustment on Form 8949 other than a wash-sale loss or a "
        "correction of the cost shown on a Form 1099-B? You need one, for example, for the untaxed part "
        "of the gain on a home sale you have to report, gain you put off by buying a replacement that "
        "qualifies, a sale you report for someone else, selling costs a Form 1099-B left out, or a loss "
        "you can't deduct because you sold to a relative."
    ),
}

EXPECTED_NO_EXPLANATIONS: dict[str, str] = {
    EXC[0]: (
        "You answered no to the question about capital gains and sales other than box 2a "
        "of Form 1099-DIV, so you must file Schedule D. If that is wrong, change your answer. "
        "If it is right, record each sale you must report; if you have no sale to record, "
        "this calculation does not cover your return."
    ),
    EXC[1]: (
        "You answered no to the question about capital losses, so you must file Schedule D. "
        "If that is wrong, change your answer. If it is right, record each sale you must "
        "report; if you have no sale to record, this calculation does not cover your return."
    ),
    EXC[2]: (
        "You answered no to the question about deferring a gain in a qualified opportunity "
        "fund, so you must file Form 8949 and Schedule D. If that is wrong, change your "
        "answer. If it is right, this calculation does not cover your return."
    ),
    EXC[3]: (
        "You answered no to the question about boxes 2b, 2c and 2d of Form 1099-DIV, so you "
        "must file Schedule D. If that is wrong, change your answer. If it is right, this "
        "calculation does not cover your return."
    ),
    FOUR[2]: (
        "You said you have a transaction or adjustment to report on Form 8949. If that is wrong, "
        "change your answer. If it is right, record the sale it is for. A sale whose basis the "
        "broker reported to the IRS, with nothing to adjust, goes straight on Schedule D here, so "
        "it does not need Form 8949."
    ),
}


def _harness() -> Any:
    # Bind legacy bare-name siblings by exact path before loading their parent.
    # An unrelated evidence directory first on PYTHONPATH cannot replace them.
    evidence_loader.load(BNQ / "common.py", "common")
    evidence_loader.load(BNQ / "probe.py", "probe")
    return evidence_loader.load(MILESTONES / "sale-family-audit-evidence/audit_harness.py", "l16_v1_harness")


def _probe() -> Any:
    _harness()
    return evidence_loader.load(BNQ / "probe.py", "l16_v1_bnq_probe")


def _findings(acts: Acts, fact: str) -> list[dict[str, Any]]:
    return [f for act in acts if isinstance(f := (act.get("payload") or {}).get("finding"), dict)
            and str(f.get("fact_id", "")).startswith(fact + "|")]


def _failed(acts: Acts) -> list[str]:
    current = {fact: _findings(acts, fact)[-1]["value"] for fact in EXC}
    assert set(current.values()) <= {"yes", "no"}
    return [fact for fact in EXC if current[fact] == "no"]


def _fixture(case: str) -> Acts:
    h, probe = _harness(), _probe()
    if case == "personal-loss":
        acts = cast(Acts, probe.personal_loss_8949())
    else:
        acts = cast(Acts, probe.empty(exc1_only_2a="yes", exc1_no_losses="yes"))
        mask = {"one": 1, "two": 3, "four": 15, "correct-one": 3, "boundary-unanswered": 1, "computing": 0}[case]
        for i, fact in enumerate(EXC):
            acts = h.say(acts, fact, "no" if mask & (1 << i) else "yes", "l16v1." + case + "." + str(i))
        if case == "correct-one":
            # Preserve the old no and append the actual correction to the same fact.
            previous = _findings(acts, EXC[1])[-1]
            h._add(acts, "assertion", {"finding": h._attested("demo.l16v1.correct-loss", previous["fact_id"], "yes")})
            assert [f["value"] for f in _findings(acts, EXC[1])] == ["no", "yes"]
        if case == "boundary-unanswered": acts = h.strip(acts, FOUR[2])
    for fact in (P + "taxpayer-over-65", P + "taxpayer-blind"):
        acts = h.say(acts, fact, False, "l16v1." + case + "." + fact.removeprefix(P))
    return cast(Acts, h.renumber(acts))


@pytest.fixture(scope="module")
def act_lists() -> dict[str, Acts]:
    cases = {case: _fixture(case) for case in CASES}
    digests = {hashlib.sha256(json.dumps(acts, sort_keys=True).encode()).hexdigest() for acts in cases.values()}
    assert len(digests) == len(CASES)
    return cases


def _run(
    acts: Acts, case: str, root: Path, *, withhold: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    h = _harness()
    core = h.V81
    assert core.loader_from is None
    for fact in withhold:
        assert _findings(acts, fact) == []
    finished = h._handover(h._finish(copy.deepcopy(acts), package_path=core.package_path,
        package_version=core.version, release_path=core.release_path,
        release_version=core.release_version, note="demo.l16v1." + case,
        withhold=withhold), surface=core.surface(), reconfirm=True)
    for fact in withhold:
        assert _findings(finished, fact) == []
    cap = h.WorkspaceCapability(root / "L")
    outcome = live_coordinate_run(cap, repo_root=REPO, authoritative_acts=finished,
        workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
        scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id="demo.l16v1." + case,
        governance_pins=[], surface=core.surface(), output_name="out.json")
    assert outcome.refusal is None
    assert outcome.output_path is not None and outcome.presentation_path is not None
    report = cast(dict[str, Any], json.loads(outcome.output_path.read_text()))
    assert report["stop_reason"] == "saturated"
    model = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text()))
    return model, report


def _section(model: dict[str, Any], field: str) -> dict[str, Any]:
    return next(cast(dict[str, Any], section) for section in model["sections"] if section["field"]["id"] == P + field)


def _sentences(section: dict[str, Any]) -> list[str]:
    return [reason["sentence"] for reason in section["resolved"].get("reasons", [])]


def _questions(names: list[str], acts: Acts) -> list[str]:
    """Pinned expected question sentences, plus the no-answer explanation for any "no" answer."""
    sentences = [EXPECTED_QUESTIONS[name] for name in names]
    for name in names:
        answers = _findings(acts, name)
        if answers and answers[-1]["value"] == "no" and name in EXPECTED_NO_EXPLANATIONS:
            sentences.append(EXPECTED_NO_EXPLANATIONS[name])
    return sorted(sentences)


def _states(model: dict[str, Any]) -> dict[str, Any]:
    return {section["field"]["id"].removeprefix(P): {
        "disposition": section["resolved"]["disposition"], "value": section["resolved"].get("value"),
        "sentences": _sentences(section)} for section in model["sections"]}


@pytest.mark.parametrize("case", CASES)
def test_current_core_names_from_current_facts_once(case: str, act_lists: dict[str, Acts], tmp_path: Path) -> None:
    acts = act_lists[case]
    expected = _failed(acts)
    if case in ("one", "two", "four", "correct-one"):
        wanted = {"one": [EXC[0]], "two": list(EXC[:2]), "four": list(EXC), "correct-one": [EXC[0]]}[case]
        assert expected == wanted
    withhold = (FOUR[2],) if case == "boundary-unanswered" else ()
    model, report = _run(acts, case, tmp_path, withhold=withhold)
    if case == "computing":
        assert expected == []
        before = json.loads((EVIDENCE / "track0b-neighbours.json").read_text())["before"]
        fields = before["cases"]["no-schedule-d/single"]["fields"]
        frozen = {name: {"disposition": before["field_states"][index]["disposition"],
                         "value": before["field_states"][index]["value"],
                         "sentences": [r["sentence"] for r in before["field_states"][index]["reasons"]]}
                  for name, index in fields.items()}
        # Stage 2B-1c: on a childless return, Schedule 8812 line 18a stops at line 16b == 0
        # and publishes 0, so line 20 is computed_zero (0) rather than 7,125.
        frozen["form.sch8812.line-20"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        # One list of children: confirming it is what proves lines 6 and 7 zero.
        for line in ("line-6", "line-7"):
            frozen[f"form.sch8812.{line}"]["disposition"] = "closure_backed_zero"
        # Schedule 1 line 1 has been on the page since a state tax refund could be settled, and
        # the rest since the person lists or enters their amounts.
        for line in ("1", "8c", "8g", "8h", "8i", "8j", "8r", "8z", "9", "11", "12", "13", "14", "18", "20", "23", "25"):
            frozen[f"schedule1.line-{line}"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        for field in ("schedule3.line-5a", "form5695.line-16", "schedule2.line-2", "form1040.line-17"):
            frozen[field] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        for line in ("13", "21", "30", "38"):
            frozen[f"schedule1a.line-{line}"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        frozen["form1040.line-18"] = frozen["form1040.line-16"]
        frozen["form1040.line-29"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        for line in ("1b", "1e", "1h"):
            frozen[f"form1040.line-{line}"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        frozen["form1040.line-1z"] = frozen["form1040.line-1a"]
        for line in ("2", "3", "4", "5b", "9", "10", "11", "15"):
            frozen[f"schedule3.line-{line}"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        # Nothing was sold.
        for line in ("1a", "1b", "2", "8a", "8b", "9"):
            frozen[f"schedule-d.line-{line}"]["disposition"] = "computed_zero"
        # Three other taxes are worked out.
        frozen["schedule2.line-8"] = {"disposition": "closure_backed_zero", "value": 0, "sentences": []}
        # Nothing came out of an IRA, and no pension was paid.
        frozen["form1040.line-4a"] = {"disposition": "guard_inapplicable", "value": None, "sentences": []}
        frozen["form1040.line-5a"] = {"disposition": "guard_inapplicable", "value": None, "sentences": []}
        frozen["form1040.line-5b"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        for line in ("11", "12", "21"):
            frozen[f"schedule2.line-{line}"] = {"disposition": "computed_zero", "value": 0, "sentences": []}
        # With nobody listed there is no credit, whatever the tax is.
        for field in ("form.sch8812.line-14", "form.sch8812.line-17", "form1040.line-19"):
            frozen[field] = {"disposition": "closure_backed_zero", "value": 0, "sentences": []}
        assert json.dumps(_states(model), sort_keys=True) == json.dumps(frozen, sort_keys=True)
        assert _section(model, "form1040.line-16")["resolved"]["value"] == 3875
        return
    if case == "personal-loss":
        expected = [*expected, FOUR[2]]  # the person said something goes on Form 8949 too
    asked = [FOUR[3]] if case == "personal-loss" else [FOUR[2]] if case == "boundary-unanswered" else expected
    if case == "personal-loss": assert _findings(acts, FOUR[2])[-1]["value"] == "no"
    if case == "boundary-unanswered": assert _findings(acts, FOUR[2]) == []
    for field in FIELDS:
        section = _section(model, field)
        assert section["resolved"]["disposition"] == "blocked"
        # Line 16 names what the person said, line 7a what it waits for, and line 20 rests on both.
        names = {"form1040.line-7a": asked, "form1040.line-16": expected}.get(field, list(dict.fromkeys([*asked, *expected])))
        assert sorted(_sentences(section)) == _questions(names, acts), field
    if case == "boundary-unanswered":
        line16_row = next(r for r in report["dispositions"] if r["artifact_id"] == P + "rule.form1040-line16")
        assert (line16_row["disposition"], line16_row["code"], line16_row["missing"]) == ("blocked", "DEPENDENCY_ABSENT", expected)
        pref_row = next(r for r in report["dispositions"] if r["artifact_id"] == P + "rule.selected-preferential-base")
        assert (pref_row["disposition"], pref_row["code"], pref_row["missing"]) == (
            "blocked",
            "DEPENDENCY_ABSENT",
            [P + "schedule-d.line-16", P + "schedule-d.line-15", P + "schedule-d.line-3", P + "schedule-d.line-10"],
        )
    elif case != "personal-loss":
        for artifact in ("form1040-line16", "selected-preferential-base"):
            row = next(r for r in report["dispositions"] if r["artifact_id"] == P + "rule." + artifact)
            assert (row["disposition"], row["code"], row["missing"]) == ("blocked", "DEPENDENCY_ABSENT", expected)
