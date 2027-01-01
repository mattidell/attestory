"""The retirement savings contributions credit (Form 8880), on Schedule 3, line 4.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import core_v1
from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

F = "form8880."
MINE, THEIRS, TAKEN = F + "taxpayer-contributions", F + "spouse-contributions", F + "distributions"
# Nothing assumed about credits and other pay, and what the tax and the other pay rest on answered.
OFF = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]},
       "line1.household-wages": 0, "form2441.expenses": 0, "line1.other-earned-income": 0,
       "schedule1.taxable-scholarships": 0,
       "form8814.no-child-income-on-this-return": "yes", "line16-scope.no-added-tax": "yes",
       "ss-benefits-scope.no-unsupported-line1-entries": "yes",
       "form6251.no-other-adjustments": "yes", "foreign-tax.none-besides-forms": "yes"}
Model = dict[str, Any]


def _model(wages: int, answers: dict[str, Any], *, status: str = "single", born: str | None = "1985-06-15",
           ira: int | None = None, plans: tuple[tuple[float | None, str | None], ...] = ((0, None),),
           spouse_born: str = "1985-06-15", students: int = 0, grown_child: bool = False,
           relative: str | None = None, roster_confirmed: bool = True) -> Model:
    """``plans``: for each Form W-2, its plan pay in box 12 and whether it is the spouse's. The first has the wages."""
    r = Return()
    for index, (plan, spouses) in enumerate(plans):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        if plan is None or plan >= 0:  # A negative plan stands for box 12 on a slip with no box 1.
            r.member("w2", "w2.box1-wages", keys, 0 if index else wages)
        r.member("w2-box2", "w2.box2-withholding", keys, 0 if index else wages // 5)
        r.member("w2-box10", "w2.box10-dependent-care-benefits", keys, 0)
        if plan is not None:
            r.member("w2-box12", "w2.box12-retirement-plan-pay", keys, abs(plan))
        if spouses is not None:
            r.answer("w2.is-spouses", spouses, keys)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    if born:
        r.answer("birth-date.taxpayer", born)
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", spouse_born)
    if status == "head_of_household":
        child = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        r.answer("birth-date.child", "2015-06-15", child)
    if status == "qualifying_surviving_spouse":
        r.answer("qss.tests-met", "yes")
    for index in range(students):
        keys = {"student": r.entity(f"student-{index}", "college-student", f"Demo student {index}")}
        r.member("form8863.student-roster", "form8863.student.tuition", keys, 4000)
        for fact, value in (("scholarships", 0), ("in-first-four-years", "yes")):
            r.answer("form8863.student." + fact, value, keys)
    if not students and roster_confirmed:
        r.none("form8863.student-roster")
    if grown_child:
        keys = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", keys, "yes")
        r.answer("birth-date.child", "2005-06-15", keys)
    if relative is not None:
        keys = {"dependent": r.entity("relative", "odc-dependent", "Demo relative")}
        r.member("odc.relative-roster", "odc.dependent.other-dependent-box", keys, relative)
    if ira is not None:
        keys = {"payer": r.entity("ira", "ira-payer", "Demo IRA"), "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
        r.answer("f1099r.distribution-code", "7", keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, ira)
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model) -> dict[str, Any]:
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + "schedule3.line-4"]
    return {"value": line.get("value"), "says": [reason["sentence"] for reason in line.get("reasons", ())]}


def _assumed(model: Model) -> set[str]:
    return {item["source"].removeprefix(P + F) for node in model["assumptionTree"]["nodes"].values()
            for item in node["assumed"] if item["source"].startswith(P + F)}


@pytest.mark.parametrize(("status", "income", "credit"), [
    ("single", 23750, 500), ("single", 23751, 200), ("single", 25500, 200), ("single", 25501, 100),
    ("single", 39500, 100), ("single", 39501, 0),
    ("head_of_household", 35625, 500), ("head_of_household", 38250, 200), ("head_of_household", 59250, 100),
    ("head_of_household", 59251, 0),
    ("married_filing_separately", 23750, 500), ("married_filing_separately", 25501, 100), ("married_filing_separately", 39501, 0),
    ("qualifying_surviving_spouse", 39500, 100), ("qualifying_surviving_spouse", 39501, 0),
    ("married_filing_jointly", 47500, 500), ("married_filing_jointly", 51000, 200),
    ("married_filing_jointly", 79000, 100), ("married_filing_jointly", 79001, 0),
])
def test_the_part_that_counts_goes_by_income_and_filing_status(status: str, income: int, credit: int) -> None:
    assert _line(_model(income, {MINE: 1000}, status=status)) == {"value": credit, "says": []}


@pytest.mark.parametrize(("answers", "status", "credit"), [
    ({MINE: 5000}, "single", 200),                                      # up to $2,000 for each person
    ({MINE: 5000, THEIRS: 1500}, "married_filing_jointly", 350),
    ({MINE: 1004}, "single", 100), ({MINE: 1005}, "single", 101),
    ({MINE: 1500, TAKEN: 600}, "single", 90),
    ({MINE: 1500, TAKEN: 1500}, "single", 0),
    ({"ira.taxpayer-contributions": 1015.49, TAKEN: 10.01}, "single", 101),  # each line in whole dollars
    ({MINE: 3000, THEIRS: 3000, TAKEN: 1200}, "married_filing_jointly", 360),   # what was taken out counts against both
    ({MINE: 1000, "standard-deduction.can-be-claimed-as-dependent": "yes"}, "single", 0),
    ({MINE: 1000, F + "taxpayer-not-student": "no"}, "single", 0),
    ({MINE: 1000, THEIRS: 1000, F + "taxpayer-not-student": "no"}, "married_filing_jointly", 100),
])
def test_what_counts_for_each_person(answers: dict[str, Any], status: str, credit: int) -> None:
    income = 60000 if status == "married_filing_jointly" else 35000
    assert _line(_model(income, answers, status=status)) == {"value": credit, "says": []}


def test_someone_born_after_january_1_2008_gets_none() -> None:
    assert _line(_model(35000, {MINE: 1000}, born="2008-01-01"))["value"] == 100
    assert _line(_model(35000, {MINE: 1000}, born="2008-01-02"))["value"] == 0


def test_nothing_is_assumed_or_asked_when_income_is_over_the_limit() -> None:
    assert _assumed(_model(39501, {})) == set()
    assert _line(_model(39501, OFF)) == {"value": 0, "says": []}
    assert _assumed(_model(39500, {})) == {"taxpayer-contributions"}
    assert _assumed(_model(35000, {MINE: 1000})) == {"distributions", "taxpayer-not-student"}


def test_each_answer_is_asked_only_when_it_matters() -> None:
    def asks(answers: dict[str, Any]) -> list[str]:
        return [says.partition("?")[0] for says in _line(_model(35000, {**OFF, **answers}))["says"]]

    assert asks({}) == ["Apart from a traditional IRA and what box 12 of a Form W-2 shows, how much of your own money did you put into retirement plans for 2025"]
    assert asks({MINE: 0}) == []
    assert asks({MINE: 1000}) == ["Were you a full-time student, or in full-time on-farm training, during any part of 5 calendar months of 2025"]
    asked = asks({MINE: 1000, F + "taxpayer-not-student": "yes"})
    assert len(asked) == 1 and asked[0].startswith("How much did you take out of retirement plans")


def test_the_record_can_call_an_assumption_into_question() -> None:
    # A Form 1099-R means money came out.
    says = _line(_model(30000, {MINE: 1000}, ira=2000))["says"]
    assert says[0].startswith("How much did you take out of retirement plans")
    assert _line(_model(30000, {MINE: 1000, TAKEN: 0}, ira=2000))["value"] == 100


@pytest.mark.parametrize(("answers", "status", "credit"), [
    ({"ira.taxpayer-contributions": 1000}, "single", 100),
    ({"ira.taxpayer-contributions": 1000, MINE: 500}, "single", 150),
    ({"ira.taxpayer-contributions": 1900, MINE: 500}, "single", 200),
    ({"ira.taxpayer-contributions": 1000, "ira.spouse-contributions": 700}, "married_filing_jointly", 170),
    ({"ira.taxpayer-contributions": 1000, "ira.spouse-contributions": 700}, "single", 100),
])
def test_money_put_into_a_traditional_ira_counts_without_being_entered_again(
    answers: dict[str, Any], status: str, credit: int,
) -> None:
    assert _line(_model(60000 if status == "married_filing_jointly" else 30000, answers, status=status))["value"] == credit


def test_a_couple_is_asked_about_each_of_them_when_nothing_is_assumed() -> None:
    says = _line(_model(60000, OFF, status="married_filing_jointly"))["says"]
    assert len(says) == 2 and any("your own money" in s for s in says) and any("their own money" in s for s in says)
    says = _line(_model(60000, {**OFF, MINE: 1000, THEIRS: 0}, status="married_filing_jointly"))["says"]
    assert len(says) == 1 and says[0].startswith("Were you a full-time student")


def test_a_yes_to_the_student_question_is_the_answer_that_rules_the_credit_out() -> None:
    """The question asks about being a student, and the fact says the person was not one."""
    facts = {fact["id"]: fact["title"] for fact in core_v1.load_content("direct-ftc-scope.bundle.json")["fact_types"]}
    for who, verb in (("taxpayer", "Were you"), ("spouse", "Was your spouse")):
        question = core_v1.load_content(f"input-question.form8880-{who}-student.json")
        assert question["question"].startswith(f"{verb} a full-time student")
        assert facts[question["fact_type"]["id"]].endswith("yes means they were neither.")


@pytest.mark.parametrize(("plan", "answers", "credit"), [
    (1000, {}, 100), (5000, {}, 200), (4.5, {"ira.taxpayer-contributions": 1000}, 101),
    (500, {MINE: 700}, 120), (1500, {MINE: 700}, 200),
    (2500, {TAKEN: 600}, 190), (2500, {TAKEN: 600, MINE: 500}, 200),
    (1000, {F + "taxpayer-not-student": "no"}, 0),
])
def test_box_12_counts_toward_what_was_put_in(plan: float, answers: dict[str, Any], credit: int) -> None:
    assert _line(_model(35000, answers, plans=((plan, None),))) == {"value": credit, "says": []}


def test_other_contributions_are_read_only_below_the_limit() -> None:
    assert _assumed(_model(35000, {}, plans=((2000, None),))) == {"distributions", "taxpayer-not-student"}
    assert "taxpayer-contributions" in _assumed(_model(35000, {}, plans=((1999, None),)))
    # Money in a traditional IRA counts toward the limit first.
    assert "taxpayer-contributions" not in _assumed(_model(35000, {"ira.taxpayer-contributions": 2000}))


@pytest.mark.parametrize(("plans", "answers", "credit"), [
    (((3000, "no"),), {}, 200), (((3000, "yes"),), {}, 200),
    (((3000, "no"), (3000, "yes")), {}, 400), (((3000, "no"), (3000, "no")), {}, 200),
    (((3000, "yes"),), {F + "spouse-not-student": "no"}, 0), (((3000, "no"),), {F + "spouse-not-student": "no"}, 200),
    (((1500, "yes"),), {THEIRS: 200, MINE: 300}, 200),
])
def test_each_spouse_has_their_own_limit(plans: tuple[tuple[float | None, str | None], ...], answers: dict[str, Any],
                                         credit: int) -> None:
    assert _line(_model(60000, answers, status="married_filing_jointly", plans=plans)) == {"value": credit, "says": []}


def test_whose_form_is_asked_only_with_plan_pay_and_income_low_enough() -> None:
    def says(wages: int, plan: int, status: str = "married_filing_jointly") -> list[str]:
        return [str(s) for s in _line(_model(wages, {}, status=status, plans=((plan, None),)))["says"]]

    assert len(says(60000, 1000)) == 1 and "spouse" in says(60000, 1000)[0]
    assert says(60000, 0) == says(80000, 1000) == says(35000, 1000, "single") == []


def test_a_blank_box_12_is_assumed_only_when_income_allows_a_credit() -> None:
    def blank(wages: int) -> bool:
        model = _model(wages, {}, plans=((None, None),))
        return any("w2.box12" in item["source"] for node in model["assumptionTree"]["nodes"].values() for item in node["assumed"])

    assert blank(35000) and not blank(60000)


def test_box_12_without_its_form_asks_for_box_1() -> None:
    says = _line(_model(35000, {}, plans=((0, None), (-1500, None))))["says"]
    assert says and says[0].startswith("A Form W-2 has another box entered but not box 1.")


def test_nothing_is_read_about_someone_who_can_be_claimed_or_is_too_young() -> None:
    claimable = {"standard-deduction.can-be-claimed-as-dependent": "yes"}
    model = _model(60000, claimable, status="married_filing_jointly", plans=((1000, None),))
    assert _line(model) == {"value": 0, "says": []} and _assumed(model) == set()
    young = _model(35000, {}, born="2008-01-02", plans=((1000, None),))
    assert _line(young)["value"] == 0 and _assumed(young) == set()
    assert _line(_model(35000, OFF, born="2008-01-02")) == {"value": 0, "says": []}
    # A couple: the spouse, born in 1985, can still get it.
    couple = _model(60000, {}, status="married_filing_jointly", born="2008-01-02", plans=((1000, "yes"),))
    assert _line(couple)["value"] == 100 and "taxpayer-contributions" not in _assumed(couple)
    both = _model(60000, {}, status="married_filing_jointly", born="2008-01-02", spouse_born="2008-01-02", plans=((1000, None),))
    assert _line(both) == {"value": 0, "says": []} and _assumed(both) == set()


STUDENT, SPOUSE_STUDENT, COLLEGE = F + "taxpayer-not-student", F + "spouse-not-student", "form8863.full-time-student"
ASKS_ME, ASKS_SPOUSE = "Were you a full-time student", "Was your spouse a full-time student"


def _asks(model: Model) -> list[str]:
    return [says.partition(",")[0] for says in _line(model)["says"]]


def test_a_full_time_student_for_the_education_credit_is_asked_and_not_assumed_not_to_be_one() -> None:
    """That form counts an online school and this one doesn't, so the yes raises the question and doesn't answer it."""
    said = {MINE: 1000, COLLEGE: "yes"}
    model = _model(35000, said)
    assert _asks(model) == [ASKS_ME] and "taxpayer-not-student" not in _assumed(model)
    assert _line(_model(35000, {**said, STUDENT: "yes"}))["value"] == 100
    assert _line(_model(35000, {**said, STUDENT: "no"}))["value"] == 0
    assert _line(_model(35000, {MINE: 1000, COLLEGE: "no"}))["value"] == 100
    # Without money in a retirement plan there is nothing to ask for.
    assert _line(_model(35000, {COLLEGE: "yes"})) == {"value": 0, "says": []}


def test_a_listed_student_who_can_only_be_the_person_who_files() -> None:
    assert _asks(_model(35000, {MINE: 1000}, students=1)) == [ASKS_ME]
    assert _line(_model(35000, {MINE: 1000, STUDENT: "yes"}, students=1))["value"] == 100
    # Someone else on the return could be the student.
    assert _line(_model(35000, {MINE: 1000}, students=1, grown_child=True))["value"] == 100
    assert _line(_model(35000, {MINE: 1000}, students=1, relative="yes"))["value"] == 100


def test_on_a_joint_return_the_student_is_one_of_the_two() -> None:
    def joint(answers: dict[str, Any], students: int = 1, wages: int = 60000) -> Model:
        return _model(wages, {MINE: 1000, THEIRS: 1000, **answers}, status="married_filing_jointly", students=students)

    assert set(_asks(joint({}))) == {ASKS_ME, ASKS_SPOUSE}
    assert _asks(joint({STUDENT: "yes"})) == [ASKS_SPOUSE]
    # Once one of them was the student, the list says nothing about the other.
    assert _line(joint({STUDENT: "no"}))["value"] == 100
    assert _line(joint({SPOUSE_STUDENT: "no"}))["value"] == 100
    assert _line(joint({STUDENT: "yes", SPOUSE_STUDENT: "yes"}))["value"] == 200
    # Two listed students are both of them, unless their education credits already take all the tax.
    assert _asks(joint({STUDENT: "no"}, 2, wages=75000)) == [ASKS_SPOUSE]
    assert _line(joint({STUDENT: "no"}, 2)) == {"value": 0, "says": []}


def test_a_former_spouses_answer_does_not_explain_the_listed_student() -> None:
    assert _asks(_model(35000, {MINE: 1000, SPOUSE_STUDENT: "no"}, students=1)) == [ASKS_ME]


def test_a_relative_who_is_not_claimed_is_not_the_student() -> None:
    assert _asks(_model(35000, {MINE: 1000}, students=1, relative="no")) == [ASKS_ME]


@pytest.mark.parametrize(("wages", "more"), [(10000, {}), (35000, {TAKEN: 1000}), (35000, {TAKEN: 1500})])
def test_being_a_student_is_not_asked_when_there_is_no_credit_either_way(wages: int, more: dict[str, Any]) -> None:
    """No tax for the credit to reduce, or as much taken out as was put in. The same with nothing assumed."""
    assert _line(_model(wages, {MINE: 1000, COLLEGE: "yes", **more}, roster_confirmed=False)) == {"value": 0, "says": []}
    for answers in ({COLLEGE: "yes"}, OFF, {**OFF, COLLEGE: "yes"}):
        assert _line(_model(wages, {MINE: 1000, **answers, **more})) == {"value": 0, "says": []}
    assert _asks(_model(35000, {MINE: 1000, COLLEGE: "yes", TAKEN: 900})) == [ASKS_ME]


def test_with_nothing_assumed_the_tax_is_settled_before_being_a_student_is_asked() -> None:
    """Without tax there is no credit, whatever the answer. Someone who was a student needs neither."""
    unanswered = {fact: value for fact, value in OFF.items() if fact != "form6251.no-other-adjustments"}
    [asked] = _asks(_model(35000, {**unanswered, MINE: 1000}))
    assert asked.startswith("Does anything else you have count differently for the alternative minimum tax")
    assert _line(_model(35000, {**unanswered, MINE: 1000, STUDENT: "no"})) == {"value": 0, "says": []}


def test_someone_who_was_in_college_is_asked_about_the_list_first() -> None:
    """The education credit comes first, and this one takes the tax that is left."""
    [asked] = _asks(_model(35000, {MINE: 1000, COLLEGE: "yes"}, roster_confirmed=False))
    assert asked.startswith("Have you listed everyone on your 2025 return who was in college")


def test_the_list_is_not_waited_for_when_the_credits_before_it_leave_no_tax() -> None:
    care = {"form2441.expenses": 3000, "form2441.others-unable-to-care": 1}
    assert _line(_model(17000, {MINE: 1000, COLLEGE: "yes", **care}, roster_confirmed=False)) == {"value": 0, "says": []}


def test_a_taxable_scholarship_says_that_the_person_or_their_spouse_was_a_student() -> None:
    said = {"schedule1.taxable-scholarships": 1000}
    assert _asks(_model(35000, {MINE: 1000, **said})) == [ASKS_ME]
    # A listed child is no reason to doubt it: a dependent's scholarship goes on their own return.
    assert _asks(_model(35000, {MINE: 1000, **said}, students=1, grown_child=True)) == [ASKS_ME]
    assert _line(_model(35000, {MINE: 1000, "schedule1.taxable-scholarships": 0}))["value"] == 100
    both = {MINE: 1000, THEIRS: 1000, **said}
    assert set(_asks(_model(60000, both, status="married_filing_jointly"))) == {ASKS_ME, ASKS_SPOUSE}
    assert _line(_model(60000, {**both, SPOUSE_STUDENT: "no"}, status="married_filing_jointly"))["value"] == 100


MY_APART, THEIR_APART = F + "taxpayer-distributions-apart", F + "spouse-distributions-apart"


@pytest.mark.parametrize(("answers", "credit"), [
    ({MINE: 1000, TAKEN: 5000}, 0),
    ({MINE: 1000, THEIR_APART: 5000}, 100),                        # the spouse's own, from before they married
    ({MINE: 1000, MY_APART: 400}, 60),                             # the filer's own always counts against the filer
    ({MINE: 1000, TAKEN: 100, MY_APART: 200, THEIR_APART: 5000}, 70),
    ({MINE: 1000, THEIRS: 1000, THEIR_APART: 5000}, 100), ({MINE: 1000, THEIRS: 1000, MY_APART: 5000}, 100),
    # The example on Form 8880: $5,000 taken out while filing together counts against both, $2,000 only against the spouse.
    ({MINE: 6000, THEIRS: 8000, TAKEN: 5000, THEIR_APART: 2000}, 200),
    ({MINE: 6000, THEIRS: 7500, TAKEN: 5000, THEIR_APART: 2000}, 150),
    ({"ira.taxpayer-contributions": 2500, MINE: 300, MY_APART: 600}, 200),  # what else was put in counts once it is needed
    ({"ira.taxpayer-contributions": 2500, MINE: 300, MY_APART: 900}, 190),
    ({MINE: 1000, TAKEN: 100.3, MY_APART: 100.3}, 80),             # one line 4, rounded once
])
def test_money_a_spouse_took_out_counts_only_for_a_year_filed_together(answers: dict[str, Any], credit: int) -> None:
    """26 USC 25B(d)(2)(D)."""
    assert _line(_model(60000, answers, status="married_filing_jointly")) == {"value": credit, "says": []}


def test_pay_put_into_a_plan_less_what_was_taken_out_apart() -> None:
    assert _line(_model(60000, {MY_APART: 600}, status="married_filing_jointly", plans=((2500, "no"),)))["value"] == 190
    assert _line(_model(60000, {MY_APART: 500}, status="married_filing_jointly", plans=((2500, "no"),)))["value"] == 200


def test_years_filed_apart_are_read_only_for_someone_whose_credit_they_can_change() -> None:
    def assumed(answers: dict[str, Any], status: str = "married_filing_jointly") -> set[str]:
        model = _model(60000 if status != "single" else 35000, answers, status=status)
        return {fact.removesuffix("-distributions-apart") for fact in _assumed(model) if fact.endswith("-apart")}

    assert assumed({MINE: 1000}) == assumed({MINE: 1000, TAKEN: 500}) == {"taxpayer"}
    assert assumed({MINE: 1000, THEIRS: 1000}) == {"taxpayer", "spouse"}
    assert assumed({MINE: 1000, THEIRS: 1000, SPOUSE_STUDENT: "no"}) == {"taxpayer"}
    assert assumed({MINE: 1000}, "single") == assumed({MINE: 1000, TAKEN: 1000}) == assumed({}) == set()


def test_years_filed_apart_are_asked_when_nothing_is_assumed() -> None:
    said = {**OFF, MINE: 1000, THEIRS: 0, TAKEN: 0, STUDENT: "yes"}
    [asked] = _line(_model(60000, said, status="married_filing_jointly"))["says"]
    assert asked.startswith("How much did you take out") and "didn't file a joint return, such as before you married" in asked
    assert _line(_model(60000, {**said, MY_APART: 100}, status="married_filing_jointly")) == {"value": 90, "says": []}


def test_a_student_is_not_asked_what_they_put_in() -> None:
    said = {**OFF, MINE: 0, SPOUSE_STUDENT: "no"}
    assert _line(_model(60000, said, status="married_filing_jointly")) == {"value": 0, "says": []}
    assert _assumed(_model(35000, {STUDENT: "no"})) == set()


def test_all_three_questions_about_money_taken_out_cover_the_same_time() -> None:
    for name in ("distributions", "taxpayer-distributions-apart", "spouse-distributions-apart"):
        question = core_v1.load_content(f"input-question.form8880-{name}.json")["question"]
        assert "from January 1, 2023, until your 2025 return is due, counting any extension" in question, name
