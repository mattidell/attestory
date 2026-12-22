"""Rule-slice grid for 2B-1c: spouse TIN gates and Schedule 8812 line 18a.

Verifies on both the forward and reference runners (via ``run_slice``):
- ``rule.ctc.spouse-ssn-or-itin-effective`` and ``rule.odc.spouse-tin-effective``
  are inapplicable unless ``filing_status == married_filing_jointly``.
- ``rule.ctc-sch8812-line-18a`` reads ``eic.no-unsupported-situations`` only
  when both Schedule 8812 Part II-A stops are positive: line 16b > 0 (at least
  one qualifying child under 17 with a valid SSN) and line 16a > 0 (unused
  credit remains after Part I line 14).
- A known-zero line 16b short-circuits line 18a to 0 without waiting on
  line 16a.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.test_child_tax_credit_track1 import (
    ONE_CHILD,
    SPOUSE,
    SPOUSE_PROOFS,
    UNSUP,
    build_acts as build_ctc_acts,
    with_tie_breaker,
)
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _finish, _load
from tools.package_successor import load_corpus

YEAR = "2025"
P = "tax.us.2025."
CTC_SPOUSE_EFF = P + "rule.ctc.spouse-ssn-or-itin-effective"
ODC_SPOUSE_EFF = P + "rule.odc.spouse-tin-effective"
CTC_SPOUSE_GATE = P + "rule.ctc-spouse-gate"
ODC_SPOUSE_GATE = P + "rule.odc-spouse-gate"
EIC_UNSUP_EFF = P + "rule.eic.no-unsupported-situations-effective"
LINE_16A_RULE = P + "rule.ctc-sch8812-line-16a"
LINE_18A_RULE = P + "rule.ctc-sch8812-line-18a"
LINE_18A_ZERO_RULE = P + "rule.ctc-sch8812-line-18a-zero-16b"
LINE_19_RULE = P + "rule.ctc-sch8812-line-19"
LINE_20_RULE = P + "rule.ctc-sch8812-line-20"

CTC_SPOUSE_FACT = P + "ctc.spouse-ssn-or-itin"
ODC_SPOUSE_FACT = P + "odc.spouse-tin"
UNSUP_FACT = P + "eic.no-unsupported-situations"
UNSUP_EFF = P + "eic.no-unsupported-situations-effective"
TP_SSN_FACT = P + "eic.taxpayer-valid-ssn"
W2_BOX1 = P + "w2.box1-wages"
W2_FAMILY = P + "w2"
W2_CLOSURE = P + "w2.source-closure"
CTC_FAMILY = P + "ctc.child-roster"
CTC_CLOSURE = P + "ctc.child-roster.source-closure"
ODC_CHILD_FAMILY = P + "odc.child-roster"
ODC_CHILD_CLOSURE = P + "odc.child-roster.source-closure"
ODC_REL_FAMILY = P + "odc.relative-roster"
ODC_REL_CLOSURE = P + "odc.relative-roster.source-closure"

SLICE_RULES = frozenset({
    CTC_SPOUSE_EFF,
    ODC_SPOUSE_EFF,
    CTC_SPOUSE_GATE,
    ODC_SPOUSE_GATE,
    LINE_16A_RULE,
    LINE_18A_RULE,
    LINE_18A_ZERO_RULE,
    LINE_19_RULE,
    LINE_20_RULE,
})


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    members = {(m["id"], m["version"]): m for m in validation.resolved_members}
    pins = rule_scoped_closure(set(SLICE_RULES), members, package=package)
    return slice_from_validation(
        package,
        validation,
        keep=lambda member: (
            (member["id"], member["version"]) in pins
            or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
        ),
    )


def _close_empty(
    acts: list[dict[str, Any]],
    *,
    family: str,
    closure_fact_type: str,
    tag: str,
) -> None:
    scope = {"tax-year": YEAR, "subject": "demo.primary"}
    h_id = f"demo.h.{tag}.0"
    acts.append(_act(len(acts), "horizon-genesis", {
        "family": {"id": family, "version": "v1"},
        "scope": scope,
        "horizon_id": h_id,
    }))
    fid = fact_id_for(closure_fact_type, (("family-horizon", h_id), ("tax-year", YEAR)))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested(f"demo.close.{tag}", fid, True),
    }))


def _build_minimal_childless_acts(*, filing_status: str) -> tuple[dict[str, Any], ...]:
    """Minimal childless return where Part I (line 16a) is intentionally uncomputable."""
    acts: list[dict[str, Any]] = []
    for bundle in (
        "core_calculations.bundle.v4.json",
        "w2.bundle.v3.json",
        "eic-questions.bundle.json",
        "eic-child-roster.bundle.json",
        "ctc-child-roster.bundle.json",
        "ctc-return-questions.bundle.json",
        "odc-child-roster.bundle.json",
        "odc-relative-roster.bundle.json",
        "odc-return-questions.bundle.json",
        "senior-and-dependent-deductions.vocabulary.bundle.json",
    ):
        acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load(bundle)}))

    acts.append(_act(len(acts), "assertion", {
        "finding": _attested("demo.filing-status", f"{P}filing-status|tax-year={YEAR}", filing_status),
    }))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested("demo.rounding", f"rounding.convention|tax-year={YEAR}", "half_up"),
    }))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested("demo.tp-ssn", f"{TP_SSN_FACT}|tax-year={YEAR}", "yes"),
    }))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested("demo.no-odc", f"{P}ctc.no-other-dependent|tax-year={YEAR}", "yes"),
    }))

    scope = {"tax-year": YEAR, "subject": "demo.primary"}
    w2_h0 = "demo.h.w2.0"
    w2_h1 = "demo.h.w2.1"
    w2_fid = f"{W2_BOX1}|employer=demo.emp-1,w2-slip=demo.w2-1,tax-year={YEAR}"
    acts.append(_act(len(acts), "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": "demo.emp-1", "kind": "tax.us.employer", "label": "Demo Employer"},
    }))
    acts.append(_act(len(acts), "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": "demo.w2-1", "kind": "tax.us.w2-slip", "label": "Demo W-2"},
    }))
    acts.append(_act(len(acts), "horizon-genesis", {
        "family": {"id": W2_FAMILY, "version": "v2"},
        "scope": scope,
        "horizon_id": w2_h0,
    }))
    acts.append(_act(len(acts), "member-transition", {
        "family": {"id": W2_FAMILY, "version": "v2"},
        "scope": scope,
        "member": {"action": "assert", "finding": _attested("demo.w2.box1", w2_fid, 30000.0)},
        "successor": {"id": w2_h1, "predecessor": w2_h0},
    }))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested(
            "demo.close.w2",
            fact_id_for(W2_CLOSURE, (("family-horizon", w2_h1), ("tax-year", YEAR))),
            True,
        ),
    }))

    _close_empty(acts, family=ODC_CHILD_FAMILY, closure_fact_type=ODC_CHILD_CLOSURE, tag="odc-child")
    _close_empty(acts, family=ODC_REL_FAMILY, closure_fact_type=ODC_REL_CLOSURE, tag="odc-rel")
    _close_empty(acts, family=CTC_FAMILY, closure_fact_type=CTC_CLOSURE, tag="ctc")
    return tuple(acts)


def _build_complete_child_acts(
    *,
    wages: float,
    filing_status: str,
    spouse_tin: str | None = None,
    no_unsupported: str | None = None,
    tag: str,
) -> tuple[dict[str, Any], ...]:
    """Complete return with one qualifying child so Part I (line 16a) publishes."""
    return_answers: dict[str, str | None] = {UNSUP: no_unsupported}
    withhold: list[str] = []
    if no_unsupported is None:
        withhold.append(UNSUP)
    eic_spouse_ssn: str | None = "yes"
    if filing_status == "married_filing_jointly":
        return_answers[SPOUSE] = spouse_tin
        if spouse_tin is None:
            eic_spouse_ssn = None
            withhold.extend((SPOUSE, *SPOUSE_PROOFS))
    raw = with_tie_breaker(build_ctc_acts(
        wages=wages,
        filing_status=filing_status,
        children=ONE_CHILD,
        return_answers=return_answers,
        eic_spouse_ssn=eic_spouse_ssn,
    ))
    # Give Part I line 2b its direct "yes" answer so line 16a does not depend on
    # eic.no-unsupported-situations when testing line 18a with UNSUP withheld.
    raw.append(_act(len(raw), "bundle-adoption", {"bundle": _load("sch8812-line2b-questions.bundle.v1.json")}))
    raw.append(_act(len(raw), "assertion", {
        "finding": _attested(
            f"demo.2b1c.{tag}.l2b",
            f"{P}ctc.sch8812.no-form-2555-line45-or-line50-amount|tax-year={YEAR}",
            "yes",
        ),
    }))
    finished = _finish(raw, note=tag, withhold=tuple(withhold))
    return tuple(finished)


def _disp(result: Any, rule_id: str) -> dict[str, Any]:
    return next(row for row in result.forward.dispositions if row.get("artifact_id") == rule_id)


def _waiting_on_eic_answer(result: Any) -> list[str]:
    """Every blocked rule that reads the EIC answer, apart from the rule that resolves it."""
    return [
        row["artifact_id"] for row in result.forward.blocked
        if row["artifact_id"] != EIC_UNSUP_EFF and {UNSUP_FACT, UNSUP_EFF} & set(row.get("missing") or [])
    ]


def _pubs(result: Any) -> dict[str, str]:
    return {str(pub.finding["symbol"]): str(pub.finding["value"]) for pub in result.forward.publications}


@pytest.mark.parametrize(
    "filing_status",
    ["single", "head_of_household", "married_filing_separately", "qualifying_surviving_spouse"],
)
def test_non_joint_childless_short_circuits_without_line_16a_or_spouse_tin(
    filing_status: str,
) -> None:
    res = run_slice(
        _slice(),
        _build_minimal_childless_acts(filing_status=filing_status),
        f"demo.2b1c.{filing_status}.childless",
        check_parity=True,
    )
    for rule_id in (CTC_SPOUSE_EFF, ODC_SPOUSE_EFF):
        row = _disp(res, rule_id)
        assert row["disposition"] == "inapplicable"
        assert row["guard_result"] is False
    # Line 16a is blocked on this minimal return, proving known-zero 16b
    # short-circuits line 18a to 0 without waiting on line 16a.
    assert _disp(res, LINE_16A_RULE)["disposition"] == "blocked"
    pubs = _pubs(res)
    assert pubs[P + "ctc.spouse-gate"] == "1"
    assert pubs[P + "odc.spouse-gate"] == "1"
    assert pubs[P + "ctc.sch8812.line-18a"] == "0"
    assert pubs[P + "ctc.sch8812.line-19"] == "0"
    assert pubs[P + "ctc.sch8812.line-20"] == "0"
    for row in res.forward.blocked:
        missing = row.get("missing") or []
        assert CTC_SPOUSE_FACT not in missing
        assert ODC_SPOUSE_FACT not in missing
    assert _waiting_on_eic_answer(res) == []


def test_single_with_child_credit_absorbed_line_16a_zero_skips_eic_unsupported() -> None:
    """Single with 1 qualifying child and $50,000 wages: tax $3,875 absorbs the
    $2,200 credit on line 14, so line 16a is 0 while line 16b is $1,700.
    Line 18a stops at line 16a == 0 and publishes 0 without reading
    eic.no-unsupported-situations or wages."""
    res = run_slice(
        _slice(),
        _build_complete_child_acts(
            wages=50000.0,
            filing_status="single",
            no_unsupported="yes",
            tag="single-absorbed",
        ),
        "demo.2b1c.single.child.absorbed",
        check_parity=True,
    )
    assert _disp(res, CTC_SPOUSE_EFF)["disposition"] == "inapplicable"
    assert _disp(res, ODC_SPOUSE_EFF)["disposition"] == "inapplicable"
    pubs = _pubs(res)
    assert pubs[P + "ctc.sch8812.line-16b"] == "1700"
    assert pubs[P + "ctc.sch8812.line-16a"] == "0"
    assert pubs[P + "ctc.sch8812.line-18a"] == "0"
    assert pubs[P + "ctc.sch8812.line-19"] == "0"
    assert pubs[P + "ctc.sch8812.line-20"] == "0"
    finding_18a = next(
        pub.finding for pub in res.forward.publications
        if pub.finding["symbol"] == P + "ctc.sch8812.line-18a"
    )
    pin_ids = {pin["id"] for pin in finding_18a["pins"]}
    effective = next(pub.finding for pub in res.forward.publications if pub.finding["symbol"] == UNSUP_EFF)
    assert effective["id"] not in pin_ids
    assert "demo.no-unsupported-situations" not in pin_ids
    assert res.forward.blocked == []


def test_single_with_child_actc_reachable_reads_eic_unsupported_for_line_18a() -> None:
    """Single with 1 qualifying child and $20,000 wages: tax is below $2,200,
    so both line 16b ($1,700) and line 16a are positive and ACTC is reachable."""
    res_unanswered = run_slice(
        _slice(),
        _build_complete_child_acts(
            wages=20000.0,
            filing_status="single",
            no_unsupported=None,
            tag="single-actc-unans",
        ),
        "demo.2b1c.single.child.unanswered",
        check_parity=True,
    )
    assert _disp(res_unanswered, CTC_SPOUSE_EFF)["disposition"] == "inapplicable"
    assert _disp(res_unanswered, ODC_SPOUSE_EFF)["disposition"] == "inapplicable"
    assert _pubs(res_unanswered)[P + "ctc.spouse-gate"] == "1"
    assert _disp(res_unanswered, LINE_18A_RULE)["disposition"] == "blocked"

    res_answered = run_slice(
        _slice(),
        _build_complete_child_acts(
            wages=20000.0,
            filing_status="single",
            no_unsupported="yes",
            tag="single-actc-ans",
        ),
        "demo.2b1c.single.child.answered",
        check_parity=True,
    )
    assert _disp(res_answered, CTC_SPOUSE_EFF)["disposition"] == "inapplicable"
    assert _disp(res_answered, ODC_SPOUSE_EFF)["disposition"] == "inapplicable"
    pubs = _pubs(res_answered)
    assert int(pubs[P + "ctc.sch8812.line-16a"]) > 0
    assert pubs[P + "ctc.sch8812.line-18a"] == "20000"
    finding_18a = next(
        pub.finding for pub in res_answered.forward.publications
        if pub.finding["symbol"] == P + "ctc.sch8812.line-18a"
    )
    effective = next(
        pub.finding for pub in res_answered.forward.publications if pub.finding["symbol"] == UNSUP_EFF
    )
    assert effective["id"] in {pin["id"] for pin in finding_18a["pins"]}
    assert "demo.no-unsupported-situations" in {pin["id"] for pin in effective["pins"]}
    assert res_answered.forward.blocked == []


def test_joint_childless_return_keeps_spouse_rules_active_and_skips_eic_unsupported() -> None:
    res = run_slice(
        _slice(),
        _build_minimal_childless_acts(filing_status="married_filing_jointly"),
        "demo.2b1c.mfj.childless",
        check_parity=True,
    )
    ctc_sp = _disp(res, CTC_SPOUSE_EFF)
    odc_sp = _disp(res, ODC_SPOUSE_EFF)
    assert ctc_sp["disposition"] == "blocked"
    assert CTC_SPOUSE_FACT in ctc_sp["missing"]
    assert odc_sp["disposition"] == "blocked"
    assert ODC_SPOUSE_FACT in odc_sp["missing"]
    assert _disp(res, LINE_16A_RULE)["disposition"] == "blocked"
    pubs = _pubs(res)
    assert pubs[P + "ctc.spouse-gate"] == "1"
    assert pubs[P + "odc.spouse-gate"] == "1"
    assert pubs[P + "ctc.sch8812.line-18a"] == "0"
    assert pubs[P + "ctc.sch8812.line-19"] == "0"
    assert pubs[P + "ctc.sch8812.line-20"] == "0"


def test_joint_with_child_requires_both_spouse_tin_and_eic_unsupported() -> None:
    """MFJ with 1 qualifying child and $30,000 wages: taxable income is 0, so
    line 16a is $2,200 > 0 and line 16b is $1,700 > 0 (ACTC reachable)."""
    res_unanswered = run_slice(
        _slice(),
        _build_complete_child_acts(
            wages=30000.0,
            filing_status="married_filing_jointly",
            spouse_tin=None,
            no_unsupported=None,
            tag="mfj-actc-unans",
        ),
        "demo.2b1c.mfj.child.unanswered",
        check_parity=True,
    )
    assert CTC_SPOUSE_FACT in _disp(res_unanswered, CTC_SPOUSE_EFF)["missing"]
    assert _disp(res_unanswered, CTC_SPOUSE_GATE)["disposition"] == "blocked"
    assert _disp(res_unanswered, LINE_18A_RULE)["disposition"] == "blocked"

    res_answered = run_slice(
        _slice(),
        _build_complete_child_acts(
            wages=30000.0,
            filing_status="married_filing_jointly",
            spouse_tin="yes",
            no_unsupported="yes",
            tag="mfj-actc-ans",
        ),
        "demo.2b1c.mfj.child.answered",
        check_parity=True,
    )
    pubs = _pubs(res_answered)
    assert pubs[P + "ctc.spouse-ssn-or-itin-effective"] == "yes"
    assert pubs[P + "odc.spouse-tin-effective"] == "yes"
    assert pubs[P + "ctc.spouse-gate"] == "1"
    assert pubs[P + "odc.spouse-gate"] == "1"
    assert pubs[P + "ctc.sch8812.line-16a"] == "2200"
    assert pubs[P + "ctc.sch8812.line-18a"] == "30000"
    assert pubs[P + "ctc.sch8812.line-19"] == "27500"
    assert pubs[P + "ctc.sch8812.line-20"] == "4125"
    assert res_answered.forward.blocked == []


def _build_recorded_nonqualifying_child_acts(
    *,
    claimed: str,
    under_17: str,
    complete: bool,
    tag: str,
) -> tuple[dict[str, Any], ...]:
    """Return with one child recorded on the CTC roster whose child-count is 0."""
    child = {
        P + "eic.child.relationship": "yes",
        P + "eic.child.joint-return": "yes",
        P + "eic.child.ssn": "yes",
        P + "eic.child.another-may-claim": "no",
        P + "ctc.child.under-17": under_17,
        P + "ctc.child.lived-with-you": "yes",
        P + "ctc.child.no-over-half-support": "yes",
        P + "ctc.child.citizen-or-resident": "yes",
        P + "ctc.child.claimed-as-dependent": claimed,
    }
    raw = with_tie_breaker(build_ctc_acts(
        wages=30000.0,
        filing_status="single",
        children={"demo-child-1": child},
        return_answers={UNSUP: None},
    ))
    raw.append(_act(len(raw), "bundle-adoption", {"bundle": _load("sch8812-line2b-questions.bundle.v1.json")}))
    raw.append(_act(len(raw), "assertion", {
        "finding": _attested(
            f"demo.2b1c.{tag}.l2b",
            f"{P}ctc.sch8812.no-form-2555-line45-or-line50-amount|tax-year={YEAR}",
            "yes",
        ),
    }))
    if not complete:
        # Leave Part I unfinishable so line 16a stays blocked while line 16b == 0.
        return tuple(raw)
    finished = _finish(raw, note=tag, withhold=(UNSUP,))
    return tuple(finished)


def _build_minimal_nonqualifying_child_acts() -> tuple[dict[str, Any], ...]:
    """Minimal return with one recorded child who fails under-17 (so line 16b == 0)
    while Part I (line 16a) is intentionally uncomputable."""
    acts = list(_build_minimal_childless_acts(filing_status="single"))
    # Replace the empty CTC roster genesis+closure (last 2 acts) with 1 nonqualifying child.
    acts = acts[:-2]
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    scope = {"tax-year": YEAR, "subject": "demo.primary"}
    child_id = "demo-child-1"
    acts.append(_act(len(acts), "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": child_id, "kind": "tax.us.eic-child", "label": "Demo Child"},
    }))
    c_h0 = "demo.h.ctc.0"
    c_h1 = "demo.h.ctc.1"
    acts.append(_act(len(acts), "horizon-genesis", {
        "family": {"id": CTC_FAMILY, "version": "v1"},
        "scope": scope,
        "horizon_id": c_h0,
    }))
    child_answers = (
        (P + "eic.child.relationship", "yes"),
        (P + "eic.child.joint-return", "yes"),
        (P + "eic.child.ssn", "yes"),
        (P + "eic.child.another-may-claim", "no"),
        (P + "dtb.child.another-could-claim", "no"),
        (P + "ctc.child.under-17", "no"),
        (P + "ctc.child.lived-with-you", "yes"),
        (P + "ctc.child.no-over-half-support", "yes"),
        (P + "ctc.child.citizen-or-resident", "yes"),
        (P + "ctc.child.claimed-as-dependent", "no"),
    )
    for ft, val in child_answers:
        finding = _attested(
            f"demo.nq.{ft.split('.')[-1]}",
            fact_id_for(ft, (("child", child_id), ("tax-year", YEAR))),
            val,
        )
        if ft == P + "ctc.child.claimed-as-dependent":
            acts.append(_act(len(acts), "member-transition", {
                "family": {"id": CTC_FAMILY, "version": "v1"},
                "scope": scope,
                "member": {"action": "assert", "finding": finding},
                "successor": {"id": c_h1, "predecessor": c_h0},
            }))
        else:
            acts.append(_act(len(acts), "assertion", {"finding": finding}))
    acts.append(_act(len(acts), "assertion", {
        "finding": _attested(
            "demo.close.ctc",
            fact_id_for(CTC_CLOSURE, (("family-horizon", c_h1), ("tax-year", YEAR))),
            True,
        ),
    }))
    return tuple(acts)


def test_recorded_nonqualifying_child_line_16b_zero_short_circuits_without_line_16a() -> None:
    """Child recorded on the roster who fails under-17 (so line 16b == 0) while
    line 16a is blocked: line 18a publishes 0 without waiting on line 16a or
    asking eic.no-unsupported-situations."""
    res = run_slice(
        _slice(),
        _build_minimal_nonqualifying_child_acts(),
        "demo.2b1c.recorded.nonqual.16b.zero",
        check_parity=True,
    )
    assert _disp(res, LINE_16A_RULE)["disposition"] == "blocked"
    assert _disp(res, LINE_18A_RULE)["disposition"] == "inapplicable"
    assert _disp(res, LINE_18A_ZERO_RULE)["disposition"] == "published"
    pubs = _pubs(res)
    assert pubs[P + "ctc.sch8812.line-16b"] == "0"
    assert pubs[P + "ctc.sch8812.line-18a"] == "0"
    assert pubs[P + "ctc.sch8812.line-19"] == "0"
    assert pubs[P + "ctc.sch8812.line-20"] == "0"
    assert _waiting_on_eic_answer(res) == []


def test_closed_roster_all_children_unclaimed_16a_and_16b_zero_skips_eic_unsupported() -> None:
    """Closed roster with a child whose claimed-as-dependent is 'no' (line 16a == 0
    and line 16b == 0) and eic.no-unsupported-situations unanswered: line 18a
    publishes 0 without blocking on eic.no-unsupported-situations."""
    res = run_slice(
        _slice(),
        _build_recorded_nonqualifying_child_acts(
            claimed="no",
            under_17="yes",
            complete=True,
            tag="unclaimed-16a-16b-zero",
        ),
        "demo.2b1c.recorded.unclaimed.zero",
        check_parity=True,
    )
    assert _disp(res, LINE_18A_RULE)["disposition"] == "inapplicable"
    assert _disp(res, LINE_18A_ZERO_RULE)["disposition"] == "published"
    pubs = _pubs(res)
    assert pubs[P + "ctc.sch8812.line-16b"] == "0"
    assert pubs[P + "ctc.sch8812.line-16a"] == "0"
    assert pubs[P + "ctc.sch8812.line-18a"] == "0"
    assert pubs[P + "ctc.sch8812.line-19"] == "0"
    assert pubs[P + "ctc.sch8812.line-20"] == "0"
    assert [row["artifact_id"] for row in res.forward.blocked] == [EIC_UNSUP_EFF]
