"""Stage 2B-4f: return-level credit answers on layered rules, on both runners.

Three scope answers take an ordinary default: no Puerto Rico or Form 4563
exclusion, no Form 2555 line 45 or 50 amount, and none of the situations the
earned income credit leaves out. The six credit wrappers take none. Each case
runs a complete one-child return, so the credit lines show what the answers do.
"""

from __future__ import annotations

from functools import cache
from typing import Any, cast

import pytest

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.supersession import AdoptedPackage, preview_supersession
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, SliceRun, run_slice, slice_from_validation
from tests.helpers.view_model import build_view_model
from tests.test_child_tax_credit_track1 import ONE_CHILD, build_acts, passing_child, with_tie_breaker
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _finish, _load
from tools.package_successor import load_corpus

P = "tax.us.2025."
SCOPE = "child-and-earned-income-credits"
ON: dict[str, Any] = {"default": "on", "overrides": []}
OFF: dict[str, Any] = {"default": "off", "overrides": []}
TOPIC_OFF: dict[str, Any] = {"default": "on", "overrides": [{"scope": SCOPE, "value": "off"}]}
# This topic, plus the itemized deduction amount every return's tax reads.
TOPIC_ON: dict[str, Any] = {"default": "off", "overrides": [
    {"scope": SCOPE, "value": "on"}, {"scope": "itemized-deductions", "value": "on"},
]}

EIC = "eic.no-unsupported-situations"
AMOUNTS = "ctc.sch8812.no-form-2555-line45-or-line50-amount"
TERRITORY = "ctc.no-puerto-rico-or-4563-exclusion"
PEOPLE = "children-and-dependents"
FORM_2555, FORM_4563 = "income-exclusions.no-form-2555", "income-exclusions.no-form-4563"
PUERTO_RICO = "income-exclusions.no-excluded-puerto-rico-income"
DEFAULTED = {
    EIC: "eic.no-unsupported-situations-effective",
    AMOUNTS: "ctc.sch8812.no-form-2555-amounts-effective",
    TERRITORY: "ctc.no-puerto-rico-or-4563-exclusion-effective",
}
TP_TIN, SP_TIN, CTC_SPOUSE = "odc.taxpayer-tin", "odc.spouse-tin", "ctc.spouse-ssn-or-itin"
TP_SSN, SP_SSN = "eic.taxpayer-valid-ssn", "eic.spouse-valid-ssn"
NOT_CLAIMABLE = "eic.not-claimable-as-dependent"
CLAIMABLE = "standard-deduction.can-be-claimed-as-dependent"
NO_OTHER = "ctc.no-other-dependent"
# What each Form 2555 answer publishes for the earned income credit answer.
FILED = {FORM_2555: "eic.form-2555-filed.recorded", AMOUNTS: "eic.form-2555-filed.line2b-amount"}
WITHHELD = (
    EIC, AMOUNTS, TERRITORY, FORM_2555, FORM_4563, PUERTO_RICO,
    TP_TIN, SP_TIN, CTC_SPOUSE, NOT_CLAIMABLE, TP_SSN, SP_SSN, NO_OTHER,
    "senior-deduction.taxpayer-valid-ssn", "senior-deduction.spouse-valid-ssn",
)
ROOTS = (
    "ctc-sch8812-line-14", "ctc-sch8812-line-18a", "ctc-sch8812-line-18a-zero-16b", "ctc-sch8812-line-27",
    "eic-answer.no-unsupported-situations", "eic-answer.not-claimable-as-dependent",
    *(f"{fact}-effective" for fact in (TP_TIN, SP_TIN, CTC_SPOUSE, NOT_CLAIMABLE)),
)


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    members = {(m["id"], m["version"]): m for m in validation.resolved_members}
    pins = rule_scoped_closure({f"{P}rule.{name}" for name in ROOTS}, members, package=package)
    return slice_from_validation(package, validation, keep=lambda member: (
        (member["id"], member["version"]) in pins
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
    ))


@cache
def _base(status: str) -> tuple[dict[str, Any], ...]:
    """A one-child return with every answer this module varies left out."""
    raw = with_tie_breaker(build_acts(
        wages=30000.0, filing_status=status, children=ONE_CHILD, eic_spouse_ssn=None,
        return_answers={P + name: None for name in (EIC, TERRITORY, TP_SSN, NOT_CLAIMABLE, NO_OTHER, CTC_SPOUSE)},
    ))
    payloads = [cast(dict[str, Any], act["payload"]) for act in raw]
    held = {payload["bundle"]["id"] for payload in payloads if "bundle" in payload}
    for name in (
        "sch8812-line2b-questions.bundle.v1.json", "odc-return-questions.bundle.json",
        "income-exclusions.bundle.json", "workspace-posture.bundle.json",
        "senior-and-dependent-deductions.vocabulary.bundle.json",
    ):
        bundle = _load(name)
        if bundle["id"] not in held:
            raw.append(_act(len(raw), "bundle-adoption", {"bundle": bundle}))
    withheld = tuple(P + name for name in WITHHELD)
    return _without(_finish(raw, note=f"credits.{status}", withhold=withheld), withheld)


def _without(acts: Any, fact_types: tuple[str, ...]) -> tuple[dict[str, Any], ...]:
    """The same acts, renumbered, with no answer to any of ``fact_types``."""
    kept = [act for act in acts
            if str(act["payload"].get("finding", {}).get("fact_id", "")).split("|", 1)[0] not in fact_types]
    return tuple({**act, "act_id": f"demo.credits.act.{i}", "committed_against": i} for i, act in enumerate(kept))


def _assertion(index: int, fact: str, value: Any) -> dict[str, Any]:
    return dict(_act(index, "assertion", {
        "finding": _attested(f"demo.answer.{fact}", f"{P}{fact}|tax-year=2025", value),
    }))


def _acts(answers: dict[str, str], posture: dict[str, Any] | None, status: str = "single") -> tuple[dict[str, Any], ...]:
    given: dict[str, Any] = {TP_SSN: "yes", NO_OTHER: "yes", **answers}
    if posture is not None:
        given["posture.ordinary-defaults"] = posture
    return complete_acts(given, status)


def complete_acts(given: dict[str, Any], status: str = "single") -> tuple[dict[str, Any], ...]:
    """The base return with ``given`` answered after it."""
    base = _base(status)
    return (*base, *(_assertion(len(base) + i, fact, value) for i, (fact, value) in enumerate(given.items())))


def _run(answers: dict[str, str] | None = None, posture: dict[str, Any] | None = None, status: str = "single") -> SliceRun:
    return run_slice(_slice(), _acts(answers or {}, posture, status), "demo.credits.layered", check_parity=True)


def _value(result: SliceRun, name: str) -> str | None:
    return next((str(p.finding["value"]) for p in result.forward.publications if p.finding["symbol"] == P + name), None)


def _resolution(result: SliceRun, name: str) -> dict[str, Any]:
    finding = next(p.finding for p in result.forward.publications if p.finding["symbol"] == P + name)
    return dict(finding["resolution"])


def _row(result: SliceRun, rule: str) -> dict[str, Any]:
    (row,) = [r for r in result.forward.dispositions if r["artifact_id"] == f"{P}rule.{rule}"]
    return dict(row)


def _provenance(resolution: dict[str, Any]) -> dict[str, str]:
    return {item["source"].removeprefix(P): item["provenance"] for item in resolution["items"]}


@pytest.mark.parametrize("posture", [ON, TOPIC_ON], ids=["workspace-on", "topic-on"])
def test_one_child_return_computes_its_credits_without_a_scope_answer(posture: dict[str, Any]) -> None:
    result = _run(posture=posture)
    blocked = [row["artifact_id"].removeprefix(f"{P}rule.") for row in result.forward.blocked]
    assert [rule for rule in blocked if rule.startswith(("ctc", "eic", "odc"))] == []
    assert {name: _value(result, name) for name in (
        "ctc.sch8812.line-2d", "ctc.sch8812.line-14", "ctc.sch8812.line-18a", "ctc.form1040-line28",
    )} == {
        "ctc.sch8812.line-2d": "0", "ctc.sch8812.line-14": "1475",
        "ctc.sch8812.line-18a": "30000", "ctc.form1040-line28": "725",
    }
    for effective in DEFAULTED.values():
        resolution = _resolution(result, effective)
        assert _value(result, effective) == "yes"
        assert "said" not in _provenance(resolution).values()
        assert resolution["posture"]["scope"] == SCOPE


@pytest.mark.parametrize("posture", [OFF, TOPIC_OFF], ids=["off", "topic-off"])
def test_with_the_posture_off_each_scope_question_is_asked(posture: dict[str, Any]) -> None:
    result = _run(posture=posture)
    for fact, effective in DEFAULTED.items():
        row = _row(result, effective)
        assert (row["disposition"], row["code"]) == ("blocked", "DEPENDENCY_ABSENT")
        assert P + fact in row["missing"]
    assert _value(result, "ctc.sch8812.line-14") is None


@pytest.mark.parametrize("posture", [ON, OFF], ids=["on", "off"])
@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize("fact", DEFAULTED)
def test_a_recorded_answer_is_used_as_said(fact: str, answer: str, posture: dict[str, Any] | None) -> None:
    result = _run({fact: answer}, posture)
    if (fact, answer) == (AMOUNTS, "no") and posture is ON:
        # An amount on Form 2555 also means the form is filed.
        assert _value(result, DEFAULTED[EIC]) == "no"
    resolution = _resolution(result, DEFAULTED[fact])
    assert _value(result, DEFAULTED[fact]) == answer
    assert resolution["level"] == "shortcut" and "posture" not in resolution
    assert _provenance(resolution)[fact] == "said"
    if answer == "no":
        assert _value(result, "ctc.sch8812.line-14") is None


@pytest.mark.parametrize("posture", [ON, OFF], ids=["on", "off"])
@pytest.mark.parametrize(("proofs", "fact"), [
    ((EIC,), AMOUNTS), ((FORM_2555,), AMOUNTS), ((PUERTO_RICO, FORM_4563), TERRITORY),
])
def test_another_answer_proves_a_schedule_8812_answer(
    proofs: tuple[str, ...], fact: str, posture: dict[str, Any] | None,
) -> None:
    result = _run(dict.fromkeys(proofs, "yes"), posture)
    resolution = _resolution(result, DEFAULTED[fact])
    assert _value(result, DEFAULTED[fact]) == "yes"
    assert resolution["level"] == "granular" and "posture" not in resolution


@pytest.mark.parametrize("posture", [ON, OFF], ids=["on", "off"])
@pytest.mark.parametrize("filed", [FORM_2555, AMOUNTS])
def test_a_recorded_form_2555_decides_the_earned_income_answer(filed: str, posture: dict[str, Any] | None) -> None:
    result = _run({filed: "no"}, posture)
    assert _value(result, DEFAULTED[EIC]) == "no"
    assert _provenance(_resolution(result, DEFAULTED[EIC])) == {
        EIC: "missing", **dict.fromkeys(FILED.values(), "missing"), FILED[filed]: "derived",
    }
    assert _row(result, "ctc-filer-gate")["code"] == "DEPENDENCY_INVALID"


def test_a_filed_form_2555_asks_about_its_amounts() -> None:
    """Line 2b asks its own question, and that answer still settles it."""
    asked = _run({FORM_2555: "no"}, ON)
    assert _value(asked, DEFAULTED[AMOUNTS]) is None
    row = _row(asked, "ctc-sch8812-line-2b")
    assert (row["disposition"], row["code"], row["missing"]) == ("blocked", "DEPENDENCY_ABSENT", [P + AMOUNTS])
    assert _value(_run({FORM_2555: "no", AMOUNTS: "yes"}, ON), "ctc.sch8812.line-2b") == "0"
    refused = _run({FORM_2555: "no", AMOUNTS: "no"}, ON)
    assert _row(refused, "ctc-sch8812-line-2b")["code"] == "DEPENDENCY_INVALID"


@pytest.mark.parametrize("posture", [ON, OFF], ids=["on", "off"])
@pytest.mark.parametrize("fact", [PUERTO_RICO, FORM_4563])
def test_an_exclusion_settles_the_child_credit_answer(fact: str, posture: dict[str, Any] | None) -> None:
    """Each is one of that answer's two parts, so nothing is left to ask."""
    result = _run({fact: "no"}, posture)
    assert _value(result, DEFAULTED[TERRITORY]) == "no"
    assert {_row(result, f"ctc-sch8812-line-{line}")["code"] for line in ("2a", "2c")} == {"DEPENDENCY_INVALID"}


def test_one_part_alone_does_not_prove_the_child_credit_answer() -> None:
    for fact in (PUERTO_RICO, FORM_4563):
        assert _row(_run({fact: "yes"}), DEFAULTED[TERRITORY])["code"] == "DEPENDENCY_ABSENT"
        assert "posture" in _resolution(_run({fact: "yes"}, ON), DEFAULTED[TERRITORY])


# (wrapper fact, its answer that a proof gives, the contrary answer, a proving answer, filing status)
WRAPPERS = [
    pytest.param(TP_TIN, "yes", "no", TP_SSN, "single", id=TP_TIN),
    pytest.param(SP_TIN, "yes", "no", SP_SSN, "married_filing_jointly", id=SP_TIN),
    pytest.param(CTC_SPOUSE, "yes", "no", SP_TIN, "married_filing_jointly", id=CTC_SPOUSE),
]


@pytest.mark.parametrize("posture", [ON, OFF], ids=["on", "off"])
@pytest.mark.parametrize(("fact", "proved", "contrary", "proof", "status"), WRAPPERS)
def test_a_wrapper_is_said_or_proved_or_asked_and_never_assumed(
    fact: str, proved: str, contrary: str, proof: str, status: str, posture: dict[str, Any] | None,
) -> None:
    rule = f"{fact}-effective"
    silent = {TP_SSN: "no"} if proof == TP_SSN else {}
    asked = _row(_run(silent, posture, status), rule)
    assert (asked["code"], asked["missing"]) == ("DEPENDENCY_ABSENT", [P + fact])
    by_proof = _run({proof: "yes"}, posture, status)
    assert (_value(by_proof, rule), _resolution(by_proof, rule)["level"]) == (proved, "granular")
    said = _run({**silent, fact: contrary}, posture, status)
    assert (_value(said, rule), _resolution(said, rule)["level"]) == (contrary, "shortcut")
    conflict = _row(_run({proof: "yes", fact: contrary}, posture, status), rule)
    assert conflict["code"] == "LAYER_CONFLICT"


def test_not_claimable_reads_line_12a() -> None:
    rule = f"{NOT_CLAIMABLE}-effective"
    proved = _run()
    assert (_value(proved, rule), _resolution(proved, rule)["level"]) == ("yes", "granular")
    assert _row(_run({NOT_CLAIMABLE: "no"}), rule)["code"] == "LAYER_CONFLICT"


def test_no_other_dependent_is_assumed_when_none_is_on_record() -> None:
    effective = f"{NO_OTHER.replace('no-', '')}-effective"
    result = run_slice(_slice(), _without(_acts({}, ON), (P + NO_OTHER,)), "demo.credits.other", check_parity=True)
    assert _value(result, effective) == "yes"
    assert _resolution(result, effective)["posture"]["scope"] == PEOPLE
    asked = run_slice(_slice(), _without(_acts({}, OFF), (P + NO_OTHER,)), "demo.credits.other-off", check_parity=True)
    assert (_row(asked, effective)["code"], P + NO_OTHER in _row(asked, effective)["missing"]) == ("DEPENDENCY_ABSENT", True)


# The ordinary answers about each listed child, and what each one's test then counts.
ORDINARY = {
    "ctc.child.lived-with-you": "ctc.child.lived-with-you-met",
    "ctc.child.no-over-half-support": "ctc.child.no-support-met",
    "ctc.child.citizen-or-resident": "ctc.child.citizen-met",
    "eic.child.joint-return": "ctc.child.joint-return-met",
    "eic.child.residency": "eic.child.residency-met",
    "dtb.child.another-could-claim": "dtb.child.tie-breaker-clear",
}


def _family(posture: dict[str, Any], kids: int = 2, **answers: str) -> SliceRun:
    """A return whose children have no ordinary answer recorded, but for ``answers`` about the first."""
    raw = with_tie_breaker(build_acts(
        wages=30000.0, filing_status="single", children={f"demo-child-{i}": passing_child() for i in range(1, kids + 1)},
    ))
    acts = _without(_finish(raw, note=f"credits.people.{kids}"), tuple(P + fact for fact in ORDINARY))
    given: dict[str, Any] = {"posture.ordinary-defaults|tax-year=2025": posture}
    given.update({f"{name.replace('__', '.').replace('_', '-')}|child=demo-child-1,tax-year=2025": value
                  for name, value in answers.items()})
    extra = tuple(dict(_act(len(acts) + i, "assertion", {
        "finding": _attested(f"demo.people.{i}", P + fact, value)})) for i, (fact, value) in enumerate(given.items()))
    return run_slice(_slice(), (*acts, *extra), f"demo.credits.people.{kids}", check_parity=True)


def _assumed(result: SliceRun) -> dict[str, str]:
    """Each assumed answer, by the exact fact it is about."""
    return {str(p.finding["resolved_input"]["fact_id"]).removeprefix(P): str(p.finding["value"])
            for p in result.forward.publications
            if "resolved_input" in p.finding and "resolution" in p.finding}


def test_each_listed_child_gets_its_own_assumed_answers() -> None:
    result = _family(ON)
    assert _value(result, "ctc.child-count") == "2"
    assumed = _assumed(result)
    for fact in ORDINARY:
        about = {fact_id: value for fact_id, value in assumed.items() if fact_id.startswith(fact)}
        expected = "no" if fact.startswith("dtb") else "yes"
        assert about == {f"{fact}|child=demo-child-{i},tax-year=2025": expected for i in (1, 2)}, fact


def test_an_answer_about_one_child_replaces_only_that_childs_assumption() -> None:
    result = _family(ON, ctc__child__lived_with_you="yes")
    about = [fact_id for fact_id in _assumed(result) if fact_id.startswith("ctc.child.lived-with-you")]
    assert about == ["ctc.child.lived-with-you|child=demo-child-2,tax-year=2025"]
    assert _value(result, "ctc.child-count") == "2"
    # An answer that fails the test holds the credit back; the other child's assumption can't cover for it.
    assert _value(_family(ON, ctc__child__lived_with_you="no"), "ctc.child-count") is None


def _met(result: SliceRun, test: str) -> dict[str, str]:
    """A per-child test's published result, by child."""
    return {finding["symbol"].split("child=")[1].split(",")[0]: str(finding["value"])
            for finding in (p.finding for p in result.forward.publications) if finding["symbol"].startswith(P + test + "|")}


def test_a_child_who_lived_elsewhere_did_not_live_with_the_filer_in_the_united_states() -> None:
    result = _family(ON, ctc__child__lived_with_you="no")
    assert _met(result, "eic.child.residency-met") == {"demo-child-1": "0", "demo-child-2": "1"}


def test_a_child_not_in_the_united_states_is_asked_about_living_with_the_filer() -> None:
    result = _family(ON, eic__child__residency="no")
    assert _met(result, "ctc.child.lived-with-you-met") == {"demo-child-2": "1"}
    missing = {name for row in result.forward.blocked for name in row["missing"]}
    assert P + "ctc.child.lived-with-you" in missing


@pytest.mark.parametrize("answer", ["no", "yes"])
def test_being_claimable_decides_what_is_assumed_about_being_claimed(answer: str) -> None:
    acts = _without(_acts({}, ON), (P + CLAIMABLE,))
    acts = (*acts, _assertion(len(acts), CLAIMABLE, answer))
    result = run_slice(_slice(), acts, f"demo.credits.claimable-{answer}", check_parity=True)
    assert _value(result, f"{NOT_CLAIMABLE}-effective") == ("yes" if answer == "no" else None)


def test_a_filer_someone_can_claim_is_not_assumed_unclaimable() -> None:
    acts = _without(_acts({NOT_CLAIMABLE: "no"}, ON), (P + CLAIMABLE,))
    result = run_slice(_slice(), acts, "demo.credits.claimable-contrary", check_parity=True)
    assert CLAIMABLE not in _assumed(result)
    other = run_slice(_slice(), _without(_acts({}, ON), (P + CLAIMABLE,)), "demo.credits.claimable-none", check_parity=True)
    assert _assumed(other)[CLAIMABLE] == "no"


def test_no_child_means_no_assumption_about_one() -> None:
    assert not [fact_id for fact_id in _assumed(_family(ON, kids=0)) if ".child." in fact_id]


def test_with_the_posture_off_each_childs_answer_is_asked() -> None:
    result = _family(OFF, kids=1)
    assert _value(result, "ctc.child-count") is None
    missing = {name for row in result.forward.blocked for name in row["missing"]}
    assert {P + fact for fact in ORDINARY} <= missing


@pytest.mark.parametrize(("answers", "effective", "sides"), [
    ({EIC: "yes", FORM_2555: "no"}, DEFAULTED[EIC], (EIC, FILED[FORM_2555])),
    ({EIC: "yes", AMOUNTS: "no"}, DEFAULTED[AMOUNTS], (AMOUNTS, f"{EIC}-current-yes")),
    ({FORM_2555: "yes", AMOUNTS: "no"}, DEFAULTED[AMOUNTS], (AMOUNTS, f"{FORM_2555}-current-yes")),
    ({TERRITORY: "yes", PUERTO_RICO: "no"}, DEFAULTED[TERRITORY], (TERRITORY, "ctc.puerto-rico-income-excluded")),
    ({TERRITORY: "yes", FORM_4563: "no"}, DEFAULTED[TERRITORY], (TERRITORY, "ctc.form-4563-filed")),
    ({TERRITORY: "no", PUERTO_RICO: "yes", FORM_4563: "yes"}, DEFAULTED[TERRITORY],
     (TERRITORY, "ctc.form-4563-filed", "ctc.puerto-rico-income-excluded")),
])
def test_an_answer_against_a_proof_is_a_conflict_naming_both_sides(
    answers: dict[str, str], effective: str, sides: tuple[str, ...],
) -> None:
    row = _row(_run(answers), effective)
    assert row["code"] == "LAYER_CONFLICT"
    conflict = row["resolution"]["conflict"]
    assert (conflict["shortcut"]["source"], [c["source"] for c in conflict["children"]]) == (
        P + sides[0], [P + side for side in sides[1:]])


def test_the_preview_names_the_form_2555_answer_an_earned_income_answer_would_supersede() -> None:
    record = _acts({FORM_2555: "no", AMOUNTS: "yes"}, ON)
    slice_ = _slice()
    adopted = AdoptedPackage(slice_.package, slice_.members, slice_.schemas)
    preview = preview_supersession(record, adopted, [_assertion(len(record), EIC, "yes")])
    assert [row["finding_id"] for row in preview["supersede"]] == [f"demo.answer.{FORM_2555}"]
    assert preview["not_retractable"] == []


@pytest.mark.parametrize(("general", "specific"), [(EIC, FORM_2555), (TERRITORY, FORM_4563), (TERRITORY, PUERTO_RICO)])
def test_a_shared_fact_replaces_the_general_answer_it_contradicts(general: str, specific: str) -> None:
    record = _acts({general: "yes"}, ON)
    slice_ = _slice()
    adopted = AdoptedPackage(slice_.package, slice_.members, slice_.schemas)
    preview = preview_supersession(record, adopted, [_assertion(len(record), specific, "no")])
    assert [row["finding_id"] for row in preview["supersede"]] == [f"demo.answer.{general}"]
    agrees = preview_supersession(record, adopted, [_assertion(len(record), specific, "yes")])
    assert agrees["supersede"] == []


def test_every_assumed_answer_shows_in_the_tree_with_its_topic() -> None:
    nodes = build_view_model(_run(posture=ON))["assumptionTree"]["nodes"].values()
    by_symbol = {node["symbol"].removeprefix(P): node for node in nodes}
    for effective in DEFAULTED.values():
        node = by_symbol[effective]
        assert {entry["posture"]["scope"] for entry in node["assumed"]} == {SCOPE}
        assert node["leftWithPerson"]
