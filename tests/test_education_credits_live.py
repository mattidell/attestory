"""Education credits (Form 8863): what each student's costs come to, and how much is paid back.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

F = "form8863."
S = F + "student."
TUITION, GRANTS, LIVING, HELP, BOOKS = (S + name for name in (
    "tuition", "scholarships", "scholarships-for-other-costs", "other-tax-free-help", "materials"))
TAXABLE = "schedule1.taxable-scholarships"
EARLY, HALF, FOUR, DRUG = (S + name for name in (
    "in-first-four-years", "half-time-in-a-program", "credit-claimed-four-years", "drug-conviction"))
EARNED_HALF, ORPHAN, STUDENT = F + "earned-half-of-support", F + "no-living-parent", F + "full-time-student"
CLAIMABLE, NOT_CLAIMED = "standard-deduction.can-be-claimed-as-dependent", "sli-scope.not-claimed-as-dependent"
Model = dict[str, Any]
Student = dict[str, Any]


def _student(cost: float, early: str | None = "yes", grants: float | None = 0, living: float | None = 0,
             **more: Any) -> Student:
    chosen = {LIVING: living} if grants and living is not None else {}
    return {**chosen, TUITION: cost, GRANTS: grants, EARLY: early, **{S + name.replace("_", "-"): value for name, value in more.items()}}


def _model(wages: int, students: tuple[Student, ...], answers: dict[str, Any] | None = None, *,
           status: str = "single", born: str | None = "1985-06-15",
           children: tuple[str, ...] = (), claimed: str = "yes",
           aged: bool = True, everyone: bool = False, ask_income: bool = False) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    for index, student in enumerate(students):
        who = {"student": r.entity(f"student-{index}", "college-student", f"Demo student {index}")}
        for fact, value in student.items():
            if fact == TUITION:
                r.member("form8863.student-roster", fact, who, value)
            elif value is not None:
                r.answer(fact, value, who)
    if everyone:
        r.none("form8863.student-roster")
    for index, date in enumerate(children):
        who = {"child": r.entity(f"child-{index}", "eic-child", f"Demo child {index}")}
        r.member("eic.child-roster", "eic.child.relationship", who, "yes")
        r.answer(*(("ctc.child.under-17", date) if date in ("yes", "no") else ("birth-date.child", date)), who)
        r.answer("ctc.child.claimed-as-dependent", claimed, who)
        if aged:
            r.answer("eic.child.age", "yes", who)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    if born:
        r.answer("birth-date.taxpayer", born)
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in {**({} if ask_income else {TAXABLE: 0}), **(answers or {})}.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "says": [reason["sentence"] for reason in found.get("reasons", ())]}


def _both(model: Model) -> tuple[Any, Any]:
    """Form 1040 line 29, which is paid back, and Schedule 3 line 3."""
    return _line(model, "form1040.line-29")["value"], _line(model, "schedule3.line-3")["value"]


def _assumed(model: Model) -> set[str]:
    return {item["source"].removeprefix(P).partition("|")[0] for node in model["assumptionTree"]["nodes"].values()
            for item in node["assumed"] if F in item["source"] or NOT_CLAIMED in item["source"]}


@pytest.mark.parametrize(("cost", "refunded", "nonrefundable"), [
    (0, 0, 0), (700, 280, 420), (2000, 800, 1200), (3000, 900, 1350), (4000, 1000, 1500), (9000, 1000, 1500),
])
def test_a_student_in_the_first_four_years(cost: int, refunded: int, nonrefundable: int) -> None:
    assert _both(_model(60000, (_student(cost),))) == (refunded, nonrefundable)


def test_each_student_is_figured_alone_and_the_others_share_one_limit() -> None:
    assert _both(_model(60000, (_student(4000), _student(4000)))) == (2000, 3000)
    assert _both(_model(60000, (_student(6000, "no"), _student(7000, "no")))) == (0, 2000)
    assert _both(_model(60000, (_student(4000), _student(3000, "no")))) == (1000, 2100)


@pytest.mark.parametrize("fails", [
    {"half_time_in_a_program": "no"}, {"credit_claimed_four_years": "yes"}, {"drug_conviction": "yes"},
])
def test_a_student_who_fails_another_test_still_counts_for_lifetime_learning(fails: dict[str, Any]) -> None:
    assert _both(_model(60000, (_student(4000, **fails),))) == (0, 800)


@pytest.mark.parametrize(("wages", "status", "credits"), [
    (80000, "single", (1000, 1500)), (85000, "single", (500, 750)), (89999, "single", (0, 0)), (90000, "single", (0, 0)),
    (160000, "married_filing_jointly", (1000, 1500)), (170000, "married_filing_jointly", (500, 750)),
    (60000, "married_filing_separately", (0, 0)),
])
def test_income_and_filing_status_limit_both_parts(wages: int, status: str, credits: tuple[int, int]) -> None:
    assert _both(_model(wages, (_student(4000),), status=status)) == credits


def test_nothing_is_asked_or_assumed_when_income_allows_no_credit() -> None:
    model = _model(95000, (_student(4000, None, None),), born="2004-06-15")
    assert _both(model) == (0, 0)
    assert _assumed(model) == set()


def test_the_refundable_part_is_paid_with_no_tax_left() -> None:
    assert _both(_model(9000, (_student(4000),))) == (1000, 0)


def test_what_is_assumed_about_a_student() -> None:
    first = {HALF, FOUR, DRUG, HELP, NOT_CLAIMED, F + "american-opportunity-denied-before"}
    assert _assumed(_model(60000, (_student(4000),))) == first
    assert _assumed(_model(60000, (_student(3999),))) == first | {BOOKS}
    assert _assumed(_model(60000, (_student(9000, grants=5000),))) == first
    assert _assumed(_model(60000, (_student(4000, "no"),))) == {HELP, NOT_CLAIMED}


def test_whether_a_student_is_in_the_first_four_years_is_asked() -> None:
    for students, who in (((_student(4000, None),), 0), ((_student(4000), _student(3000, None)), 1)):
        model = _model(60000, students)
        [resolved] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + "form1040.line-29"]
        [reason] = resolved["reasons"]
        assert reason["sentence"].startswith("At the start of 2025, was this student still in the first four years")
        assert reason["memberLabel"] == f"Demo student {who}"


def test_scholarships_are_asked_about_first() -> None:
    model = _model(60000, (_student(4000, None, None),))
    for line in ("form1040.line-29", "schedule3.line-3"):
        assert _line(model, line)["says"][0].startswith("How much did this student get in scholarships and grants")


CHOICE = "How much of this student's scholarships and grants do you count"


@pytest.mark.parametrize(("student", "asked"), [
    (_student(5000, grants=5000, living=None), True),
    (_student(9000, grants=5001, living=None), True),
    (_student(9000, grants=5000, living=None), False),             # $4,000 is left, all the larger credit counts
    (_student(9000, "no", grants=5000, living=None), True),
    (_student(15000, "no", grants=5000, living=None), False),      # and $10,000 for the other
    (_student(5000, grants=0, living=None), False),
    (_student(3000, grants=1000, living=None, materials=2000), False),
    (_student(3000, grants=1000, living=None, materials=1999), True),
])
def test_the_choice_about_a_scholarship_is_asked_only_when_it_can_matter(student: Student, asked: bool) -> None:
    model = _model(60000, (student,))
    assert LIVING not in _assumed(model)
    says = _line(model, "schedule3.line-3")["says"]
    assert says[0].startswith(CHOICE) if asked else says == []


@pytest.mark.parametrize(("student", "credits"), [
    (_student(9000, grants=5000), (1000, 1500)),
    (_student(5000, grants=4000), (400, 600)),
    (_student(5000, None, 5000), (0, 0)),                                                 # nothing left: no more questions
    (_student(5000, None, 7000), (0, 0)),
    (_student(5000, grants=7000, living=6000), (1000, 1500)),       # it paid for room and board
    (_student(5000, grants=1000, other_tax_free_help=3000), (400, 600)),
    (_student(5000, "no", 1000, materials=900), (0, 800)),                                # books count for one credit only
    (_student(1000, materials=600), (640, 960)),
    (_student(5000, grants=5500, materials=600), (40, 60)),                               # books are paid for last
    (_student(0, materials=600), (240, 360)),
    (_student(0, "no", materials=600), (0, 0)),
])
def test_what_is_left_after_tax_free_help(student: Student, credits: tuple[int, int]) -> None:
    assert _both(_model(60000, (student,))) == credits


OFF = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "children-and-dependents", "value": "off"}]}}


def test_course_materials_are_not_asked_about_past_the_first_four_years() -> None:
    """With nothing assumed, tuition and tax-free help are all the lifetime learning credit needs."""
    def model(tuition: float, grants: float) -> Model:
        student = _student(tuition, "no", grants, other_tax_free_help=0)
        return _model(60000, (student,), {**OFF, NOT_CLAIMED: "yes"})

    assert _both(model(4000, 0)) == (0, 800)
    assert _both(model(4000, 4000)) == (0, 0)
    assert _both(model(0, 0)) == (0, 0)


def test_a_filer_someone_else_claims_is_asked_nothing_about_students() -> None:
    claimed = {CLAIMABLE: "yes", NOT_CLAIMED: "no"}
    unlisted = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "form8863.student-roster", "value": "off"}]}}
    assert _both(_model(60000, (_student(0, None, None),), {**claimed, **OFF})) == (0, 0)
    assert _both(_model(60000, (_student(4000, None, None),), {**claimed, **unlisted})) == (0, 0)


def test_more_scholarship_spent_on_other_costs_than_there_was_is_a_contradiction() -> None:
    found = _line(_model(60000, (_student(5000, grants=1000, living=1200),)), "form1040.line-29")
    assert found["value"] is None and len(found["says"]) == 2
    assert _both(_model(60000, (_student(4000, scholarships_for_other_costs=500),))) == (None, None)


def test_a_student_nothing_was_paid_for_is_not_asked_about() -> None:
    assert _both(_model(60000, (_student(0, None, None),))) == (0, 0)
    assert _assumed(_model(60000, (_student(0),))) == {BOOKS}
    assert _both(_model(60000, (_student(4000), _student(0, None, None)))) == (1000, 1500)


def test_someone_claimed_by_another_person_gets_no_credit() -> None:
    waiting = _model(60000, (_student(4000),), {CLAIMABLE: "yes"})
    assert _line(waiting, "schedule3.line-3")["says"][0].startswith("Is someone else claiming you")
    assert _assumed(waiting) == set()
    claimed = _model(60000, (_student(4000, None, None),), {CLAIMABLE: "yes", NOT_CLAIMED: "no"})
    assert _both(claimed) == (0, 0) and _assumed(claimed) == set()
    assert _both(_model(60000, (_student(4000),), {CLAIMABLE: "yes", NOT_CLAIMED: "yes"})) == (1000, 1500)


@pytest.mark.parametrize(("born", "answers", "refunded"), [
    ("2002-01-01", {}, 1000),                                         # 24 at the end of the year
    ("2002-01-02", {EARNED_HALF: "yes"}, 1000),
    ("2002-01-02", {EARNED_HALF: "no", STUDENT: "no"}, 1000),
    ("2002-01-02", {EARNED_HALF: "no", STUDENT: "yes"}, 0),
    ("2002-01-02", {EARNED_HALF: "no", STUDENT: "yes", ORPHAN: "yes"}, 1000),
    ("2007-01-01", {EARNED_HALF: "no", STUDENT: "no"}, 1000),    # 19
    ("2007-01-02", {EARNED_HALF: "no", STUDENT: "no"}, 0),       # 18: a student or not
    ("2008-01-01", {EARNED_HALF: "yes"}, 1000),
    ("2008-01-02", {EARNED_HALF: "yes"}, 0),                          # under 18 whatever they earned
    ("2008-01-02", {ORPHAN: "yes"}, 1000),
])
def test_someone_under_24_may_only_use_the_credit_against_tax(born: str, answers: dict[str, str], refunded: int) -> None:
    assert _both(_model(60000, (_student(4000),), answers, born=born)) == (refunded, 2500 - refunded)


def test_the_questions_for_someone_under_24_come_one_at_a_time() -> None:
    def asks(answers: dict[str, str], born: str | None = "2004-06-15") -> str:
        return str(_line(_model(60000, (_student(4000),), answers, born=born), "form1040.line-29")["says"][0])

    assert asks({}).startswith("Was what you earned from work in 2025 at least half")
    assert asks({EARNED_HALF: "no"}).startswith("Were you a full-time student")
    assert asks({}, None) == "What is your date of birth?"
    assert _both(_model(60000, (_student(4000),), status="married_filing_jointly", born="2004-06-15")) == (1000, 1500)


@pytest.mark.parametrize("students", [(), (_student(4000),)])
def test_a_list_not_known_to_be_complete_is_asked_about(students: tuple[Student, ...]) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "form8863.student-roster", "value": "off"}]}}
    for line in ("form1040.line-29", "schedule3.line-3"):
        assert _line(_model(60000, students, off), line)["says"][0].startswith("Have you listed everyone on your 2025 return")
    assert _both(_model(95000, students, off)) == (0, 0)


EVERYONE = "Have you listed everyone on your 2025 return who was in college"


@pytest.mark.parametrize(("born", "asked"), [
    ("2008-01-02", False), ("2008-01-01", True), ("2006-03-01", True), ("2002-01-01", True), ("2001-12-31", False),
])
def test_college_costs_are_asked_about_for_a_claimed_child_of_18_to_23(born: str, asked: bool) -> None:
    model = _model(60000, (), children=(born,))
    for line in ("form1040.line-29", "schedule3.line-3"):
        found = _line(model, line)
        if asked:
            assert found["value"] is None and found["says"][0].startswith(EVERYONE)
        else:
            assert found == {"value": 0, "says": []}


def test_college_costs_are_not_asked_about_once_they_are_settled() -> None:
    grown = "2006-03-01"
    assert _both(_model(60000, (_student(4000),), children=(grown,))) == (1000, 1500)
    assert _both(_model(60000, (_student(0, None, None),), children=(grown,))) == (0, 0)
    assert _both(_model(60000, (), children=(grown,), everyone=True)) == (0, 0)


def test_college_costs_are_not_asked_about_when_they_cannot_matter() -> None:
    grown = "2006-03-01"
    assert _both(_model(95000, (), children=(grown,))) == (0, 0)
    assert _both(_model(60000, (), children=(grown,), status="married_filing_separately")) == (0, 0)
    assert _both(_model(60000, (), children=(grown,), claimed="no")) == (0, 0)
    assert _both(_model(60000, (), children=("yes",))) == (0, 0)
    for aged in (True, False):
        assert _both(_model(60000, (), {CLAIMABLE: "yes", NOT_CLAIMED: "no"}, children=(grown,), aged=aged)) == (0, 0)


def test_a_child_without_a_birth_date_does_not_hold_up_the_question() -> None:
    """``"no"`` answers whether the child was under 17, with no birth date recorded."""
    for children in (("no",), ("2006-03-01", "no"), ("2015-03-01", "no")):
        assert _line(_model(60000, (), children=children), "form1040.line-29")["says"][0].startswith(EVERYONE)


INCOME = "How much of your scholarships and fellowship grants for 2025 is taxable"


@pytest.mark.parametrize(("student", "asked"), [
    (_student(4000, "no", 4000), False),
    (_student(4000, "no", 4001), True),
    (_student(4000, "no", 4500, materials=500), False),            # course materials are a tax-free use too
    (_student(4000, "no", 4501, materials=500), True),
    (_student(4000, "no", 1000, living=1), True),
    (_student(4000, "no", 1000, other_tax_free_help=3000), False),
    (_student(4000, "no", 1000, other_tax_free_help=3001), True),  # an employer paid for the same costs
    (_student(4000, "no", 0, other_tax_free_help=5000), False),
    (_student(4000, "no", None, living=None), False),              # nothing said about scholarships yet
])
def test_a_scholarship_that_is_income_is_asked_about(student: Student, asked: bool) -> None:
    waiting = _line(_model(60000, (student,), ask_income=True), "schedule1.line-8r")
    if asked:
        assert waiting["value"] is None and waiting["says"][0].startswith(INCOME)
        assert _line(_model(60000, (student,)), "form1040.line-8") == {"value": 0, "says": []}
    else:
        assert waiting == {"value": 0, "says": []}


def test_one_student_with_income_is_enough_to_ask() -> None:
    """Another student's course materials, which are not assumed here, do not come first."""
    students = (_student(4000, "no", 5000), _student(4000, "no", 1000, living=100))
    says = _line(_model(60000, students, OFF, ask_income=True), "schedule1.line-8r")["says"]
    assert len(says) == 1 and says[0].startswith(INCOME)


def test_a_taxable_scholarship_is_income_whatever_the_credits_do() -> None:
    model = _model(95000, (_student(4000, None, 9000, living=None),), {TAXABLE: 5000})
    assert [_line(model, line)["value"] for line in ("schedule1.line-8r", "schedule1.line-10", "form1040.line-8", "form1040.line-11a")] \
        == [5000, 5000, 5000, 100000]
    [schedule] = [a["resolved"] for a in model["attachments"] if a["id"] == P + "rule.attachment.schedule-1"]
    assert schedule["disposition"] == "published"


def test_no_taxable_scholarship_is_assumed_on_record() -> None:
    model = _model(60000, (), ask_income=True)
    assumed = {item["source"] for node in model["assumptionTree"]["nodes"].values() for item in node["assumed"]}
    assert any(TAXABLE in source for source in assumed)
    assert _line(model, "schedule1.line-8r") == {"value": 0, "says": []}


@pytest.mark.parametrize(("wages", "scholarship", "deduction"), [(0, 5000, 5450), (3000, 5000, 8450), (0, 0, 1350)])
def test_a_taxable_scholarship_is_earned_for_a_dependents_standard_deduction(wages: int, scholarship: int, deduction: int) -> None:
    model = _model(wages, (), {CLAIMABLE: "yes", TAXABLE: scholarship}, born="2004-06-15")
    assert _line(model, "form1040.line-12e")["value"] == deduction


@pytest.mark.parametrize("said", [
    {TAXABLE: 1500}, {STUDENT: "yes"}, {"form8880.taxpayer-not-student": "no"},
])
def test_an_answer_that_says_the_person_was_in_college_asks_who_was(said: dict[str, Any]) -> None:
    line = _line(_model(60000, (), said), "form1040.line-29")
    assert line["value"] is None and line["says"][0].startswith(EVERYONE)
    assert _both(_model(60000, (), said, everyone=True)) == (0, 0)
    # A listed student answers it, and there is no credit over the income limit.
    assert _both(_model(60000, (_student(0, None, None),), said)) == (0, 0)
    assert _both(_model(95000, (), said)) == (0, 0)


def test_a_spouses_answer_counts_only_on_a_joint_return() -> None:
    said = {"form8880.spouse-not-student": "no"}
    assert _both(_model(60000, (), said)) == (0, 0)
    assert _line(_model(60000, (), said, status="married_filing_jointly"), "form1040.line-29")["says"][0].startswith(EVERYONE)


def test_answers_that_say_nobody_was_in_college_ask_nothing() -> None:
    assert _both(_model(60000, (), {TAXABLE: 0, STUDENT: "no", "form8880.taxpayer-not-student": "yes"})) == (0, 0)


def test_the_part_that_only_reduces_tax_does_not_wait_when_no_tax_is_left() -> None:
    care = {"form2441.expenses": 3000, "form2441.others-unable-to-care": 1}
    model = _model(17000, (), {STUDENT: "yes", **care})
    assert _line(model, "schedule3.line-2")["value"] == 126
    for line, amount in (("schedule3.line-3", 0), ("schedule3.line-8", 126), ("form1040.line-24", 0)):
        assert _line(model, line) == {"value": amount, "says": []}
    # The part that is paid back does not need any tax.
    assert _line(model, "form1040.line-29")["says"][0].startswith(EVERYONE)


def test_with_no_tax_at_all_the_credits_above_are_not_waited_for_either() -> None:
    model = _model(10000, (), {STUDENT: "yes", "form2441.expenses": 3000})
    assert _line(model, "schedule3.line-3") == {"value": 0, "says": []}


def test_with_nothing_assumed_about_the_list_it_is_asked_about_first() -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "form8863.student-roster", "value": "off"}]}}
    model = _model(60000, (), {STUDENT: "yes", CLAIMABLE: "yes", **off})
    for line in ("form1040.line-29", "schedule3.line-3"):
        assert _line(model, line)["says"][0].startswith(EVERYONE)


def test_more_other_help_than_the_tuition_it_paid_is_asked_about_again() -> None:
    assert _both(_model(60000, (_student(1000, other_tax_free_help=1000),))) == (0, 0)
    line = _line(_model(60000, (_student(1000, other_tax_free_help=1000.01),)), "schedule3.line-3")
    assert line["value"] is None and "other tax-free help" in line["says"][0]
