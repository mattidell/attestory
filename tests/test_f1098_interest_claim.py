"""How much of a Form 1098's interest qualifies, answered for the whole statement.

Every case runs on the mortgage slice of the core package, which also asserts
that both runners publish the same bytes.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import core_v1
from tests.helpers.mortgage_slice import run_mortgage_slice
from tests.helpers.return_act_builders import SCOPE_KEY, _add, _assert, _close, _introduce, _transition

F1098 = "tax.us.2025.f1098"
LINE8A = "tax.us.2025.schedule-a.line8a"
LINE8A_RULE = "tax.us.2025.rule.f1098-line8a"
CLAIM = f"{F1098}.interest-qualifies"
CLAIM_RULE = "tax.us.2025.rule.f1098-interest-qualifies-effective"
OPEN = f"{F1098}.interest-open-condition"
AMOUNT = f"{F1098}.interest-that-qualifies"
QUALIFIED_RULE = "tax.us.2025.rule.f1098-statement-qualified-interest"
RECORDED = f"{F1098}.recorded-interest-result"
BORROWING = (("borrowing", "demo.mortgage.borrowing.a"),)
INTEREST = 18000.0
ON = {"default": "on", "overrides": []}
OFF = {"default": "off", "overrides": []}
ORDINARY = {
    "filing-unit-owns-home": "yes", "shared-main-home": "yes", "home-is-collateral": "yes",
    "owes-the-loan": "yes", "paid-the-interest": "yes", "no-one-else-owes-it": "yes",
    "what-the-money-paid-for": "bought-the-home", "this-is-the-original-loan": "yes",
    "mortgage-credit-certificate-received": "not-received",
}
BOXES = {"box2-outstanding-principal": 300000, "box3-origination-date": "2020-05-01", "box9-number-of-properties": 1}
LOAN = {"mortgage.other-secured-home-debt": "no", "f1098.borrowing-year-ceiling": 300000}


def _keys(name: str) -> tuple[tuple[str, str], ...]:
    return (("payer", f"demo.f1098.lender.{name}"), ("statement", f"demo.f1098.stmt.{name}"))


def _link(acts: list[dict[str, Any]], claim: str, name: str, value: str) -> None:
    identity = ",".join(f"{key}={value}" for key, value in (*_keys(name), ("tax-year", "2025"), *BORROWING))
    _add(acts, "assertion", {"finding": {
        "schema": "finding.v1", "id": f"demo.link.{claim}.{name}", "fact_id": f"{F1098}.borrowing-{claim}|{identity}",
        "value": value, "basis": "attested", "evidence_ids": [],
    }})


def _acts(
    *, claim: str | None = None, answers: dict[str, str] | None = None, boxes: dict[str, Any] | None = None,
    posture: dict[str, Any] = ON, loan: dict[str, Any] | None = None, statements: tuple[str, ...] = ("a",),
    second_claim: str | None = None, extra: tuple[tuple[str, tuple[tuple[str, str], ...], str], ...] = (),
) -> list[dict[str, Any]]:
    """One or more statements. ``loan`` links them to a borrowing and gives its own answers."""
    acts: list[dict[str, Any]] = []
    for name in (
        "core_calculations.bundle.v4.json", "f1098.bundle.json", "f1098-circumstances.bundle.v2.json",
        "f1098-interest-claim.bundle.json", "mortgage-borrowing.bundle.json", "mortgage-borrowing-calculation.bundle.json",
        "workspace-posture.bundle.json",
    ):
        _add(acts, "bundle-adoption", {"bundle": core_v1.load_content(name)})
    _assert(acts, "demo.filing-status", "tax.us.2025.filing-status", (), "single")
    family = (F1098, core_v1.member_version(F1098))
    horizon = "demo.f1098.h0"
    _add(acts, "horizon-genesis", {
        "family": {"id": family[0], "version": family[1]}, "scope": dict(SCOPE_KEY), "horizon_id": horizon,
    })
    for index, name in enumerate(statements):
        keys = _keys(name)
        _introduce(acts, keys[0][1], "tax.us.mortgage-lender")
        _introduce(acts, keys[1][1], "tax.us.1098-statement")
        horizon = _transition(acts, family, horizon, f"demo.f1098.h{index + 1}",
                              f"demo.f1098.box1.{name}", f"{F1098}.box1-mortgage-interest", keys, INTEREST)
        rows = {**BOXES, **(boxes or {}), **(answers or {})}
        given = claim if index == 0 else second_claim
        if given is not None:
            rows["interest-qualifies"] = given
        for fact, value in rows.items():
            if value is not None:
                _assert(acts, f"demo.{name}.{fact}", f"{F1098}.{fact}", keys, value)
    _close(acts, f"{F1098}.source-closure", horizon, "demo.f1098.closure")
    if loan is not None:
        _introduce(acts, BORROWING[0][1], "tax.us.mortgage-borrowing-reference")
        _assert(acts, "demo.loan", "tax.us.2025.mortgage.continuing-borrowing", BORROWING, "yes")
        for name in statements:
            _link(acts, "inclusion", name, "affirmed")
        for fact, value in loan.items():
            _assert(acts, f"demo.loan.{fact}", f"tax.us.2025.{fact}", BORROWING, value)
    for index, (fact, keys, value) in enumerate(extra):
        for entity, kind in ((keys[0][1], "tax.us.mortgage-lender"), (BORROWING[0][1], "tax.us.mortgage-borrowing-reference")):
            if not any(act["payload"].get("entity", {}).get("id") == entity for act in acts):
                _introduce(acts, entity, kind)
        _assert(acts, f"demo.extra.{index}", f"{F1098}.{fact}", keys, value)
    _assert(acts, "demo.posture", "tax.us.2025.posture.ordinary-defaults", (), posture)
    return acts


def _run(**case: Any) -> Any:
    return run_mortgage_slice(_acts(**case), "demo.claim")


def _published(run: Any, symbol: str) -> list[dict[str, Any]]:
    return [dict(row.finding) for row in run.forward.publications
            if str(row.finding["symbol"]).partition("|")[0] == symbol]


def _line(run: Any) -> float | None:
    rows = _published(run, LINE8A)
    return float(rows[0]["value"]) if rows else None


def _row(run: Any, rule: str) -> dict[str, Any]:
    rows = [dict(row) for row in run.forward.dispositions if row["artifact_id"] == rule]
    assert len(rows) == 1, rows
    return rows[0]


def test_an_unanswered_statement_is_assumed_to_qualify_only_with_defaults_on() -> None:
    run = _run()
    assert _line(run) == INTEREST
    [claim] = _published(run, f"{CLAIM}-effective")
    assert claim["value"] == "all" and claim["resolution"]["level"] == "standing_default"

    off = _run(posture=OFF)
    assert _line(off) is None
    row = _row(off, CLAIM_RULE)
    assert row["code"] == "DEPENDENCY_ABSENT" and row["missing"][0] == CLAIM
    assert _line(_run(posture={"default": "on", "overrides": [{"scope": "mortgage-interest", "value": "off"}]})) is None


@pytest.mark.parametrize(("claim", "line"), [("all", INTEREST), ("none", 0.0), ("some", None), ("not-sure", None)])
@pytest.mark.parametrize("posture", [ON, OFF])
def test_the_answer_for_the_whole_statement_decides_without_a_loan(
    claim: str, line: float | None, posture: dict[str, Any],
) -> None:
    assert _line(_run(claim=claim, posture=posture)) == line


UNSETTLED: list[dict[str, Any]] = [
    {"answers": {"no-one-else-owes-it": "no"}},
    {"answers": {"this-is-the-original-loan": "no"}},
    {"answers": {"shared-main-home": "no"}},
    {"answers": {"owes-the-loan": "cannot-tell"}},
    {"answers": {"what-the-money-paid-for": "other"}},
    {"answers": {"what-the-money-paid-for": "unrelated-personal-expense"}},
    {"boxes": {"box9-number-of-properties": 2}},
    {"boxes": {"box2-outstanding-principal": None}},
    {"boxes": {"box2-outstanding-principal": 900000, "box3-origination-date": "2016-03-01"}},
]


@pytest.mark.parametrize("case", UNSETTLED, ids=lambda case: "-".join(next(iter(case.values()))))
def test_facts_that_settle_nothing_withhold_the_default_but_not_the_answer(case: dict[str, Any]) -> None:
    withheld = _run(**case)
    assert _line(withheld) is None
    assert _row(withheld, CLAIM_RULE)["code"] == "DEPENDENCY_INVALID"
    assert _line(_run(claim="all", **case)) == INTEREST


@pytest.mark.parametrize(("case", "settled", "line"), [
    ({"answers": {"home-is-collateral": "no"}}, "none", 0.0),
    ({"answers": {"paid-the-interest": "no"}}, "none", 0.0),
    ({"answers": {
        **ORDINARY, "what-the-money-paid-for": "unrelated-personal-expense",
        "loan-timing-relative-to-purchase": "no", "loan-timing-relative-to-building-or-improving": "no",
    }}, "none", 0.0),
    ({"answers": {"paid-the-interest": "paid-by-others-or-partial"}}, "some", None),
    ({"answers": {"mortgage-credit-certificate-received": "received"}}, "some", None),
    ({"boxes": {"box2-outstanding-principal": 900000}}, "some", None),
    ({"boxes": {"box2-outstanding-principal": 900000}, "answers": {"owes-the-loan": "no"}}, "some", None),
    ({"answers": ORDINARY}, "all", INTEREST),
], ids=["not-collateral", "not-paid", "personal", "paid-by-others", "certificate", "over-limit", "over-limit-not-owed", "ordinary"])
def test_facts_that_settle_the_matter_decide_it_and_contradict_another_answer(
    case: dict[str, Any], settled: str, line: float | None,
) -> None:
    run = _run(posture=OFF, **case)
    assert _published(run, RECORDED)[0]["value"] == settled
    assert _line(run) == line
    contrary = _run(claim="none" if settled == "all" else "all", **case)
    assert _line(contrary) is None
    assert _row(contrary, CLAIM_RULE)["code"] == "LAYER_CONFLICT"


def test_a_linked_loan_drops_the_assumption() -> None:
    run = _run(loan={})
    assert _line(run) is None
    assert _published(run, f"{CLAIM}-effective") == []
    assert _row(run, CLAIM_RULE)["disposition"] == "inapplicable"


def test_a_linked_loan_that_settles_the_matter_decides_it() -> None:
    assert _line(_run(answers=ORDINARY, loan=LOAN)) == INTEREST
    assert _line(_run(answers={**ORDINARY, "home-is-collateral": "no"}, loan=LOAN)) == 0.0
    assert _line(_run(answers={**ORDINARY, "this-is-the-original-loan": "no"}, loan=LOAN)) is None


@pytest.mark.parametrize("loan", [
    {}, {"mortgage.shared-original-loan": "no"}, {"mortgage.shared-no-one-else-owes-it": "no"},
], ids=["nothing-else", "refinance", "outside-co-owner"])
def test_the_answer_stands_when_the_linked_loan_settles_nothing(loan: dict[str, Any]) -> None:
    assert _line(_run(claim="all", loan=loan)) == INTEREST
    assert _line(_run(claim="none", loan=loan)) == 0.0
    assert _line(_run(claim="some", loan=loan)) is None


def test_a_linked_loans_own_answer_contradicts_the_answer_for_the_statement() -> None:
    run = _run(claim="all", loan={"mortgage.shared-credit-certificate": "received"})
    assert _line(run) is None
    assert _row(run, CLAIM_RULE)["code"] == "LAYER_CONFLICT"


def test_several_unlinked_statements_count_while_their_balances_fit_the_limit() -> None:
    for claims, expected in (({}, 36000.0), ({"claim": "all", "second_claim": "all"}, 36000.0),
                             ({"claim": "all", "second_claim": "none"}, 18000.0),
                             ({"claim": "none", "second_claim": "none"}, 0.0)):
        assert _line(_run(statements=("a", "b"), **claims)) == expected


def test_several_unlinked_statements_over_the_limit_wait_for_an_amount() -> None:
    over = {**BOXES, "box2-outstanding-principal": 400000}
    run = _run(statements=("a", "b"), boxes=over)
    assert _line(run) is None
    assert _published(run, OPEN)[0]["value"] == "several-statements"
    assert {tuple(row["missing"]) for row in run.forward.dispositions if row["artifact_id"] == QUALIFIED_RULE} == {(AMOUNT,)}
    assert _line(_run(statements=("a", "b"), boxes=over, extra=tuple(("interest-that-qualifies", _keys(name), 9000) for name in ("a", "b")))) == 18000.0


@pytest.mark.parametrize(("amount", "expected"), [(12000, 12000.0), (0, 0.0), (18000, 18000.0), (18001, None)])
@pytest.mark.parametrize("claim", [None, "some", "not-sure"])
def test_an_entered_amount_settles_the_statement(claim: str | None, amount: int, expected: float | None) -> None:
    run = _run(claim=claim, extra=(("interest-that-qualifies", _keys("a"), amount),))
    assert _line(run) == expected
    assert _published(run, OPEN)[0]["value"] == ("settled" if expected is not None else "amount-above-box-1")


@pytest.mark.parametrize("answer", ["home-is-collateral", "paid-the-interest"])
def test_a_linked_statement_needs_no_other_answer_once_none_of_it_qualifies(answer: str) -> None:
    assert _line(_run(answers={answer: "no"}, loan={})) == 0.0


def test_an_answer_for_another_payers_statement_does_not_restore_the_assumption() -> None:
    other = (("payer", "demo.f1098.lender.other"), _keys("a")[1])
    run = _run(loan={}, extra=(("interest-qualifies", other, "none"),))
    assert _line(run) is None
    assert _row(run, CLAIM_RULE)["disposition"] == "inapplicable"


def test_contradictory_loan_links_wait_even_when_the_statement_is_answered() -> None:
    acts = _acts(claim="all", loan={})
    denial = next(fact for fact in core_v1.load_content("mortgage-borrowing.bundle.json")["fact_types"]
                  if fact["id"] == f"{F1098}.borrowing-denied")
    _link(acts, "denied", "a", denial["value_schema"]["enum"][0])
    run = run_mortgage_slice(acts, "demo.claim")
    assert _published(run, f"{F1098}.borrowing-current-link-status")[0]["value"] == "conflict"
    assert _line(run) is None
    assert _published(run, OPEN)[0]["value"] == "link-conflict"


@pytest.mark.parametrize("loan", [None, {}], ids=["unlinked", "linked"])
def test_an_unsure_answer_against_a_settled_one_is_explained_as_a_conflict(loan: dict[str, Any] | None) -> None:
    run = _run(claim="not-sure", answers={"home-is-collateral": "no"}, loan=loan)
    assert _published(run, OPEN)[0]["value"] == "conflict"
    assert _published(_run(claim="not-sure", loan=loan), OPEN)[0]["value"] == "answered-not-sure"
