"""A broad recorded answer settles the narrower question on the current core.

Synthetic ``demo.*`` returns only, built with the shared return builders and
finished onto core v1 by ``_finish``, then run through ``live_coordinate_run``.

- A Social Security "no Form 2555" answer (with the EIC answer withheld)
  settles the student loan interest Form 2555 question while keeping the two
  unsettled members (Form 4563 and Puerto Rico or American Samoa income)
  together; with neither proving source, all three stay asked.
- Direct v1 provenance and lifecycle checks verify explicit-answer precedence
  (agree and disagree), exact proof pins (including multi-source short-circuit
  order and a ``no``-proving source), correction away from and to the proving
  value, and retraction leaving nothing pinned.
- On a Schedule 8812 Part II-B return, a Schedule 2 Part II "no other taxes"
  answer settles line 15, so lines 28 and 37 publish and nothing is asked.
  With neither answer, or "yes, other taxes", lines 28 and 37 stay blocked and
  the line 15 question is asked.
- A Social Security territorial absence answer alone does not settle the
  child tax credit's territorial exclusion: Schedule 8812 lines 2d and 3 stay
  unpublished and Form 1040 line 19 stays blocked. The same return with that
  exclusion answered publishes them.

The removed-core probe (``broad-answers-prove-evidence/probe.py``) built its
returns through the sale audit harness, whose bundle files are gone, so these
returns are built here.
"""

from __future__ import annotations

import copy
import functools
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import mock

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests import test_collect_closure as cc
from tests import test_derived_answers as derived
from tests import test_form_1099_withholding as fw
from tests import test_other_dependents_credit_track1 as odc
from tests.helpers import current_core_returns as ccr
from tests.test_refund_or_amount_owed_track1 import USER, _act, _attested, _finish, _load
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
SLI_2555 = P + "sli-scope.no-form-2555"
SLI_4563 = P + "sli-scope.no-form-4563"
SLI_PUERTO_RICO = P + "sli-scope.no-puerto-rico-or-samoa-income"
SLI_CLAIMED = P + "sli-scope.not-claimed-as-dependent"
LINE12A = P + "standard-deduction.can-be-claimed-as-dependent"
SS_2555 = P + "ss-benefits-scope.no-form-2555"
SS_4563 = P + "ss-benefits-scope.no-form-4563"
SS_PUERTO_RICO = P + "ss-benefits-scope.no-puerto-rico-or-samoa-income"
CTC_EXCLUSION = P + "ctc.no-puerto-rico-or-4563-exclusion"
EIC_UNSUPPORTED = P + "eic.no-unsupported-situations"
ODC_2555 = P + "odc.no-form-2555"
LINE15 = P + "schedule1-adjustments-scope.no-line15-deductible-se"
SCHEDULE2_PART_II = P + "schedule2-partii-scope.no-line21-additional-taxes"
SCH8812_MAGI = (P + "rule.ctc-sch8812-line-2d", P + "rule.ctc-sch8812-line-3")

Acts = list[dict[str, Any]]


@functools.cache
def _package_index() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The index ``ccr._record_members`` reads, built from the current package.

    ``tests.test_collect_closure._package_index`` still reads a removed core.
    A current closure mapping may name its families in a ``families`` list.
    """
    package = core_v1.package()
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in core_v1.CONTENT.glob("*.json"):
        body = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(body, dict) and "id" in body and "version" in body:
            corpus[(body["id"], body["version"])] = body
    members = [corpus[(m["id"], m["version"])] for m in package["members"]]
    families = {m["id"]: m for m in members if str(m.get("schema", "")).startswith("source-family")}
    mappings: dict[str, Any] = {}
    for member in members:
        if not str(member.get("schema", "")).startswith("source-closure-mapping"):
            continue
        named = ([member["family"]] if isinstance(member.get("family"), dict)
                 else [row["family"] for row in member.get("families") or ()])
        for family in named:
            mappings.setdefault(family["id"], member)
    fact_types: dict[str, Any] = {}
    bundles: dict[str, Any] = {}
    for row in package["members"]:
        if row["role"] == "fact-type-bundle":
            bundle = corpus[(row["id"], row["version"])]
            for fact_type in bundle["fact_types"]:
                fact_types[fact_type["id"]] = fact_type
                bundles[fact_type["id"]] = bundle
    return families, mappings, fact_types, bundles


@contextmanager
def _current_index() -> Iterator[None]:
    with mock.patch.object(cc, "_package_index", _package_index):
        yield


def _drop(acts: Acts, facts: set[str]) -> Acts:
    return [
        copy.deepcopy(act) for act in acts
        if str(((act.get("payload") or {}).get("finding") or {}).get("fact_id", "")).split("|", 1)[0] not in facts
    ]


def _answer_id(tag: str, fact: str) -> str:
    return f"demo.bap.{tag}.{fact.removeprefix(P)}"


def _answered(acts: Acts, answers: dict[str, str | None], tag: str) -> Acts:
    """``acts`` with exactly these return-level answers (None: no answer)."""
    out = _drop(acts, set(answers))
    for fact, value in answers.items():
        if value is not None:
            fw._assert(out, _answer_id(tag, fact), fact, (), value)
    return out


def _corrected(acts: Acts, fact: str, value: str, tag: str) -> tuple[Acts, str]:
    """Append a superseding assertion of ``fact`` (free supersession)."""
    out = copy.deepcopy(acts)
    finding_id = f"demo.bap.{tag}.corrected"
    fw._assert(out, finding_id, fact, (), value)
    return out, finding_id


def _retracted(acts: Acts, finding_id: str) -> Acts:
    out = copy.deepcopy(acts)
    out.append(_act(len(out), "finding-retracted", {"finding_id": finding_id}))
    return out


@functools.cache
def _all_template() -> tuple[dict[str, Any], ...]:
    """Single, wages 50,000; SSA-1099 benefits 12,000; Form 1099-DIV foreign tax 40; Form 1098-E 800."""
    acts: Acts = derived._return()
    fw._social_security(acts, [12000.0], witness=None)
    with _current_index():
        acts = ccr._record_members(acts, fw.SSA_B6_FAMILY, [0.0], tag="bapb6",
                                   entities={"statement": "demo.fw.ssa.stmt.0"})
        acts = ccr.add_foreign_tax_1099div(acts, [40.0])
        acts = ccr._record_members(acts, P + "f1099div.b4", [0.0], tag="bapb4",
                                   entities={"payer": "demo.ccr.b70.payer", "statement": "demo.ccr.b70.statement"})
        acts = ccr.add_student_loan_interest_1098e(acts, [800.0])
    return tuple(acts)


@functools.cache
def _part_ii_b_template() -> tuple[dict[str, Any], ...]:
    """Single, wages 15,000, three counted children: Schedule 8812 Part II-B."""
    with _current_index():
        return tuple(ccr.part_ii_b_return(box4=300.0, box6=200.0))


@functools.cache
def _territorial_template(kind: str) -> tuple[dict[str, Any], ...]:
    """Joint. ``ctc``: wages 30,000 and one counted child. ``odc``: wages 7,000 and a parent."""
    eic = {P + "eic.age-25-under-65": "yes", P + "eic.main-home-in-us": "yes"}
    with _current_index():
        if kind == "ctc":
            child = "demo-bap-child-1"
            acts = odc.build(wages=30000.0, filing_status="married_filing_jointly",
                             children={child: odc.ctc_child()}, return_answers=eic)
            acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
            for question, value in ccr._TIE_BREAKER_ANSWERS.items():
                fact_id = f"{P}dtb.child.{question}|child={child},tax-year=2025"
                acts.append(_act(len(acts), "assertion", {
                    "finding": _attested(f"demo.bap.dtb.{question}", fact_id, value)}))
        else:
            acts = odc.build(wages=7000.0, filing_status="married_filing_jointly",
                             relatives={"demo-bap-parent-1": odc.relative()},
                             return_answers={**eic, P + "eic.no-qualifying-child": "yes"})
        return tuple(odc._complete(acts))


def _run_acts(name: str, acts: Acts, withhold: tuple[str, ...]) -> dict[str, Any]:
    run_id = "demo.bap.live." + name
    finished = _finish(acts, note=run_id, withhold=withhold)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None and outcome.output_path is not None
        findings = {
            str(pub.finding["symbol"]): pub.finding
            for pub in (outcome.publications or ())
            if pub.finding.get("symbol")
        }
        return {
            "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
            "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
            "findings": findings,
        }


def _run(name: str, acts: Acts, answers: dict[str, str | None]) -> dict[str, Any]:
    withhold = tuple(fact for fact, value in answers.items() if value is None)
    return _run_acts(name, _answered(acts, answers, name), withhold)


def _provenance(saved: dict[str, Any], effective: str, proofs: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Value and input pins (named by symbol when derived) of effective answer and proofs."""
    found = saved["findings"]
    by_id = {str(finding["id"]): symbol.removeprefix(P) for symbol, finding in found.items()}
    out: dict[str, dict[str, Any]] = {}
    for symbol in (effective, *proofs):
        if symbol in found:
            out[symbol.removeprefix(P)] = {
                "value": found[symbol]["value"],
                "inputs": sorted(
                    by_id.get(str(pin["id"]), str(pin["id"]))
                    for pin in found[symbol]["pins"]
                    if pin["role"] == "input"
                ),
            }
    return out


def _question_scopes(saved: dict[str, Any], facts: set[str]) -> dict[str, set[str]]:
    """Per field, the members of ``facts`` its question references name."""
    found: dict[str, set[str]] = {}
    for section in saved["model"]["sections"]:
        names = {
            scope["id"].split("|")[0]
            for ref in section["resolved"].get("questionRefs") or []
            for scope in ref["scopes"]
        } & facts
        if names:
            found[section["id"]] = names
    return found


def _question(fact: str) -> str:
    adopted = {(member["id"], member["version"]) for member in core_v1.package()["members"]}
    for path in sorted(core_v1.CONTENT.glob("input-question*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        if (body.get("fact_type") or {}).get("id") == fact and (body.get("id"), body.get("version")) in adopted:
            return str(body["question"])
    raise KeyError(fact)


def _asking(saved: dict[str, Any], fact: str, question: str | None = None) -> list[str]:
    """The fields whose question reference names ``fact`` itself."""
    out = []
    for section in saved["model"]["sections"]:
        resolved = section["resolved"]
        reasons = resolved.get("reasons") or []
        for ref in resolved.get("questionRefs") or []:
            if any(scope["id"].split("|")[0] == fact for scope in ref["scopes"]):
                sentences = {reasons[index].get("sentence") for index in ref["reasonIndices"]}
                assert question is None or question in sentences, (section["id"], sentences)
                out.append(section["id"])
    return out


def _pages(saved: dict[str, Any]) -> dict[str, str]:
    return {section["id"]: section["resolved"]["disposition"] for section in saved["model"]["sections"]}


def _dispositions(saved: dict[str, Any]) -> dict[str, str]:
    return {row["artifact_id"]: row["disposition"] for row in saved["report"]["dispositions"]}


def _disposition(saved: dict[str, Any], rule_id: str) -> dict[str, Any]:
    rows = [row for row in saved["report"]["dispositions"] if row["artifact_id"] == rule_id]
    assert len(rows) == 1, (rule_id, rows)
    return dict(rows[0])


def test_grouped_sli_question_keeps_both_unanswered_members() -> None:
    saved = _run("sli.grouped", list(_all_template()), {
        SLI_2555: None, SLI_4563: None, SLI_PUERTO_RICO: None,
        EIC_UNSUPPORTED: None,
        SS_2555: "yes", SS_4563: None, SS_PUERTO_RICO: None, CTC_EXCLUSION: None,
    })
    asked = _question_scopes(saved, {SLI_2555, SLI_4563, SLI_PUERTO_RICO})
    assert asked
    # With EIC withheld, the Social Security answer settles Form 2555 everywhere.
    # The other two stay unanswered, together, on every field that asks.
    assert all(names == {SLI_4563, SLI_PUERTO_RICO} for names in asked.values()), asked

    # Control: when neither EIC nor Social Security proves Form 2555, all three
    # grouped members stay asked together.
    unproved = _run("sli.grouped.neither", list(_all_template()), {
        SLI_2555: None, SLI_4563: None, SLI_PUERTO_RICO: None,
        EIC_UNSUPPORTED: None,
        SS_2555: None, SS_4563: None, SS_PUERTO_RICO: None, CTC_EXCLUSION: None,
    })
    asked_unproved = _question_scopes(unproved, {SLI_2555, SLI_4563, SLI_PUERTO_RICO})
    assert asked_unproved
    assert all(names == {SLI_2555, SLI_4563, SLI_PUERTO_RICO} for names in asked_unproved.values()), asked_unproved


def test_broad_answer_precedence_proof_pins_and_lifecycle_multi_source() -> None:
    """Explicit precedence, ordered short-circuit proof pins, and correction/retraction on v1."""
    base = list(_all_template())
    effective = SLI_2555 + "-effective"
    eff_rule = P + "rule." + effective.removeprefix(P)
    eic_proof = EIC_UNSUPPORTED + "-current-yes"
    ss_proof = SS_2555 + "-current-yes"
    proofs = (eic_proof, ss_proof)
    eff_key = effective.removeprefix(P)
    eic_key = eic_proof.removeprefix(P)
    ss_key = ss_proof.removeprefix(P)
    question = _question(SLI_2555)

    # Explicit answer wins (agree or disagree) and pins only the explicit narrow answer.
    agree = _run("sli2555.explicit-agree", base, {SLI_2555: "yes", EIC_UNSUPPORTED: "yes", SS_2555: "yes"})
    assert _provenance(agree, effective, proofs)[eff_key] == {
        "value": "yes", "inputs": [_answer_id("sli2555.explicit-agree", SLI_2555)],
    }
    assert not _asking(agree, SLI_2555)

    disagree = _run("sli2555.explicit-disagree", base, {SLI_2555: "no", EIC_UNSUPPORTED: "yes", SS_2555: "yes"})
    assert _provenance(disagree, effective, proofs)[eff_key] == {
        "value": "no", "inputs": [_answer_id("sli2555.explicit-disagree", SLI_2555)],
    }
    assert not _asking(disagree, SLI_2555)

    # Neither narrow nor any source: proofs publish 0 with no pins, effective absent, narrow asked.
    neither = _run("sli2555.neither", base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: None})
    prov_neither = _provenance(neither, effective, proofs)
    assert eff_key not in prov_neither
    assert prov_neither[eic_key] == {"value": "0", "inputs": []}
    assert prov_neither[ss_key] == {"value": "0", "inputs": []}
    assert _asking(neither, SLI_2555, question)

    # First source proves: short-circuits any(...) and pins only the first proof.
    eic_proved = _run("sli2555.eic.proved", base, {SLI_2555: None, EIC_UNSUPPORTED: "yes", SS_2555: None})
    prov_eic = _provenance(eic_proved, effective, proofs)
    assert prov_eic[eic_key] == {"value": "1", "inputs": [_answer_id("sli2555.eic.proved", EIC_UNSUPPORTED)]}
    assert prov_eic[eff_key] == {"value": "yes", "inputs": [eic_key]}
    assert not _asking(eic_proved, SLI_2555)

    # Second source proves: pins both proofs read up to and including it.
    ss_proved = _run("sli2555.ss.proved", base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: "yes"})
    prov_ss = _provenance(ss_proved, effective, proofs)
    assert prov_ss[ss_key] == {"value": "1", "inputs": [_answer_id("sli2555.ss.proved", SS_2555)]}
    assert prov_ss[eff_key] == {"value": "yes", "inputs": sorted([eic_key, ss_key])}
    assert not _asking(ss_proved, SLI_2555)

    # Non-proving value gives proof 0 pinning the source assertion; effective blocks on the narrow fact.
    # (SS_2555="no" also makes the upstream Social Security worksheet unsupported on the page.)
    ss_other = _run("sli2555.ss.other", base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: "no"})
    prov_other = _provenance(ss_other, effective, proofs)
    assert prov_other[ss_key] == {"value": "0", "inputs": [_answer_id("sli2555.ss.other", SS_2555)]}
    assert eff_key not in prov_other
    eff_other = _disposition(ss_other, eff_rule)
    assert (eff_other["disposition"], eff_other["missing"]) == ("blocked", [SLI_2555])

    # Correction away from proving stops the proof, pins the corrected assertion, and blocks effective.
    tag_stops = "sli2555.ss.corrected-stops"
    seeded_stops = _answered(base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: "yes"}, tag_stops)
    acts_stops, corr_stops_id = _corrected(seeded_stops, SS_2555, "no", tag_stops)
    res_stops = _run_acts(tag_stops, acts_stops, (SLI_2555, EIC_UNSUPPORTED))
    prov_stops = _provenance(res_stops, effective, proofs)
    assert prov_stops[ss_key] == {"value": "0", "inputs": [corr_stops_id]}
    assert eff_key not in prov_stops
    eff_stops = _disposition(res_stops, eff_rule)
    assert (eff_stops["disposition"], eff_stops["missing"]) == ("blocked", [SLI_2555])

    # Correction to proving proves and pins the corrected assertion on the proof.
    tag_proves = "sli2555.ss.corrected-proves"
    seeded_proves = _answered(base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: "no"}, tag_proves)
    acts_proves, corr_proves_id = _corrected(seeded_proves, SS_2555, "yes", tag_proves)
    res_proves = _run_acts(tag_proves, acts_proves, (SLI_2555, EIC_UNSUPPORTED))
    prov_proves = _provenance(res_proves, effective, proofs)
    assert prov_proves[ss_key] == {"value": "1", "inputs": [corr_proves_id]}
    assert prov_proves[eff_key] == {"value": "yes", "inputs": sorted([eic_key, ss_key])}
    assert not _asking(res_proves, SLI_2555)

    # Retraction of the proving source leaves nothing pinned and returns to asking.
    tag_retract = "sli2555.ss.retracted"
    seeded_retract = _answered(base, {SLI_2555: None, EIC_UNSUPPORTED: None, SS_2555: "yes"}, tag_retract)
    acts_retract = _retracted(seeded_retract, _answer_id(tag_retract, SS_2555))
    res_retract = _run_acts(tag_retract, acts_retract, (SLI_2555, EIC_UNSUPPORTED, SS_2555))
    prov_retract = _provenance(res_retract, effective, proofs)
    assert prov_retract[ss_key] == {"value": "0", "inputs": []}
    assert eff_key not in prov_retract
    assert _asking(res_retract, SLI_2555, question)


def test_broad_answer_no_proving_value_provenance_and_lifecycle() -> None:
    """A source whose proving value is 'no' (line 12a -> SLI not-claimed) on v1."""
    base = list(_all_template())
    effective = SLI_CLAIMED + "-effective"
    proof = LINE12A + "-current-no"
    eff_key = effective.removeprefix(P)
    proof_key = proof.removeprefix(P)
    question = _question(SLI_CLAIMED)

    disagree = _run("sli-claimed.explicit-disagree", base, {SLI_CLAIMED: "no", LINE12A: "no"})
    assert _provenance(disagree, effective, (proof,))[eff_key] == {
        "value": "no", "inputs": [_answer_id("sli-claimed.explicit-disagree", SLI_CLAIMED)],
    }

    proved = _run("sli-claimed.proved", base, {SLI_CLAIMED: None, LINE12A: "no"})
    prov_proved = _provenance(proved, effective, (proof,))
    assert prov_proved[proof_key] == {"value": "1", "inputs": [_answer_id("sli-claimed.proved", LINE12A)]}
    assert prov_proved[eff_key] == {"value": "yes", "inputs": [proof_key]}
    assert not _asking(proved, SLI_CLAIMED)

    other = _run("sli-claimed.other", base, {SLI_CLAIMED: None, LINE12A: "yes"})
    prov_other = _provenance(other, effective, (proof,))
    assert prov_other[proof_key] == {"value": "0", "inputs": [_answer_id("sli-claimed.other", LINE12A)]}
    assert eff_key not in prov_other
    assert _asking(other, SLI_CLAIMED, question)

    tag_stops = "sli-claimed.corrected-stops"
    seeded_stops = _answered(base, {SLI_CLAIMED: None, LINE12A: "no"}, tag_stops)
    acts_stops, corr_stops_id = _corrected(seeded_stops, LINE12A, "yes", tag_stops)
    res_stops = _run_acts(tag_stops, acts_stops, (SLI_CLAIMED,))
    prov_stops = _provenance(res_stops, effective, (proof,))
    assert prov_stops[proof_key] == {"value": "0", "inputs": [corr_stops_id]}
    assert eff_key not in prov_stops
    assert _asking(res_stops, SLI_CLAIMED, question)

    tag_retract = "sli-claimed.retracted"
    seeded_retract = _answered(base, {SLI_CLAIMED: None, LINE12A: "no"}, tag_retract)
    acts_retract = _retracted(seeded_retract, _answer_id(tag_retract, LINE12A))
    res_retract = _run_acts(tag_retract, acts_retract, (SLI_CLAIMED, LINE12A))
    prov_retract = _provenance(res_retract, effective, (proof,))
    assert prov_retract[proof_key] == {"value": "0", "inputs": []}
    assert eff_key not in prov_retract
    assert _asking(res_retract, SLI_CLAIMED, question)


def test_part_ii_b_line_22_reads_the_settled_line_15() -> None:
    """Review B1: on a Part II-B return, Schedule 8812 line 22 is a line 15 consumer."""
    question = _question(LINE15)
    runs = {
        case: _run("part-ii-b." + case, list(_part_ii_b_template()), {LINE15: None, SCHEDULE2_PART_II: answer})
        for case, answer in (("neither", None), ("proved", "yes"), ("other", "no"))
    }
    saved = runs["proved"]
    assert not _asking(saved, LINE15)
    assert "blocked" not in _pages(saved).values()
    saved = runs["neither"]
    assert {"line-28", "line-37"} <= set(_asking(saved, LINE15, question))
    assert _pages(saved)["line-28"] == _pages(saved)["line-37"] == "blocked"
    # "Yes, other taxes": nothing proves line 15, and line 22 itself is unsupported.
    saved = runs["other"]
    assert _asking(saved, LINE15, question)
    assert _pages(saved)["line-28"] == _pages(saved)["line-37"] == "blocked"


@pytest.mark.parametrize("template", ["ctc", "odc"])
@pytest.mark.parametrize("no_form_2555", ["no", None], ids=["form-2555-present", "form-2555-unresolved"])
def test_territorial_absence_leaves_schedule_8812_magi_unpublished(
    template: str, no_form_2555: str | None,
) -> None:
    """Final review B1: SSA territorial absence alone leaves Schedule 8812 line 2d open."""
    label = "unresolved" if no_form_2555 is None else "present"
    saved = _run(f"territorial.{template}.{label}", list(_territorial_template(template)), {
        CTC_EXCLUSION: None,
        SS_PUERTO_RICO: "yes",
        SS_2555: no_form_2555,
        EIC_UNSUPPORTED: no_form_2555,
        ODC_2555: no_form_2555,
    })
    dispositions = _dispositions(saved)
    assert all(dispositions[rule] == "blocked" for rule in SCH8812_MAGI), template
    assert _pages(saved)["line-19"] == "blocked", template


@pytest.mark.parametrize("template", ["ctc", "odc"])
def test_answered_exclusion_publishes_schedule_8812_magi(template: str) -> None:
    """Control for the territorial case: the same return is otherwise complete."""
    saved = _run(f"territorial.{template}.control", list(_territorial_template(template)), {
        CTC_EXCLUSION: "yes",
        SS_PUERTO_RICO: "yes",
        SS_2555: "yes",
        EIC_UNSUPPORTED: "yes",
        ODC_2555: "yes",
    })
    dispositions = _dispositions(saved)
    assert all(dispositions[rule] == "published" for rule in SCH8812_MAGI), template
    assert _pages(saved)["line-19"] != "blocked", template
