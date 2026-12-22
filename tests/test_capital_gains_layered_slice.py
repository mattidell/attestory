"""Stage 2B-4e: the box 4 presence on its layered rule, on both runners.

The other capital gains questions take declared defaults, witnessed live in
``test_capital_gains_layered_live.py``.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _load
from tools.package_successor import load_corpus

P = "tax.us.2025."
SCOPE = "capital-gains"
ON: dict[str, Any] = {"default": "on", "overrides": []}
OFF: dict[str, Any] = {"default": "off", "overrides": []}
TOPIC_OFF: dict[str, Any] = {"default": "on", "overrides": [{"scope": SCOPE, "value": "off"}]}
TOPIC_ON: dict[str, Any] = {"default": "off", "overrides": [{"scope": SCOPE, "value": "on"}]}
PRESENT = "f1099b.no-sale-box4-present"
AMOUNT = "f1099b.no-sale-box4-withholding"
EFFECTIVE = f"{P}f1099b.no-sale-box4-effective-presence"


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    wanted = {f"{P}rule.f1099b.no-sale-box4-{name}" for name in (
        "effective-presence", "positive-total", "positive-recorded")}
    return slice_from_validation(package, validation, keep=lambda member: (
        member["id"] in wanted
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
    ))


def _run(posture: dict[str, Any] | None, **answers: Any) -> SliceRun:
    names = ("f1099b-no-sale-box4.bundle.json", "workspace-posture.bundle.json")
    acts = [dict(_act(i, "bundle-adoption", {"bundle": _load(name)})) for i, name in enumerate(names)]
    given = {name.replace("_", "-"): value for name, value in answers.items()}
    facts = {"present": PRESENT, "amount": AMOUNT}
    rows = [(facts[name], value) for name, value in given.items()]
    if posture is not None:
        rows.append(("posture.ordinary-defaults", posture))
    for fact, value in rows:
        acts.append(dict(_act(len(acts), "assertion", {
            "finding": _attested(f"demo.answer.{fact}", f"{P}{fact}|tax-year=2025", value),
        })))
    return run_slice(_slice(), tuple(acts), "demo.capital-gains.box4", check_parity=True)


def _presence(result: SliceRun) -> dict[str, Any] | None:
    return next((dict(p.finding) for p in result.forward.publications if p.finding["symbol"] == EFFECTIVE), None)


def _row(result: SliceRun) -> dict[str, Any]:
    (row,) = [r for r in result.forward.dispositions if r["artifact_id"] == f"{P}rule.f1099b.no-sale-box4-effective-presence"]
    return dict(row)


@pytest.mark.parametrize("posture", [ON, TOPIC_ON], ids=["workspace-on", "topic-on"])
def test_with_the_posture_on_no_statement_is_assumed(posture: dict[str, Any]) -> None:
    finding = _presence(_run(posture))
    assert finding is not None and finding["value"] == "no"
    assert finding["resolution"]["posture"]["scope"] == SCOPE


@pytest.mark.parametrize("posture", [None, OFF, TOPIC_OFF], ids=["absent", "off", "topic-off"])
def test_with_the_posture_off_the_presence_is_asked(posture: dict[str, Any] | None) -> None:
    row = _row(_run(posture))
    assert (row["disposition"], row["code"]) == ("blocked", "DEPENDENCY_ABSENT")
    assert P + PRESENT in row["missing"]


@pytest.mark.parametrize("posture", [ON, None], ids=["on", "off"])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_a_recorded_answer_is_used_as_said(answer: str, posture: dict[str, Any] | None) -> None:
    finding = _presence(_run(posture, present=answer))
    assert finding is not None and (finding["value"], finding["resolution"]["level"]) == (answer, "shortcut")


@pytest.mark.parametrize("posture", [ON, None], ids=["on", "off"])
def test_a_positive_amount_decides_the_presence_and_conflicts_with_no(posture: dict[str, Any] | None) -> None:
    decided = _presence(_run(posture, amount=25))
    assert decided is not None and decided["value"] == "yes"
    assert _row(_run(posture, amount=25, present="no"))["code"] == "LAYER_CONFLICT"


def test_every_fact_a_default_waits_on_exists_in_the_package() -> None:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    known = {
        fact["id"] for member in package["members"]
        for fact in (corpus.get((member["id"], member["version"])) or {}).get("fact_types", [])
    }
    named = {
        name for binding in package["input_bindings"] if (when := binding.get("when_recorded"))
        for name in (*when.get("fact_types", ()), *(row["fact_type"] for row in when.get("answers", ())))
    }
    assert named and named <= known
