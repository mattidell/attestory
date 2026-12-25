"""A date of birth settles the age tests that follow from it, on both runners.

The slice holds only the birth date rules, the effective ages and what they read.
What the page asks, and the lines that move, are in ``test_people_defaults_live``.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.kernel.findings import FindingModelError
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _load
from tools.package_successor import load_corpus

P = "tax.us.2025."
RULES = ("taxpayer-over-65-effective", "spouse-over-65-effective", "birth-date.age-25-under-65",
         "ctc-child.under-17-effective", "eic-child.age-effective")
CHILD = "child=demo-child-1,tax-year=2025"
YOU, SPOUSE, KID = "birth-date.taxpayer", "birth-date.spouse", "birth-date.child"


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    members = {(m["id"], m["version"]): m for m in validation.resolved_members}
    pins = rule_scoped_closure({f"{P}rule.{name}" for name in RULES}, members, package=package)
    return slice_from_validation(package, validation, keep=lambda member: (
        (member["id"], member["version"]) in pins
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
    ))


@pytest.fixture(scope="module", autouse=True)
def _shared_slice() -> None:
    _slice()


def _run(filer: dict[str, Any], child: dict[str, Any] | None = None, status: str = "single") -> SliceRun:
    acts: list[dict[str, Any]] = []

    def add(kind: str, payload: dict[str, Any]) -> None:
        acts.append(dict(_act(len(acts), kind, payload)))

    for bundle in ("core_calculations.bundle.v4.json", "eic-questions.bundle.json", "eic-child-roster.bundle.json",
                   "ctc-child-roster.bundle.json"):
        add("bundle-adoption", {"bundle": _load(bundle)})
    rows = {f"{fact}|tax-year=2025": value for fact, value in {"filing-status": status, **filer}.items()}
    if child is not None:
        add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo-child-1", "kind": "tax.us.eic-child",
                                             "label": "Demo Child"}})
        child = {"ctc.child.claimed-as-dependent": "yes", "eic.child.relationship": "yes", **child}
        rows.update({f"{fact}|{CHILD}": value for fact, value in child.items()})
    for index, (fact, value) in enumerate(rows.items()):
        add("assertion", {"finding": _attested(f"demo.birth.{index}", P + fact, value)})
    return run_slice(_slice(), tuple(acts), "demo.birth-dates", check_parity=True)


def _value(result: SliceRun, symbol: str) -> str | None:
    return next((str(p.finding["value"]) for p in result.forward.publications
                 if p.finding["symbol"].partition("|")[0] in (symbol, P + symbol)), None)


def _row(result: SliceRun, rule: str) -> dict[str, Any]:
    return next(dict(r) for r in result.forward.dispositions if r["artifact_id"] == f"{P}rule.{rule}")


# A person reaches 65 on the day before their 65th birthday.
@pytest.mark.parametrize(("born", "over"), [("1961-01-01", "true"), ("1961-01-02", "false"), ("1930-07-04", "true")])
def test_age_65(born: str, over: str) -> None:
    assert _value(_run({YOU: born}), "tax.us.2025.taxpayer-over-65-effective") == over
    assert _value(_run({YOU: "1980-01-01", SPOUSE: born}, status="married_filing_jointly"), "tax.us.2025.spouse-over-65-effective") == over


@pytest.mark.parametrize(("born", "met"), [
    ("1960-12-31", "no"), ("1961-01-01", "yes"), ("2001-01-01", "yes"), ("2001-01-02", "no"),
])
def test_age_25_to_64(born: str, met: str) -> None:
    assert _value(_run({YOU: born}), "birth-date.age-25-under-65") == met


@pytest.mark.parametrize(("you", "spouse", "met"), [
    ("1950-01-01", "1980-01-01", "yes"), ("1980-01-01", None, "yes"), ("1950-01-01", "2004-01-01", "no"),
    ("1950-01-01", None, None),
])
def test_either_spouse_can_meet_the_25_to_64_test(you: str, spouse: str | None, met: str | None) -> None:
    result = _run({YOU: you, **({SPOUSE: spouse} if spouse else {})}, status="married_filing_jointly")
    assert _value(result, "birth-date.age-25-under-65") == met
    if met is None:
        assert _row(result, "birth-date.age-25-under-65")["missing"] == [P + SPOUSE]


@pytest.mark.parametrize(("born", "under"), [("2008-12-31", "no"), ("2009-01-01", "yes")])
def test_child_under_17(born: str, under: str) -> None:
    assert _value(_run({}, {KID: born}), "ctc.child.under-17-effective") == under


@pytest.mark.parametrize(("born", "answer", "met"), [
    ("2007-01-01", None, "yes"), ("2006-12-31", None, None),
    ("2006-12-31", "yes", "yes"), ("1990-01-01", "yes", "yes"), ("2005-01-01", "no", "no"),
])
def test_an_older_child_can_still_meet_the_earned_income_age_test(born: str, answer: str | None, met: str | None) -> None:
    result = _run({}, {KID: born, **({"eic.child.age": answer} if answer else {})})
    assert _value(result, "eic.child.age-effective") == met


@pytest.mark.parametrize(("filer", "child", "rule"), [
    ({YOU: "1980-01-01", "taxpayer-over-65": True}, None, "taxpayer-over-65-effective"),
    ({}, {KID: "2015-01-01", "ctc.child.under-17": "no"}, "ctc-child.under-17-effective"),
    ({}, {KID: "2015-01-01", "eic.child.age": "no"}, "eic-child.age-effective"),
])
def test_an_answer_against_the_birth_date_is_a_conflict(
    filer: dict[str, Any], child: dict[str, Any] | None, rule: str,
) -> None:
    assert _row(_run(filer, child), rule)["code"] == "LAYER_CONFLICT"


def test_an_age_answer_still_stands_with_no_birth_date() -> None:
    result = _run({"taxpayer-over-65": True}, {"ctc.child.under-17": "yes"})
    assert (_value(result, "tax.us.2025.taxpayer-over-65-effective"), _value(result, "ctc.child.under-17-effective")) == ("true", "yes")


def test_with_no_birth_date_the_birth_date_rules_do_not_apply() -> None:
    result = _run({"taxpayer-over-65": False}, {"ctc.child.under-17": "yes", "eic.child.age": "yes"})
    assert [row["artifact_id"] for row in result.forward.blocked] == []


@pytest.mark.parametrize("born", ["1961-13-01", "2015-02-31", "2001-02-29", "2026-01-01", "01/02/1961", "1961", "1899-12-31"])
def test_a_birth_date_must_be_a_real_date_through_2025(born: str) -> None:
    with pytest.raises(FindingModelError):
        _run({YOU: born})


@pytest.mark.parametrize("born", ["2024-02-29", "2000-02-29", "2025-12-31", "1900-01-01"])
def test_a_real_date_is_accepted(born: str) -> None:
    assert _value(_run({YOU: born}), "tax.us.2025.taxpayer-over-65-effective") is not None
