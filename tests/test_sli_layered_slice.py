"""Statement qualification on the production worksheet, checked by both runners."""

from typing import Any

import pytest

from packages.derivation.projection import workspace_currency
from packages.derivation.supersession import AdoptedPackage
from packages.tax.answer_supersession import Answer, SupersessionRequired, record_answers_durably, supersession_step
from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture
from packages.tax.sli_relationship_recording import record_borrowing_answer_durably
from tests.helpers.rule_slice import blocks, subject_publications
from tests.helpers.sli_live import run_live
from tests.helpers.sli_recording import USER, Return
from tests.helpers.sli_worksheet import Outcome, run_worksheet, worksheet_slice

NODE = "tax.us.2025.sli.loan-qualifies"
RULE = "tax.us.2025.rule.sli-loan-qualifies"
CHILD = "tax.us.2025.f1098e.no-related-person-interest"
AT = "2026-10-03T11:00:00Z"


def _run(ws: Return) -> Outcome:
    return run_worksheet(ws.acts(), "demo.run.sli.layered", subject_id=USER)


def _node(ws: Return, outcome: Outcome) -> dict[str, Any]:
    return subject_publications(outcome.forward, NODE + "-effective")[ws.statement["cedar"]]


def _on(ws: Return, **overrides: str) -> None:
    set_posture(ws.log, posture=ORDINARY_DEFAULTS, default="on", overrides=overrides,
                submission_id="demo.sli.defaults", actor=USER, at=AT, expected_revision=ws.log.read().revision)


def _adopted() -> AdoptedPackage:
    sl = worksheet_slice()
    return AdoptedPackage(sl.package, sl.members, sl.schemas)


def _save(ws: Return, name: str, value: str, **confirmation: Any) -> None:
    record_answers_durably(ws.log, _adopted(), answers=[Answer(name, dict(ws.statement_keys["cedar"]), value)],
                           submission_id="demo.save." + name, actor=USER, at=AT,
                           expected_revision=ws.log.read().revision, **confirmation)


@pytest.mark.parametrize("answer", [None, "yes", "no"])
def test_standing_default_and_explicit_child(answer: str | None) -> None:
    with (ws := Return(neighbors=False)).raw:
        _on(ws)
        if answer:
            _save(ws, CHILD, answer)
        outcome = _run(ws)
        finding = _node(ws, outcome)
        assert finding["value"] == ("no" if answer == "no" else "yes")
        assert outcome.value() == (None if answer == "no" else 2500)
        resolution = finding["resolution"]
        items = {i["source"]: i["provenance"] for i in resolution["items"] if i["source"] != NODE}
        assert len(items) == 7
        assert items.pop(CHILD) == ("said" if answer else "assumed")
        assert set(items.values()) == ({"missing"} if answer == "no" else {"assumed"})
        assert ("posture" in resolution) == (answer != "no")


@pytest.mark.parametrize("override", [False, True])
def test_off_requires_evidence(override: bool) -> None:
    with (ws := Return(neighbors=False)).raw:
        if override:
            _on(ws, **{"student-loan-interest": "off"})
        outcome = _run(ws)
        assert blocks(outcome.forward, RULE)[ws.statement["cedar"]][0] == "DEPENDENCY_ABSENT"
        assert outcome.line21["disposition"] == "blocked"


@pytest.mark.parametrize("answer", [None, "yes", "no", "cannot-tell"])
@pytest.mark.parametrize("links", [0, 1, 2])
def test_borrowing_categories_follow_one_inclusion(links: int, answer: str | None) -> None:
    with (ws := Return(neighbors=False)).raw:
        _on(ws)
        ws.link("financing", "autumn", "autumn")
        if answer:
            for question in ("loan", "enroll"):
                ws.answer(question, "autumn", answer)
        for loan in ("autumn", "spring")[:links]:
            ws.link("statement-inclusion", loan, "cedar")
        outcome = _run(ws)
        for topic in ("enrollment", "loan-cost"):
            stem = f"statement-{topic}-answer"
            rows = subject_publications(outcome.forward, "tax.us.2025.sli." + stem)
            if links == 1 and answer:
                assert rows[ws.statement["cedar"]]["value"] == answer
            else:
                assert not rows
            if links == 2:
                assert blocks(outcome.forward, "tax.us.2025.rule.sli-" + stem)[ws.statement["cedar"]][0] == "DEPENDENCY_INVALID"
        if links == 2 or (links == 1 and answer == "cannot-tell"):
            assert blocks(outcome.forward, RULE)[ws.statement["cedar"]][0] == "DEPENDENCY_INVALID"
            assert outcome.value() is None
        else:
            rejected = links == 1 and answer == "no"
            assert _node(ws, outcome)["value"] == ("no" if rejected else "yes")
            assert outcome.value() == (None if rejected else 2500)


def test_shortcut_and_imported_contradiction() -> None:
    with (ws := Return(neighbors=False)).raw:
        _save(ws, NODE, "yes")
        outcome = _run(ws)
        assert outcome.value() == 2500
        resolution = _node(ws, outcome)["resolution"]
        assert resolution["level"] == "shortcut"
        assert any(i["source"] == NODE and i["provenance"] == "said" for i in resolution["items"])
        ws.old_answers(values={"no-related-person-interest": "no"})
        outcome = _run(ws)
        assert blocks(outcome.forward, RULE)[ws.statement["cedar"]] == ("LAYER_CONFLICT", [NODE, CHILD])
        assert outcome.value() is None


@pytest.mark.parametrize("borrowing", [False, True])
def test_guard_retracts_only_the_confirmed_shortcut(borrowing: bool) -> None:
    with (ws := Return(neighbors=False)).raw:
        if borrowing:
            ws.link("statement-inclusion", "autumn", "cedar")
        _save(ws, NODE, "yes")
        before = ws.log.read()
        shortcut = ws.current_finding(NODE, ws.statement_keys["cedar"])

        def save(**confirmation: Any) -> None:
            if not borrowing:
                _save(ws, CHILD, "no", **confirmation)
                return
            step = supersession_step(_adopted(), submission_id="demo.loan", actor=USER, at=AT, **confirmation)
            record_borrowing_answer_durably(
                ws.log, ws.registry, question="loan-paid-only-school-costs", borrowing_ref=ws.borrowing["autumn"],
                response="no", submission_id="demo.loan", evidence_id="demo.evidence.loan", actor=USER, at=AT,
                expected_revision=before.revision, supersede=step,
            )

        with pytest.raises(SupersessionRequired) as refused:
            save()
        preview = refused.value.preview
        assert ws.log.read() == before
        assert [r["finding_id"] for r in preview["supersede"]] == [shortcut]
        assert preview["supersede"][0]["question"]
        save(revision=preview["workspace_revision"], supersede=[shortcut])
        assert shortcut not in workspace_currency(ws.acts(), ws.registry)[0].current_finding_ids
        assert _node(ws, _run(ws))["value"] == "no"


@pytest.mark.live
def test_child_reaches_the_saved_return() -> None:
    with (ws := Return()).raw:
        _on(ws)
        _save(ws, CHILD, "yes")
        outcome = run_live(ws.acts(), "demo.run.sli.layered.live")
        assert outcome.value() == 2500
        assert _node(ws, outcome)["resolution"]["level"] == "granular"
        assert outcome.model["assumptionTree"]["nodes"]


def test_dependent_shortcut_cannot_override_the_standard_deduction_proof() -> None:
    from tests.support import act
    from tests.test_form1099g_box1_schedule1_line7 import _attested

    with (ws := Return(neighbors=False)).raw:
        ws.plain()
        revision = ws.log.read().revision
        ws.log.append(act(revision, "assertion", {"finding": _attested(
            "demo.sli.dependent", "tax.us.2025.sli-scope.not-claimed-as-dependent|tax-year=2025", "no",
        )}), expected_revision=revision)
        outcome = _run(ws)
        assert outcome.value() is None
        assert any(row.get("code") == "LAYER_CONFLICT" and row["artifact_id"] ==
                   "tax.us.2025.rule.sli-scope.not-claimed-as-dependent-effective"
                   for row in outcome.forward.dispositions)


@pytest.mark.parametrize(("scope", "source", "contrary"), [
    ("no-form-2555", "ss-benefits-scope.no-form-2555", "no"),
    ("not-claimed-as-dependent", "standard-deduction.can-be-claimed-as-dependent", "yes"),
])
def test_zero_proof_does_not_authorize_a_scope_default(scope: str, source: str, contrary: str) -> None:
    from tests.support import act
    from tests.test_form1099g_box1_schedule1_line7 import _attested

    with (ws := Return(neighbors=False)).raw:
        _on(ws)
        narrow = "tax.us.2025.sli-scope." + scope
        ws.retract_source(narrow + "|tax-year=2025")
        if scope == "no-form-2555":
            ws.retract_source("tax.us.2025.eic.no-unsupported-situations|tax-year=2025")
        revision = ws.log.read().revision
        ws.log.append(act(revision, "assertion", {"finding": _attested(
            "demo.sli.contrary", f"tax.us.2025.{source}|tax-year=2025", contrary,
        )}), expected_revision=revision)
        outcome = _run(ws)
        assert outcome.value() is None
        assert any(row.get("code") == "DEPENDENCY_ABSENT" and narrow in row["missing"]
                   for row in outcome.forward.dispositions)


@pytest.mark.parametrize("schooling", [True, False])
def test_shortcut_settles_unresolved_child_but_does_not_supply_a_relationship(schooling: bool) -> None:
    with (ws := Return(neighbors=False)).raw:
        if schooling:
            ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.answer("enroll", "autumn", "cannot-tell")
        ws.answer("loan", "autumn", "yes")
        _save(ws, NODE, "yes")
        outcome = _run(ws)
        assert _node(ws, outcome)["resolution"]["level"] == "shortcut"
        assert outcome.value() == (2500 if schooling else None)


@pytest.mark.parametrize("correct_link", [False, True])
def test_correction_previews_the_newly_conflicting_shortcut(correct_link: bool) -> None:
    from packages.tax.sli_relationship_recording import LOAN_COST, correct_borrowing_answer_durably
    from packages.tax.sli_relationship_review import correct_review_claim

    with (ws := Return(neighbors=False)).raw:
        ws.link("statement-inclusion", "autumn", "cedar")
        if correct_link:
            ws.answer("loan", "spring", "no")
        else:
            ws.answer("loan", "autumn", "yes")
        _save(ws, NODE, "yes")
        before = ws.log.read()
        step = supersession_step(_adopted(), submission_id="demo.correct", actor=USER, at=AT)
        with pytest.raises(SupersessionRequired) as refused:
            if correct_link:
                correct_review_claim(
                    ws.log, ws.registry, finding_id=ws.claims["statement-inclusion", "autumn", "cedar"],
                    review=ws._review("change-loan"), borrowing_ref=ws.borrowing["spring"],
                    schooling_fact_id=None, statement_fact_id=ws.statement["cedar"],
                    financing_response="unanswered", inclusion_response="yes", actor=USER, at=AT,
                    submission_id="demo.correct", evidence_id="demo.evidence.change-link", supersede=step,
                )
            else:
                loan = ws.borrowing["autumn"]
                correct_borrowing_answer_durably(
                    ws.log, ws.registry, finding_id=ws.current_finding(LOAN_COST, (("borrowing", loan),)),
                    question="loan-paid-only-school-costs", borrowing_ref=loan, response="no",
                    submission_id="demo.correct", evidence_id="demo.evidence.change-cost", actor=USER, at=AT,
                    expected_revision=before.revision, supersede=step,
                )
        assert ws.log.read() == before
        assert [row["finding_id"] for row in refused.value.preview["supersede"]] == [
            ws.current_finding(NODE, ws.statement_keys["cedar"])
        ]
