"""Track 1 through live_coordinate_run and the saved page."""

from functools import cache
import copy
from pathlib import Path
from typing import Any

import pytest

from tests import core_v1, evidence_loader
from tests.helpers.current_core_upgrade import base_return, upgrade
from tools import recorded_replay as rr
from tools import reference_outputs as ro
from tools.sale_amounts_migration import migrate_recorded_acts

P0 = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/line10-both-questions-evidence/census.py"
)
P = "tax.us.2025."
LINE10 = P + "rule.schedule1-line10"
SECTION = "line-sch1-10"
ABSENCE = P + "schedule1-part1-scope.no-sch1-line3-business-effective"
ABSENCE_QUESTION = P + "schedule1-part1-scope.no-sch1-line3-business"
FAMILY = P + "f1099k"
UNEMPLOYMENT = P + "f1099g.1"
UNRESOLVED = FAMILY + ".unresolved"
K_QUESTION = FAMILY + ".source-closure"
UNRESOLVED_REASON = "The question regarding exclusive personal use has no current answer."
EMPTY = "synthetic/base/empty-withheld"
STUDENT_LOAN = "synthetic/student-loan/empty-withheld"
SLI_QUESTION = P + "f1098e.1.source-closure"


CORE = "v1"


def _adopt_v1(acts: rr.Acts, note: str) -> rr.Acts:
    """Append core v1 adoption without auto-completing intentionally withheld facts."""
    built = [copy.deepcopy(act) for act in acts if act.get("kind") != "package-adoption"]
    built.append({
        "schema": "act.v1",
        "act_id": f"demo.line10.adopt.{len(built):03d}",
        "kind": "package-adoption",
        "actor": ro.SCOPE_USER,
        "at": "2026-08-08T12:00:00Z",
        "committed_against": len(built),
        "payload": core_v1.adoption_payload(revision=len(built), scope=dict(ro.RUN_SCOPE), note=note),
    })
    for index, act in enumerate(built):
        act["committed_against"] = index
    return built


@cache
def _starts() -> dict[str, rr.Acts]:
    from tests.test_f1099k_personal_item_sale_track1 import Q5
    from tests.test_form_1099_k_income import _splice_many

    census: Any = evidence_loader.load(P0, "line10_live_census")
    census.CORE = CORE
    core = rr.resolve_core(CORE)

    h = rr._get_harness()
    base: rr.Acts = h.answer(h.opened(), **h.honest(set()))
    base = h.say(base, P + "f1099b.no-sale-box4-present", "no", "demo.l10bq.no-b")
    absence = [
        n for n in census.line10_rule(core)["selection"]["default"]["requires"]
        if n not in census.NOT_ABSENCE
    ]
    starts: dict[str, rr.Acts] = {}
    for k_name, (stmt, closed) in census.K_STATES.items():
        statements = [] if stmt is None else [(0.0, Q5 if stmt == "unsupported" else None)]
        for a_name in census.A_STATES:
            acts = copy.deepcopy(base)
            withhold: tuple[str, ...] = ()
            if a_name == "one-withheld":
                acts = [a for a in acts if census.ft(a) != census.ONE]
                withhold = (census.ONE,)
            elif a_name == "all-withheld":
                acts = [a for a in acts if census.ft(a) not in absence]
                withhold = tuple(absence)
            elif a_name == "one-no":
                for act in acts:
                    if census.ft(act) == census.ONE:
                        act["payload"]["finding"]["value"] = "no"
            spliced = upgrade(
                _splice_many(acts, statements=statements, closed=closed),
                complete=True,
                withhold=withhold,
            )
            starts[f"targeted/{k_name}/{a_name}"] = migrate_recorded_acts(spliced)

    prior = rr._module("l10_bcn_census", census.BCN)
    prior.CORE_VERSION = CORE
    base_v1 = base_return()
    sli_v1 = copy.deepcopy(base_v1)
    f1098e_h0 = next(
        act["payload"]["horizon_id"]
        for act in sli_v1
        if act["kind"] == "horizon-genesis" and act["payload"]["family"]["id"] == P + "f1098e.1"
    )
    lender_id = "demo.l10.sli.lender.0"
    stmt_id = "demo.l10.sli.stmt.0"
    h._add(sli_v1, "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": lender_id, "kind": "tax.us.student-loan-lender", "label": "Demo Lender"},
    })
    h._add(sli_v1, "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": stmt_id, "kind": "tax.us.1098e-statement", "label": "Demo 1098-E"},
    })
    h._add(sli_v1, "assertion", {
        "finding": h._attested(
            "demo.l10.f1098e.box2.0",
            f"{P}f1098e.box2-checked-authority|lender={lender_id},statement={stmt_id},tax-year=2025",
            False,
        ),
    })
    h._add(sli_v1, "member-transition", {
        "family": {"id": P + "f1098e.1", "version": "v1"},
        "scope": {"tax-year": h.YEAR, "subject": "demo.primary"},
        "successor": {"id": "demo.l10.f1098e.h1", "predecessor": f1098e_h0},
        "member": {
            "action": "assert",
            "finding": h._attested(
                "demo.l10.f1098e.box1.0",
                f"{P}f1098e.box1-student-loan-interest|lender={lender_id},statement={stmt_id},tax-year=2025",
                600.0,
            ),
        },
    })
    sli_v1 = upgrade(sli_v1, complete=False)
    for key, persona in ((EMPTY, base_v1), (STUDENT_LOAN, sli_v1)):
        starts[key] = prior.materialize(persona, prior.withhold(persona, "empty"))
    return starts


@cache
def _saved(core: str, case: str) -> dict[str, Any]:
    acts = _adopt_v1(_starts()[case], f"demo.line10.{case}")
    saved = rr.saved_output(core, acts, "demo.line10-both-questions.live")
    assert saved["outcome"] == "success", saved
    return saved


def _row(saved: dict[str, Any], rule: str) -> dict[str, Any]:
    row, = (row for row in saved["report"]["dispositions"] if row["artifact_id"] == rule)
    return dict(row)


def _missing(saved: dict[str, Any], rule: str = LINE10, *, code: str = "DEPENDENCY_ABSENT") -> list[str]:
    row = _row(saved, rule)
    assert row["disposition"] == "blocked"
    assert row["code"] == code
    return list(row["missing"])


def _resolved(saved: dict[str, Any], section_id: str) -> dict[str, Any]:
    section, = (section for section in saved["model"]["sections"] if section["id"] == section_id)
    return dict(section["resolved"])


def _questions(saved: dict[str, Any], section_id: str = SECTION) -> set[str]:
    groups = {group["id"]: group for group in saved["model"]["questionGroups"]}
    resolved = _resolved(saved, section_id)
    assert resolved["disposition"] == "blocked"
    return {
        groups[ref["groupId"]]["answerTarget"]["factTypeId"]
        for ref in resolved.get("questionRefs", [])
        if any(scope["status"] == "unanswered" for scope in ref["scopes"])
    }


def _sentences(saved: dict[str, Any]) -> set[str]:
    return {reason["sentence"] for reason in _resolved(saved, SECTION).get("reasons", [])}


@pytest.mark.parametrize("state", ["none-open", "open", "unresolved-open"])
def test_line10_asks_both_questions_with_open_1099k_family(state: str) -> None:
    case = f"targeted/{state}/one-withheld"
    saved = _saved(CORE, case)
    assert _missing(saved) == [ABSENCE, FAMILY]
    assert _questions(saved) == {ABSENCE_QUESTION, K_QUESTION}
    assert (UNRESOLVED_REASON in _sentences(saved)) == (state == "unresolved-open")


def test_empty_start_names_both_closures_in_declaration_order() -> None:
    saved = _saved(CORE, EMPTY)
    assert _missing(saved) == [
        P + "schedule1.line7-unemployment",
        P + "schedule1.line8b-gambling",
        P + "schedule1-part1-scope.no-sch1-line1-taxable-refunds-effective",
        P + "schedule1-part1-scope.no-sch1-line2a-alimony-effective",
        ABSENCE,
        P + "schedule1-part1-scope.no-sch1-line4-other-gains-effective",
        P + "schedule1-part1-scope.no-sch1-line5-rental-effective",
        P + "schedule1-part1-scope.no-sch1-line6-farm-effective",
        P + "w2g-scope.no-sch1-other-income-except-w2g-resolved",
        P + "schedule1-part1-scope.no-unemployment-repayment-effective",
        P + "schedule1-part1-scope.no-f1099g-box2-state-refund-effective",
        P + "schedule1-part1-scope.no-f1099g-other-payment-classes-effective",
        UNEMPLOYMENT,
        FAMILY,
    ]
    assert {ABSENCE_QUESTION, UNEMPLOYMENT + ".source-closure", K_QUESTION} <= _questions(saved)
    assert sum(group["answerTarget"]["factTypeId"] == K_QUESTION
               for group in saved["model"]["questionGroups"]) == 1


@pytest.mark.parametrize("state", ["none", "resolved", "unresolved"])
def test_confirmed_family_leaves_only_the_absence_input_on_the_row(state: str) -> None:
    saved = _saved(CORE, f"targeted/{state}/one-withheld")
    assert _missing(saved) == [ABSENCE]
    assert _questions(saved) == {ABSENCE_QUESTION}
    assert (UNRESOLVED_REASON in _sentences(saved)) == (state == "unresolved")


def test_unresolved_statement_requires_a_true_absence_guard() -> None:
    no = _saved(CORE, "targeted/unresolved/one-no")
    yes = _saved(CORE, "targeted/unresolved/answered")
    assert _row(no, LINE10)["disposition"] == "inapplicable"
    assert _resolved(no, SECTION)["disposition"] == "guard_inapplicable"
    assert _missing(yes) == [UNRESOLVED]
    assert UNRESOLVED_REASON in _sentences(yes)


@pytest.mark.parametrize("answer", ["answered", "one-no"])
def test_open_family_is_needed_for_either_absence_answer(answer: str) -> None:
    saved = _saved(CORE, f"targeted/open/{answer}")
    assert _missing(saved, code="SOURCE_SET_UNCLOSED") == [FAMILY]
    assert _questions(saved) == {K_QUESTION}


def test_sale_subtotal_names_the_closure_linked_on_schedule_d_line3() -> None:
    family = P + "f8949.no1099b-st"
    rule = P + "rule.f8949-no1099b-st-proceeds-subtotal"
    question = P + "f8949.no1099b-sold.source-closure"
    saved = _saved(CORE, EMPTY)
    assert _missing(saved, rule) == [family + ".member-validation", family]
    assert _questions(saved, "line-3-h") == {question}


@pytest.mark.parametrize("state", ["unresolved", "unresolved-open"])
def test_line10_preserves_closure_links_with_all_absence_answers_yes(state: str) -> None:
    census = evidence_loader.load(P0, "line10_live_census")
    acts = [
        act for act in _starts()[f"targeted/{state}/answered"]
        if census.ft(act) != UNEMPLOYMENT + ".source-closure"
    ]
    saved = rr.saved_output(CORE, _adopt_v1(acts, "demo.line10.open-unemployment"), "demo.line10.open-unemployment")
    assert saved["outcome"] == "success", saved
    missing = _missing(saved)
    assert UNRESOLVED not in missing
    assert UNRESOLVED_REASON in _sentences(saved)
    expected = {UNEMPLOYMENT + ".source-closure"}
    if state == "unresolved-open":
        expected |= {K_QUESTION}
    assert expected <= _questions(saved)


def test_covered_wash_sale_keeps_the_original_subtotal_and_admission_codes() -> None:
    h = rr._get_harness()
    acts = h.sale(
        h.opened(), "w", "st", proceeds=1000, basis=2000, wash=20,
        tag="demo.line10.covered-wash-basis-unreported", basis_reported_to_irs="no",
    )
    acts = migrate_recorded_acts(
        upgrade(h.answer(acts, **h.honest({"w"}, loss=True, new_questions=False)), complete=False)
    )
    saved = rr.saved_output(CORE, acts, "demo.line10.covered-wash")
    assert saved["outcome"] == "success", saved
    rules = [
        *(P + f"rule.f1099b-covered-w-st-{column}-subtotal" for column in ("proceeds", "basis", "adjustment")),
        P + "rule.f1099b.covered-w-st-txn.admission-check",
    ]
    expected_missing = [
        P + "f1099b.covered-w-st.member-validation",
        P + "f1099b.covered-w-st",
    ]
    for rule in rules:
        assert _missing(saved, rule) == expected_missing, rule


def test_student_loan_closure_is_a_new_page_question_with_one_card() -> None:
    saved = _saved(CORE, STUDENT_LOAN)
    rule = P + "rule.sli-worksheet"
    assert _missing(saved, rule) == [
        "filing_status",
        P + "income.total-income",
        P + "schedule1-adjustments-scope.no-line11-educator-effective",
        P + "schedule1-adjustments-scope.no-line12-business-expenses-effective",
        P + "schedule1-adjustments-scope.no-line13-hsa-effective",
        P + "schedule1-adjustments-scope.no-line14-moving-effective",
        P + "schedule1-adjustments-scope.no-line15-deductible-se-effective",
        P + "schedule1-adjustments-scope.no-line16-se-retirement-effective",
        P + "schedule1-adjustments-scope.no-line17-se-health-effective",
        P + "schedule1-adjustments-scope.no-line18-penalty-effective",
        P + "schedule1-adjustments-scope.no-line19-alimony-paid-effective",
        P + "schedule1-adjustments-scope.no-line20-ira-deduction-effective",
        P + "schedule1-adjustments-scope.no-line23-archer-msa-effective",
        P + "schedule1-adjustments-scope.no-line25-other-adjustments-effective",
        P + "sli-scope.legally-obligated-for-interest-effective",
        P + "income-exclusions.no-form-2555-effective",
        P + "income-exclusions.no-form-4563-effective",
        P + "income-exclusions.no-excluded-puerto-rico-income-effective",
        P + "sli-scope.not-claimed-as-dependent-effective",
        P + "f1098e.1",
    ]
    groups = saved["model"]["questionGroups"]
    assert sum(group["answerTarget"]["factTypeId"] == SLI_QUESTION for group in groups) == 1
    assert SLI_QUESTION in _questions(saved, "line-11a")
