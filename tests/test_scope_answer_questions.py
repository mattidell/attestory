"""A blocked line names the question for a missing scope answer or filing status (scope-answer-questions, core v73).

``input-question.v1`` citizens (one per fact, carrying its group's sentence) and the package's input-binding map
let the presentation projection copy the sentence verbatim as the reason on a line whose every cause has one.
Every case runs through ``live_coordinate_run`` on the current core (v1) and reads the saved presentation model; the
answer a case withholds is kept out of the finish (``drop``). The v68-v73 comparisons and package history were retired
in Stage 2A-3.
Hand expectations are the P0 table (``scope-answer-questions-evidence/p0-questions.md``): each question asks
whether the thing is PRESENT; ``abs`` facts assert an absence, so the question's "yes" records the fact's ``no``.
Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import json
import unittest
from functools import lru_cache
from typing import Any, Callable

from packages.derivation.presentation.questions.closure import _closure_question_reasons
from tests import core_v1
from tests import test_input_questions as miq
from tests.helpers import current_core_returns as c
from tests.test_input_questions import P, blocked, drop

CORE = miq.CORE

# Group id, the filer's question (yes = present), and its facts as (fact type, polarity, return). Polarity "abs":
# the recorded "yes" asserts the thing is absent, so the question's yes records "no" and its no records "yes";
# "pos": question and record agree; "choice": filing status records the chosen value.
GROUPS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    ('FTC1', "Do you want to claim the foreign tax on your Forms 1099-DIV and 1099-INT as a credit? The credit usually lowers your tax more than deducting the foreign tax on Schedule A, and you can't do both. It can be claimed here only when your foreign tax for the year is $300 or less ($600 on a joint return). More than that needs Form 1116, which isn't supported here. Answer no to go without the credit. If you itemize, the tax on these forms is then deducted for you, unless some of it was refunded or could be.",
     [('direct-ftc.election', 'pos', 'div-b7')]),
    ('FTC2', "Did you have any foreign income in 2025 besides the interest and dividends on your Forms 1099-INT and 1099-DIV, such as pay, rent or business income from another country, or interest or dividends that no such form shows?",
     [('direct-ftc-scope.all-foreign-income-on-1099div', 'abs', 'div-b7')]),
    ('FTC3', "Was any of the foreign tax on your Forms 1099-DIV and 1099-INT paid to Iran, North Korea, Sudan, or Syria? The credit isn't allowed for tax paid to those countries.",
     [('direct-ftc-scope.country-recognized-non-terrorism', 'abs', 'div-b7')]),
    ('FTC5', "Did you hold each stock, bond or fund that paid foreign tax for at least 16 days around the payment, without having to pay the dividend or interest to someone else (for example because of a short sale)? For a dividend, count the 31 days that start 15 days before its ex-dividend date. For interest, count the 31 days that start 15 days before you had a right to the payment.",
     [('direct-ftc-scope.holding-period-16-day-met', 'pos', 'div-b7')]),
    ('FTC6', "Was any of the foreign tax on your Forms 1099-DIV and 1099-INT refunded or reimbursed to you, or could you get some of it back, for example because a tax treaty gives you a lower rate?",
     [('direct-ftc-scope.no-refund-rebate-subsidy', 'abs', 'div-b7')]),
    ('FTC9', 'Do you claim any other credit on Schedule 3, lines 5a or 6, such as for a home fuel cell, adoption, an electric or hybrid car, or the general business credit?',
     [('schedule3-scope.no-other-part1-credits', 'abs', 'base')]),
    ('FTC10', "Do you have any amount on lines 1a to 1y of Schedule 2, Part I, such as premium tax credit that was paid in advance and has to be paid back, a clean vehicle credit you got from a dealer and have to pay back, or another credit you have to pay back from an earlier year?",
     [('direct-ftc-scope.no-line17-schedule2-additional', 'abs', 'base')]),
    ('S1A19', 'Did you pay alimony in 2025 under a divorce or separation agreement made on or before December 31, 2018?',
     [('schedule1-adjustments-scope.no-line19-alimony-paid', 'abs', 'base')]),
    ('S1B2', "Did you receive alimony in 2025 under a divorce or separation agreement made on or before December 31, 2018?",
     [('schedule1-part1-scope.no-sch1-line2a-alimony', 'abs', 'base')]),
    ('S1B3', "In 2025, did you have income or loss from a business of your own, including freelance or gig work? Also answer yes if you were paid as a minister, a member of a religious order or a Christian Science practitioner, worked for a church that does not pay Social Security tax, or have a Form W-2 with \"Statutory employee\" checked in box 13. Also answer yes if a Form 1099-B you received shows an amount above zero in box 13 (Bartering), even if you do not think of it as a business.",
     [('schedule1-part1-scope.no-sch1-line3-business', 'abs', 'base')]),
    ('S1B4', "In 2025, did you have a gain or loss that goes on Form 4797, such as from selling or trading property you used in a business or rented out, or a gain or loss on such property from a casualty or theft (Form 4684)?",
     [('schedule1-part1-scope.no-sch1-line4-other-gains', 'abs', 'base')]),
    ('S1B5', "In 2025, did you have income or loss from rental property or royalties, or from a partnership, S corporation, estate or trust? Count it even if no Schedule K-1 has come. Do not count interest you entered from a Schedule K-1. Also answer yes if you owned more than 2% of an S corporation.",
     [('schedule1-part1-scope.no-sch1-line5-rental', 'abs', 'base')]),
    ('S1B6', "In 2025, did you have income or loss from farming?",
     [('schedule1-part1-scope.no-sch1-line6-farm', 'abs', 'base')]),
    ('S1C', 'Did you receive a refund, credit or offset of state or local income tax in 2025?',
     [('schedule1-part1-scope.no-f1099g-box2-state-refund', 'abs', 'base')]),
    ('S1D', 'Did you receive any other payment on a Form 1099-G besides unemployment compensation and state or local tax refunds (for example a taxable grant or an agriculture payment)?',
     [('schedule1-part1-scope.no-f1099g-other-payment-classes', 'abs', 'base')]),
    ('S1E', 'Did you repay any unemployment compensation in 2025?',
     [('schedule1-part1-scope.no-unemployment-repayment', 'abs', 'base')]),
    ('L2A1', 'Did you receive tax-exempt interest on a Form 1099-INT (box 8) in 2025?',
     [('line2a-scope.no-f1099int-tax-exempt', 'abs', 'base')]),
    ('DEP1', 'Can someone else claim you (or your spouse, on a joint return) as a dependent on their 2025 return?',
     [('standard-deduction.can-be-claimed-as-dependent', 'pos', 'base')]),
    ('DEP2', 'Is someone else claiming you (or your spouse, on a joint return) as a dependent on their 2025 return?',
     [('sli-scope.not-claimed-as-dependent', 'abs', 'f1098e')]),
    ('SLI1', 'Are you legally obligated to pay the interest on the student loan(s) you are claiming?',
     [('sli-scope.legally-obligated-for-interest', 'pos', 'f1098e')]),
    ('EXC1A', 'Are you, or your spouse if filing jointly, filing Form 2555 (foreign earned income) for 2025?',
     [('income-exclusions.no-form-2555', 'abs', 'f1098e')]),
    ('EXC1B', 'Are you, or your spouse if filing jointly, filing Form 4563 (exclusion of income for residents of American Samoa) for 2025?',
     [('income-exclusions.no-form-4563', 'abs', 'f1098e')]),
    ('EXC1C', 'Did you, or your spouse if filing jointly, exclude any income from sources within Puerto Rico for 2025?',
     [('income-exclusions.no-excluded-puerto-rico-income', 'abs', 'f1098e')]),
    ('EXC2', 'Were excluded Puerto Rico income and amounts on Form 4563 line 15 both absent for you and, if filing jointly, your spouse in 2025?',
     [('ctc.no-puerto-rico-or-4563-exclusion', 'pos', 'base')]),
    ('EIC1', 'Is your Social Security number valid for the earned income credit? Answer no if it was issued after the due date of your 2025 return (including extensions). Also answer no if the card says "Not Valid for Employment" and the number was issued only to get a federally funded benefit, such as Medicaid, unless you became a U.S. citizen or permanent resident by that due date. In that case the number counts, and you can ask the Social Security Administration for a card without that wording. A number marked "Valid for Work Only With DHS Authorization" counts only while that authorization is valid. An ITIN or ATIN does not count. Answer yes otherwise.',
     [('eic.taxpayer-valid-ssn', 'pos', 'part-ii-b')]),
    ('EIC2', 'Were you, or was your spouse, a nonresident alien for any part of 2025 (do not count a nonresident or dual-status alien spouse you chose to treat as a U.S. resident for the whole year)?',
     [('eic.not-nonresident-alien', 'abs', 'part-ii-b')]),
    ('EIC3', 'Could you be a qualifying child of another person for 2025 (do not count the case where that person is not required to file a 2025 return and is not filing one, or is filing only to claim a refund of withheld or estimated tax)?',
     [('eic.not-qualifying-child-of-another', 'abs', 'part-ii-b')]),
    ('EIC4', 'Does any of these apply to you for 2025: you file Form 2555; you must file Form 8862 or are barred from the earned income credit for a prior year; you are self-employed with Schedule SE or Schedule C as a statutory employee, or you are a member of the clergy or had church employee income of $108.28 or more; you elect to include nontaxable combat pay; you excluded a Medicaid waiver payment on Schedule 1 line 8s; or you have Schedule E, Form 4797, personal property rental, or passive activity income or loss?',
     [('eic.no-unsupported-situations', 'abs', 'part-ii-b')]),
    ('CG1', ("Is it true that you had no capital gains or losses in 2025 other than capital gain distributions in box 2a of Form 1099-DIV,"
             " and that you had no sale in 2025 of stock, bonds, funds or other property that you must report on Form 8949 or"
             " Schedule D (even one with no gain or loss)? Sales inside an IRA or 401(k) do not count, and neither does a loss on"
             " a personal item unless you received a Form 1099-S for it or you report it on Form 8949."),
     [('exception1.only-box2a-capital-gains', 'pos', 'base')]),
    ('CG1B', 'Is it true that you had no capital losses in 2025 (for example, no loss from selling stock, funds or other property)?',
     [('exception1.no-capital-losses', 'pos', 'on-8949')]),
    ('CG1C', 'Is it true that you did not defer any capital gain in 2025 by investing in a qualified opportunity fund?',
     [('exception1.no-qof-deferral', 'pos', 'box2a')]),
    ('CG1D', 'Is it true that none of your 2025 Forms 1099-DIV or substitute statements shows an amount in box 2b, 2c or 2d?',
     [('exception1.no-boxes-2b-2c-2d', 'pos', 'box2a')]),
    ('CG2', 'Do you have a capital loss carried over from 2024 or an earlier year?',
     [('schedule-d-boundary.no-inbound-capital-loss-carryovers', 'abs', 'base')]),
    ('CR1', 'Do you claim the refundable adoption credit, a credit for federal tax on fuels, or any other payment or credit on Schedule 3, line 13?',
     [('lines29-31-scope.no-other-refundable-credits', 'abs', 'base')]),
    ('SS1', 'Did you choose the lump-sum election for Social Security benefits that relate to an earlier year?',
     [('ss-benefits-scope.no-lump-sum-election', 'abs', 'base')]),
    ('SS2', 'Did you receive a Form RRB-1099, a Form SSA-1042S, or any foreign social benefit statement in 2025?',
     [('ss-benefits-scope.no-rrb-or-foreign-social-benefit', 'abs', 'base')]),
    ('M1', 'Did you receive a Form 1098 mortgage interest statement for 2025?',
     [('f1098-scope.no-mortgage-statement', 'abs', 'base')]),
    ('M2', 'Did you pay less on time for 2025, through withholding and estimated tax payments, than both 90% of your 2025 tax and 100% of your 2024 tax (110% of your 2024 tax if your 2024 adjusted gross income was more than $150,000, or more than $75,000 if you are married filing separately for 2025)?',
     [('line38-scope.no-estimated-tax-penalty', 'abs', 'base')]),
    ('M5', "Do you owe any of the other taxes on Schedule 2, Part II, such as self-employment tax, tax on taking money out of a retirement account early, or tax for a household employee? Do not count Additional Medicare Tax on wages or net investment income tax.",
     [('schedule2-partii-scope.no-line21-additional-taxes', 'abs', 'base')]),
    ('M6', "Did you have anything for 2025 that goes on one of these lines of Schedule 1: a net operating loss (8a), excluded foreign earned income (8d), payments from a health or medical savings account or a long-term care policy (8e, 8f), stock options (8k), renting out personal property (8l), Olympic or Paralympic medals or prize money (8m), income from a foreign corporation (8n, 8o), an excess business loss (8p), a taxable payment from an ABLE account (8q), Medicaid waiver payments that are not taxed (8s), a nonqualified deferred compensation or nongovernmental 457 plan (8t), pay earned in prison (8u), or digital assets received as income (8v)?",
     [('w2g-scope.no-sch1-other-income-except-w2g', 'abs', 'base')]),
    ('FS1', 'What is your filing status for 2025: single, married filing jointly, married filing separately, head of household, or qualifying surviving spouse?',
     [('filing-status', 'choice', 'base')]),
]

def _on_form_8949() -> list[dict[str, object]]:
    """The person says something goes on Form 8949, and has recorded no sale."""
    acts = copy.deepcopy(c.base_return())
    [said] = [a["payload"]["finding"] for a in acts  # type: ignore[index]
              if str(a["payload"].get("finding", {}).get("fact_id", "")).startswith(  # type: ignore[attr-defined]
                  P + "schedule-d-boundary.no-form8949-sources|")]
    said["value"] = "no"
    return acts


DIV_BOX4 = miq.QUESTION["f1099div.box4-withholding"]
RETURNS: dict[str, Callable[[], list[dict[str, object]]]] = {
    "base": lambda: c.base_return(),
    "div-b7": lambda: c.add_foreign_tax_1099div(c.base_return(), [30.0]),
    "box2a": lambda: c._record_members(c.base_return(), P + "f1099div.2a", [40.0], tag="b2a"),
    "on-8949": _on_form_8949,
    "f1098e": lambda: c.add_student_loan_interest_1098e(c.base_return(), [500.0]),
    "part-ii-b": lambda: c.part_ii_b_return(box4=300.0, box6=200.0),
}
FACTS = {fact: (gid, text, pol, ret) for gid, text, ms in GROUPS for fact, pol, ret in ms}
SENTENCE = {gid: text for gid, text, _ in GROUPS}


def run_model(acts: list[dict[str, object]], name: str, core: str) -> dict[str, Any]:
    return miq.run_model(acts, name, core)


# Later cores settle some answers from another current answer (derived answers):
# the question is asked only when none of them is recorded, so a case withholds
# those too. Their questions may then appear beside the group's.
PROOFS = {
    "sli-scope.not-claimed-as-dependent": ("standard-deduction.can-be-claimed-as-dependent",),
    "income-exclusions.no-form-2555": ("eic.no-unsupported-situations",),
    **dict.fromkeys(("income-exclusions.no-form-4563", "income-exclusions.no-excluded-puerto-rico-income"),
                    ("ctc.no-puerto-rico-or-4563-exclusion",)),
    "ctc.no-puerto-rico-or-4563-exclusion": (
        "income-exclusions.no-form-4563", "income-exclusions.no-excluded-puerto-rico-income"),
}


# Withholding one of these also leaves open a later question that answer settles.
SCH8812_FORM_2555 = P + "ctc.sch8812.no-form-2555-line45-or-line50-amount"
ALSO_ASKED = {
    "eic.no-unsupported-situations": (SCH8812_FORM_2555,),
    "income-exclusions.no-form-2555": (SCH8812_FORM_2555,),
}


def _question_of(fact_type: str) -> str:
    corpus = miq._corpus()
    for pin in core_v1.package()["members"]:
        body = corpus[(pin["id"], pin["version"])]
        if pin["role"] == "input-question" and body["fact_type"]["id"] == fact_type:
            return str(body["question"])
    raise KeyError(fact_type)


def withheld(facts: list[str], ret: str) -> list[dict[str, object]]:
    acts = RETURNS[ret]()
    proofs = [proof for fact in facts for proof in PROOFS.get(fact, ())]
    return drop(acts, *[P + f for f in (*facts, *proofs)])


@lru_cache(maxsize=None)
def run(case: str, core: str = "v73") -> str:
    kind, _, rest = case.partition(":")
    if kind == "withhold":  # withhold:<return>:<fact>[,<fact>...]
        ret, _, facts = rest.partition(":")
        acts = withheld(facts.split(","), ret)
    elif kind == "box2+scope":
        acts = drop(c.base_return(), P + "w2.box2-withholding", P + "line2a-scope.no-f1099int-tax-exempt")
    else:
        raise KeyError(case)
    return json.dumps(run_model(acts, f"demo.saq.{abs(hash(case)) % 10**8}.{core}", core), sort_keys=True)


def loaded(case: str, core: str = "v73") -> dict[str, Any]:
    value: dict[str, Any] = json.loads(run(case, core))
    return value


def lines_with(model: dict[str, Any]) -> dict[str, list[str] | None]:
    return blocked(model)


class OneCasePerGroup(unittest.TestCase):
    """Withhold one fact of the group on the return that asks it: every blocked line names the group's question."""


def _add_group_test(gid: str, fact: str, ret: str) -> None:
    def test(self: unittest.TestCase) -> None:
        got = lines_with(loaded(f"withhold:{ret}:{fact}"))
        self.assertTrue(got, "withholding the fact blocks at least one line")
        named = 0
        extra = {DIV_BOX4} if ret in ("div-b7", "box2a") else set()  # those builders predate v71 and lack the 1099-DIV box 4 answer
        extra |= {SENTENCE[FACTS[proof][0]] for proof in PROOFS.get(fact, ()) if proof in FACTS}
        extra |= {_question_of(also) for also in ALSO_ASKED.get(fact, ())}
        if ret == "on-8949":  # nor does the return say what the sale on Form 8949 was
            extra.add(_question_of(P + "schedule-d-boundary.no-other-form8949-adjustments"))
        for line, reasons in got.items():
            self.assertIsNotNone(reasons, f"{gid} {fact}: line {line} kept the generic text")
            assert reasons is not None
            if reasons and set(reasons) <= extra:  # held only by the builder's box 4 gap or a withheld proof
                continue
            named += 1
            self.assertIn(SENTENCE[gid], reasons, f"{gid} {fact}: line {line}")
            self.assertLessEqual(set(reasons) - {SENTENCE[gid]}, extra, f"{gid} {fact}: line {line}")
        self.assertGreater(named, 0, f"{gid} {fact}: no line names the question")
    test.__name__ = f"test_{gid.lower()}_{fact.replace('.', '_').replace('-', '_')}"
    setattr(OneCasePerGroup, test.__name__, test)


for _gid, _text, _members in GROUPS:
    # SS1 is never waited for: nothing on record can have a lump-sum election.
    # M2 waits only when a lot is owed, and this return is due a refund (test_estimated_payments_live.py).
    if _gid not in {"SS1", "M2"}:
        _add_group_test(_gid, _members[0][0], _members[0][2])


class SeveralFactsOfOneGroup(unittest.TestCase):
    def test_two_groups_missing_together_name_both_sorted_where_a_line_waits_on_both(self) -> None:
        a = [f for f, _, _ in dict((g, ms) for g, _, ms in GROUPS)["S1C"]]
        b = ["line2a-scope.no-f1099int-tax-exempt"]
        got = lines_with(loaded("withhold:base:" + ",".join(a + b)))
        both = sorted([SENTENCE["S1C"], SENTENCE["L2A1"]])
        self.assertIn(both, got.values())
        self.assertLessEqual({tuple(r) for r in got.values() if r}, {tuple(both), (SENTENCE["S1C"],), (SENTENCE["L2A1"],)})
        self.assertTrue(all(got.values()))

    def test_a_missing_filing_status_names_its_question_on_every_line_it_blocks(self) -> None:
        got = lines_with(loaded("withhold:base:filing-status"))
        self.assertEqual(len(got), 54)
        self.assertEqual({tuple(r or ()) for r in got.values()}, {(SENTENCE["FS1"],)})

    def test_the_rounding_convention_beside_a_scope_answer_names_both(self) -> None:
        acts = drop(c.base_return(), "rounding.convention", P + "line2a-scope.no-f1099int-tax-exempt")
        got = lines_with(run_model_json(acts, "demo.saq.rounding-and-scope"))
        rounding = ("This return rounds every amount to whole dollars: under 50 cents is dropped, and 50 cents or more goes up. "
                    "It has no other way to round. Confirm this to go on.")
        self.assertEqual({sentence for reasons in got.values() for sentence in reasons or ()}, {rounding, SENTENCE["L2A1"]})


def run_model_json(acts: list[dict[str, object]], name: str) -> dict[str, Any]:
    return run_model(acts, name, "v73")


class MixedWithAnAmount(unittest.TestCase):
    def test_a_line_waiting_on_a_missing_amount_and_a_scope_answer_names_both_sorted(self) -> None:
        got = lines_with(loaded("box2+scope"))
        w2, scope = miq.QUESTION["w2.box2-withholding"], SENTENCE["L2A1"]
        self.assertEqual(got["25a"], [w2])
        self.assertEqual(got["2a"], [scope])
        both = sorted([w2, scope])
        self.assertEqual(got["33"], both)
        self.assertEqual(got["37"], both)




class Declaration(unittest.TestCase):
    def test_there_is_one_citizen_per_fact_each_with_its_groups_sentence_verbatim(self) -> None:
        corpus = miq._corpus()
        package = core_v1.package()
        pinned = [m for m in package["members"] if m["role"] == "input-question"]
        got: dict[str, Any] = {}
        for pin in pinned:
            body = corpus[(pin["id"], pin["version"])]
            self.assertEqual(body["schema"], "input-question.v1")
            fact = body["fact_type"]["id"].removeprefix(P)
            got.setdefault(fact, []).append(body["question"])
        expected = {f: text for _, text, ms in GROUPS for f, _, _ in ms}
        expected.update(miq.QUESTION)
        for fact in expected:
            self.assertEqual(len(got.get(fact, [])), 1, f"one citizen for {fact}")
        got = {fact: questions[0] for fact, questions in got.items() if len(questions) == 1}
        # The current core asks more questions; these keep their group's sentence.
        self.assertEqual({fact: got.get(fact) for fact in expected}, expected)
        self.assertEqual(len(GROUPS), 41)
        self.assertEqual(len({f for _, _, ms in GROUPS for f, _, _ in ms}), 41)

    def test_every_question_asks_whether_the_thing_is_present(self) -> None:
        for gid, text, _ in GROUPS:
            if gid in IS_IT_TRUE:
                continue
            with self.subTest(gid=gid):
                self.assertIn("?", text)
                # These end with a guidance sentence.
                self.assertTrue(text.endswith("?") or gid in ("EIC1", "S1B3", "S1B5", "FTC1", "FTC3", "FTC5", "M5"))
                self.assertNotRegex(text, r"(?i)\b(none of|not present|absent)\b")
                self.assertFalse(text.lower().startswith(("do you not", "did you not", "have you no")))

    def test_the_filing_status_citizen_pins_the_fact_type_the_binding_names(self) -> None:
        package = core_v1.package()
        binding = next(b for b in package["input_bindings"] if b["symbol"] == "filing_status")
        citizen = copy.deepcopy(miq._citizen("filing-status"))
        self.assertEqual(citizen["fact_type"], binding["fact_type"])
        self.assertEqual(citizen["question"], SENTENCE["FS1"])


# --- the polarity of each fact against what the rules read -------------------------------------------

# Facts whose reading rules branch on "no" as well as "yes" (the other value is a legal zero, a different path or a
# credit of $0, not only a block); every other fact is read only as "yes" (any "no" falls through to a block).
# Later cores reworded these as "Is it true that ...?" (or "Were ... absent?"): the
# question's yes records the favorable yes. Whether that framing should stay is the
# owner's open question on question polarity (docs/plans/question-rationale/).
IS_IT_TRUE = {"CG1", "CG1B", "CG1C", "CG1D", "EXC2"}
BRANCHES_ON_NO = {
    "line2a-scope.no-f1099int-tax-exempt",         # no -> the closed Form 1099-INT box 8 subtotal (Path B)
    "standard-deduction.can-be-claimed-as-dependent",  # yes -> line 4c worksheet, no -> line 3 + line 4b
    "sli-scope.not-claimed-as-dependent",          # no -> legal zero deduction
    "sli-scope.legally-obligated-for-interest",    # no -> legal zero deduction
    "f1098-scope.no-mortgage-statement",           # boolean: true -> itemized path, false -> statement path
    "eic.taxpayer-valid-ssn",                      # no -> the earned income credit answer publishes 0 (or blocks)
    "eic.not-nonresident-alien",                   # no -> credit not available
    "eic.not-qualifying-child-of-another",         # no -> credit $0
    "eic.no-unsupported-situations",               # no -> outside the computation (blocks)
    # Later cores: line 16 names the Exception 1 criteria answered no, and line 6c is
    # checked when the lump-sum election is made (no-lump-sum-election is no).
    "exception1.only-box2a-capital-gains", "exception1.no-capital-losses",
    "exception1.no-qof-deferral", "exception1.no-boxes-2b-2c-2d",
    "ss-benefits-scope.no-lump-sum-election",
    "direct-ftc.election",                         # no -> no credit, which settles the alternative minimum tax
}
# A positive-looking fact title can still contain an absence word; these are the "pos" facts that do.
POS_TITLE_HAS_ABSENCE_WORD = {"direct-ftc-scope.holding-period-16-day-met", "eic.taxpayer-valid-ssn",
                              "direct-ftc.election", "sli-scope.legally-obligated-for-interest",
                              # Later cores ask these "Is it true that ...": the question's yes records yes.
                              "exception1.only-box2a-capital-gains",
                              "exception1.no-capital-losses", "exception1.no-qof-deferral",
                              "exception1.no-boxes-2b-2c-2d", "ctc.no-puerto-rico-or-4563-exclusion"}
# "abs" facts whose title is stated positively; the question asks the opposite ("any other ...?"), so its yes records no.
ABS_WITH_POSITIVE_TITLE = {"direct-ftc-scope.all-foreign-income-on-1099div"}
ABSENCE_WORDS = ("no ", "not ", "none", "absent", "without", "neither")


def _literals(package: dict[str, Any], corpus: dict[tuple[str, str], dict[str, Any]], fact: str) -> set[str]:
    """Comparison literals and qualifying shortcut values on the package’s rule members."""
    found: set[str] = set()

    def walk(node: Any, found: set[str] = found) -> None:
        if isinstance(node, dict):
            if node.get("op") == "categorical_compare":
                left, right = node.get("left", {}), node.get("right", {})
                if left.get("name") == P + fact and right.get("op") == "category_literal":
                    found.add(str(right["value"]))
            for value in node.values():
                walk(value, found)
        elif isinstance(node, list):
            for value in node:
                walk(value, found)

    for pin in package["members"]:
        body = corpus[(pin["id"], pin["version"])]
        if str(body.get("schema", "")).startswith("rule-artifact."):
            if str(pin["id"]).endswith("-current-no"):
                continue  # An indicator that a contrary answer is on record. It supports no value.
            guard: set[str] = set()
            if "layered" in body:
                walk(body.get("when"), guard)
            # A layered guard that accepts either answer only asks whether one is on record. It supports no value.
            walk({k: v for k, v in body.items() if not (k == "when" and guard == {"yes", "no"})})
            shortcut = body.get("layered", {}).get("node", {})
            if shortcut.get("fact_type", {}).get("id") == P + fact:
                found.update(shortcut["qualifies"])
    return found


class Polarity(unittest.TestCase):
    """Each fact's flag in GROUPS (abs: the recorded "yes" asserts an absence; pos: question and record agree)
    is read against the value the rules treat as supported, and against the fact's own title."""

    corpus: dict[tuple[str, str], dict[str, Any]]
    package: dict[str, Any]
    titles: dict[str, str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.corpus = miq._corpus()
        cls.package = core_v1.package()
        cls.titles = {}
        for pin in cls.package["members"]:
            body = cls.corpus[(pin["id"], pin["version"])]
            for fact_type in body.get("fact_types", []):
                cls.titles[str(fact_type["id"]).removeprefix(P)] = str(fact_type["title"])

    def facts(self) -> list[tuple[str, str]]:
        return [(f, pol) for _, _, ms in GROUPS for f, pol, _ in ms if pol != "choice"]

    def test_no_two_facts_are_asked_about_in_the_same_words(self) -> None:
        corpus = miq._corpus()
        asked: dict[str, set[str]] = {}
        for pin in core_v1.package()["members"]:
            if pin["role"] == "input-question":
                body = corpus[(pin["id"], pin["version"])]
                asked.setdefault(body["question"], set()).add(body["fact_type"]["id"])
        # The lists of sales on Forms 1099-B and 8949 hold the same amount for each kind of sale.
        repeats = [facts for facts in asked.values() if len(facts) > 1 and not all(f.endswith("-txn") for f in facts)]
        self.assertEqual(repeats, [])

    def test_there_are_40_flagged_facts_and_filing_status_is_a_choice(self) -> None:
        self.assertEqual(len(self.facts()), 40)
        self.assertEqual([pol for _, _, ms in GROUPS for f, pol, _ in ms if f == "filing-status"], ["choice"])

    def test_the_rules_compare_each_single_valued_fact_only_with_yes(self) -> None:
        for fact, _ in self.facts():
            if fact in BRANCHES_ON_NO:
                continue
            with self.subTest(fact=fact):
                literals = _literals(self.package, self.corpus, fact)
                self.assertTrue(literals, "a reading rule compares the fact")
                self.assertEqual(literals - {"yes", "no"}, set())
                # the rules gate on "yes": a rule that branched on "no" would make "no" a supported value
                self.assertNotIn("no", literals)

    def test_the_question_yes_value_is_unsupported_for_abs_and_supported_for_pos(self) -> None:
        for fact, pol in self.facts():
            if fact in BRANCHES_ON_NO:
                continue
            with self.subTest(fact=fact):
                question_yes = "no" if pol == "abs" else "yes"
                supported = "yes"
                self.assertEqual(question_yes == supported, pol == "pos")

    def test_an_abs_fact_title_says_something_is_absent_and_a_pos_title_does_not_unless_listed(self) -> None:
        for fact, pol in self.facts():
            if fact == "f1098-scope.no-mortgage-statement":
                continue
            title = self.titles[fact].split(" Contributed categorical")[0].lower()
            has_word = any(word in title or title.startswith(word.strip()) for word in ABSENCE_WORDS)
            with self.subTest(fact=fact, pol=pol):
                if pol == "abs" and fact in ABS_WITH_POSITIVE_TITLE:
                    self.assertFalse(has_word, title)
                elif pol == "abs":
                    self.assertTrue(has_word, title)
                elif fact not in POS_TITLE_HAS_ABSENCE_WORD:
                    self.assertFalse(has_word, title)

    def test_the_boolean_fact_is_true_exactly_when_no_statement_is_recorded(self) -> None:
        fact = "f1098-scope.no-mortgage-statement"
        pol = [p for _, _, ms in GROUPS for f, p, _ in ms if f == fact]
        self.assertEqual(pol, ["abs"])
        bodies = {m["id"]: self.corpus[(m["id"], m["version"])] for m in self.package["members"]}
        line12e = json.dumps(bodies[P + "rule.form1040-line12e"])
        # Line 12e reads the fact through its effective answer, which reads the fact.
        self.assertIn(P + "f1098-scope.mortgage-statement-effective", line12e)
        effective = next(body for body in bodies.values()
                         if body.get("publishes") == P + "f1098-scope.mortgage-statement-effective")
        self.assertIn(P + fact, json.dumps(effective))


class BindingMap(unittest.TestCase):
    def test_a_symbol_the_map_does_not_name_is_looked_up_as_given(self) -> None:
        row = {"code": "DEPENDENCY_ABSENT", "missing": ["tax.us.2025.some-fact"]}
        members = [{"schema": "input-question.v1", "question": "Q?", "fact_type": {"id": "tax.us.2025.some-fact", "version": "v1"}}]
        for mapping in (None, {}, {"filing_status": "tax.us.2025.filing-status"}):
            self.assertEqual(_closure_question_reasons(row, resolved_members=members, by_symbol={}, symbol_fact_types=mapping),
                             [{"sentence": "Q?"}])

    def test_a_binding_symbol_reaches_the_question_of_its_fact_type_only_through_the_map(self) -> None:
        row = {"code": "DEPENDENCY_ABSENT", "missing": ["filing_status"]}
        members = [{"schema": "input-question.v1", "question": "Which?",
                    "fact_type": {"id": "tax.us.2025.filing-status", "version": "v1"}}]
        self.assertEqual(_closure_question_reasons(row, resolved_members=members, by_symbol={}), [])
        self.assertEqual(_closure_question_reasons(row, resolved_members=members, by_symbol={},
                                                      symbol_fact_types={"filing_status": "tax.us.2025.filing-status"}),
                         [{"sentence": "Which?"}])


if __name__ == "__main__":
    unittest.main()
