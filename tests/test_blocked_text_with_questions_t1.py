"""A blocked line keeps its own short explanation beside its questions.

Track 1 of blocked-text-with-questions. The product page is
``packages/presentation/pages/citation-walk.v1.html``. On a blocked line
that has question links, that explanation is drawn only when it names
what the line is waiting for. Every distinct sentence from the probe set,
and the decision for it, is quoted in the Track 1 evidence note. Page
cases use the same DOM checker as ``tests/test_page_plain_words_render.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from tests.test_page_plain_words_render import CHECKER, LINE_CODES, PAGE as PAGE_UNDER_TEST, _render, _section

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "packages/presentation/pages/citation-walk.v1.html"
QUESTION = "Did you record the missing sale answers for 2025?"
OWN = "This line has no value yet. It is waiting for the sale answers."
HEADING, SENTENCE, REMEDY = (
    LINE_CODES["DEPENDENCY_ABSENT"][1],
    LINE_CODES["DEPENDENCY_ABSENT"][0],
    LINE_CODES["DEPENDENCY_ABSENT"][2],
)
LINE16 = "tax.us.2025.form1040.line-16"
LINE7A = "tax.us.2025.form1040.line-7a"
SLI_MODEL = (
    ROOT / "packages/sample_data/f1098e_student_loan_interest_track6"
    / "presentation/universal-violation.presentation-model.v1.json"
)


def _v3_section(
    section_id: str,
    *,
    explain: str,
    reasons: list[dict[str, Any]],
    refs: list[dict[str, Any]] | None = None,
    line: str = "16",
    label: str = "Tax",
) -> dict[str, Any]:
    section = _section(section_id, "blocked", activeCodes=["DEPENDENCY_ABSENT"], reasons=reasons)
    section["field"]["label"] = label
    section["field"]["line"] = line
    section["field"]["binds_symbol"] = "demo.symbol." + section_id
    section["field"]["dispositions"]["blocked"]["explain"] = explain
    if refs is not None:
        section["resolved"]["questionRefs"] = refs
    return section


def _v3_model(
    sections: list[dict[str, Any]],
    groups: list[dict[str, Any]],
) -> dict[str, Any]:
    run_id = "demo.run.btq-t1"
    roots = {}
    nodes = {}
    for section in sections:
        symbol = section["field"]["binds_symbol"]
        roots[section["id"]] = {"kind": "disposition", "root": symbol}
        nodes[symbol] = {"symbol": symbol, "records": [{"disposition": "blocked"}], "children": []}
    return {
        "schema": "presentation-model.v1",
        "runId": run_id,
        "pinLabels": {},
        "questionGroups": groups,
        "sections": sections,
        "attachments": [],
        "citationGroups": [],
        "diagnostics": [],
        "sectionRoots": roots,
        "dispositionNodes": nodes,
        "explanationGraph": {
            "schema": "explanation-graph.v1",
            "run_id": run_id,
            "roots": [],
            "nodes": {},
        },
    }


def _group(group_id: str, question: str = QUESTION) -> dict[str, Any]:
    return {"id": group_id, "question": question}


def _ref(group_id: str, index: int) -> dict[str, Any]:
    return {
        "groupId": group_id,
        "reasonIndices": [index],
        "scopes": [{"kind": "fact", "id": "demo.fact.sale-answers", "status": "unanswered"}],
    }


def _line_text(report: dict[str, Any]) -> str:
    return str(report.get("first_read_text") or "")


def test_blocked_line_with_questions_draws_its_own_explain() -> None:
    report = _render(_v3_model(
        [_v3_section(
            "line-16",
            explain=OWN,
            reasons=[{"sentence": QUESTION}],
            refs=[_ref("q-sale", 0)],
        )],
        [_group("q-sale")],
    ))
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert report["total_first_read_leaks"] == 0
    assert "This line has no result." in text
    assert "See the question and affected lines above" in text
    assert QUESTION in text
    assert OWN in text
    assert HEADING not in text
    assert REMEDY not in text


def test_blocked_line_without_questions_is_unchanged() -> None:
    report = _render(_v3_model(
        [_v3_section(
            "line-10",
            explain="Form 1040 line 10 is blocked because Schedule 1 line 26 is incomplete or unavailable.",
            reasons=[],
            line="10",
            label="Adjustments to income",
        )],
        [],
    ))
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert "This line has no result." in text
    assert HEADING in text
    assert SENTENCE in text
    assert REMEDY in text
    assert "See the question and affected lines above" not in text
    assert "Why:" not in text


def test_blocked_line_with_unlinked_reasons_still_omits_generic_explain() -> None:
    reason = "You said the student was not enrolled at least half-time."
    explain = "Schedule 1 line 21 is blocked because eligibility authority is incomplete."
    report = _render(_v3_model(
        [_v3_section(
            "line-sch1-21",
            explain=explain,
            reasons=[{"sentence": reason}],
            line="21",
            label="Student loan interest deduction",
        )],
        [],
    ))
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert reason in text
    assert "Why:" in text
    assert explain not in text
    assert HEADING not in text
    assert REMEDY not in text


def test_own_explain_is_not_drawn_twice_when_it_is_already_an_unlinked_reason() -> None:
    report = _render(_v3_model(
        [_v3_section(
            "line-9",
            explain=OWN,
            reasons=[{"sentence": QUESTION}, {"sentence": OWN}],
            refs=[_ref("q-sale", 0)],
            line="9",
            label="Schedule D line 9",
        )],
        [_group("q-sale")],
    ))
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert text.count(OWN) == 1
    assert "See the question and affected lines above" in text


def test_own_explain_that_repeats_the_question_is_skipped() -> None:
    report = _render(_v3_model(
        [_v3_section(
            "line-16",
            explain=QUESTION,
            reasons=[{"sentence": QUESTION}],
            refs=[_ref("q-sale", 0)],
        )],
        [_group("q-sale")],
    ))
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert text.count(QUESTION) == 1
    assert "See the question and affected lines above" in text


@pytest.mark.live
def test_live_two_blocked_lines_with_questions_show_field_explain() -> None:
    from tests.test_answer_explanations_live import _fixture, _run

    model = _run("unanswered", _fixture("unanswered"))
    wanted = {
        LINE16: next(
            s["field"]["dispositions"]["blocked"]["explain"]
            for s in model["sections"] if s["field"]["id"] == LINE16
        ),
        LINE7A: next(
            s["field"]["dispositions"]["blocked"]["explain"]
            for s in model["sections"] if s["field"]["id"] == LINE7A
        ),
    }
    assert wanted[LINE16] != wanted[LINE7A]
    for field_id, explain in wanted.items():
        section = next(s for s in model["sections"] if s["field"]["id"] == field_id)
        assert section["resolved"]["disposition"] == "blocked"
        assert section["resolved"].get("questionRefs")
        group_ids = {ref["groupId"] for ref in section["resolved"]["questionRefs"]}
        sliced = {
            **model,
            "sections": [section],
            "questionGroups": [g for g in model["questionGroups"] if g["id"] in group_ids],
        }
        report = _render(sliced)
        text = _line_text(report)
        assert report["section_errors"] == 0, (field_id, report)
        assert "See the question and affected lines above" in text
        assert explain in text
        assert HEADING not in text


@pytest.mark.live
def test_live_blocked_line_without_questions_still_shows_heading_and_remedy() -> None:
    model = json.loads(SLI_MODEL.read_text(encoding="utf-8"))
    section = next(s for s in model["sections"] if s["id"] == "line-10")
    explain = section["field"]["dispositions"]["blocked"]["explain"]
    assert section["resolved"]["disposition"] == "blocked"
    assert not section["resolved"].get("reasons")
    assert not section["resolved"].get("questionRefs")
    report = _render({**model, "sections": [section], "questionGroups": model.get("questionGroups") or []})
    text = _line_text(report)
    assert report["section_errors"] == 0, report
    assert explain in text
    assert HEADING in text
    assert REMEDY in text
    assert "See the question and affected lines above" not in text
    assert PAGE.is_file()


EVIDENCE = (
    ROOT / "docs/phases/engine-breadth/milestones"
    / "blocked-text-with-questions-evidence/track1.md"
)
_DECISION_SECTION = "## Which explains are drawn"


def _classified_explains() -> dict[str, str]:
    """Every probe explain, as KEEP or SKIP, from the evidence note.

    A sentence the note does not classify cannot pass: the caller compares
    this map to the sentences the product page actually rendered.
    """
    body = EVIDENCE.read_text(encoding="utf-8")
    start = body.index(_DECISION_SECTION)
    decision = ""
    found: dict[str, str] = {}
    for line in body[start:].splitlines():
        if line.startswith("## ") and not line.startswith(_DECISION_SECTION):
            break
        if line.startswith("### "):
            heading = line[4:].strip()
            if heading.startswith("KEEP"):
                decision = "KEEP"
            elif heading.startswith("SKIP"):
                decision = "SKIP"
            else:
                raise AssertionError("decision heading must start with KEEP or SKIP: " + heading)
            continue
        if not line.startswith("> "):
            continue
        if not decision:
            raise AssertionError("explain quoted before a decision heading")
        explain = line[2:].strip()
        if not explain or explain in found:
            raise AssertionError("missing or duplicate explain quote")
        found[explain] = decision
    if not found:
        raise AssertionError("the evidence note classifies no explains")
    return found


def _render_batch(models: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    payload = "".join(json.dumps({"key": key, "model": model}) + "\n" for key, model in models)
    env = os.environ.copy()
    env["PPW_CHECK_DETAIL"] = "1"
    env.pop("FORCE_COLOR", None)
    env.pop("NO_COLOR", None)
    proc = subprocess.run(
        ["node", str(CHECKER), str(PAGE_UNDER_TEST)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
        env=env,
    )
    if proc.returncode != 0:
        raise AssertionError((proc.stderr or proc.stdout)[-2000:])
    return dict(json.loads(proc.stdout))


def _assert_decision(text: str, explain: str, decision: str) -> None:
    shown = explain in text
    if decision not in {"KEEP", "SKIP"}:
        raise AssertionError(decision)
    if shown != (decision == "KEEP"):
        state = "hidden" if decision == "KEEP" else "drawn"
        raise AssertionError(decision + " was " + state + ":\n" + explain)


def test_each_classified_explain_follows_its_decision() -> None:
    """Every sentence in the evidence list, rendered on the product page."""
    classified = _classified_explains()
    question = "Are you filing Form 2555 for 2025?"
    models: list[tuple[str, dict[str, Any]]] = []
    for index, explain in enumerate(sorted(classified)):
        assert explain != question
        assert explain not in question
        models.append((
            str(index),
            _v3_model(
                [_v3_section(
                    "line-" + str(index),
                    explain=explain,
                    reasons=[{"sentence": question}],
                    refs=[_ref("q-probe", 0)],
                    label="Probe line " + str(index),
                )],
                [_group("q-probe", question)],
            ),
        ))
    reports = _render_batch(models)
    for index, explain in enumerate(sorted(classified)):
        report = reports[str(index)]
        assert report["section_errors"] == 0, (explain, report)
        _assert_decision(_line_text(report), explain, classified[explain])


def _slice_blocked_line(model: dict[str, Any], section: dict[str, Any]) -> dict[str, Any]:
    group_ids = {ref["groupId"] for ref in section["resolved"].get("questionRefs") or []}
    groups = [group for group in model.get("questionGroups") or [] if group["id"] in group_ids]
    return {**model, "sections": [section], "questionGroups": groups}


def _probe_models() -> list[tuple[str, dict[str, Any]]]:
    """The review probe set. Recorded output comes from saved_output only."""
    found: list[tuple[str, dict[str, Any]]] = []

    import tests.test_answer_explanations_live as answers

    for case in answers.CASES:
        found.append(("answers/" + case, answers._run(case, answers._fixture(case))))

    import tests.test_code_b_basis_sentence_v108_live as sales
    from tests.helpers import current_core_returns as ccr

    harness, probe = sales._load()
    core = harness.CURRENT
    for kind, term, variant in (
        ("w", "st", "CODE_W_ON_GAIN"),
        ("w", "st", "ADJUSTMENT_EXCEEDS_LOSS"),
        ("no1099b", "lt", "CODE_W_ON_GAIN"),
        ("codeb", "st", "CODE_W_ON_GAIN"),
        ("noncovered", "lt", "ADJUSTMENT_EXCEEDS_LOSS"),
    ):
        name = f"sales/{kind}.{term}.{variant}"
        acts = probe.build_sale_case(kind, term, variant, core, harness, ccr)
        found.append((name, sales._run(harness, core, name.replace("/", "."), acts)))

    import tests.test_line6b_reason_v93 as v93

    helper = v93._evidence()
    specs = {
        "ss-benefits-scope.no-form-2555": ("single", ["ss-benefits-scope.no-form-2555"]),
        "mfs-lived-apart-all-year": ("married_filing_separately", ["mfs-lived-apart-all-year"]),
        "scope-pair": (
            "single",
            ["ss-benefits-scope.no-form-2555", "ss-benefits-scope.no-pension-annuity-line5b"],
        ),
    }
    for case, (status, missing_slugs) in specs.items():
        acts = helper.complete_ssa(status)
        missing = {v93.P + slug for slug in missing_slugs}
        acts = [
            act for act in acts
            if not any(
                str(act.get("payload", {}).get("finding", {}).get("fact_id", "")).startswith(fact + "|")
                for fact in missing
            )
        ]
        with TemporaryDirectory() as tmp:
            model, _page = v93._run(helper, acts, missing, "btq-" + case.replace(".", "-"), Path(tmp))
        found.append(("line6b/" + case, model))

    # The statement-label and recorded Form 1099-B cases came from the Form 1099-B
    # Track 0 evidence, which loads removed package v81 and no longer builds, and
    # the sale audit harness cannot build a covered Form 1099-B sale on the current
    # core. Line 12e's blocked sentence, which one of them drew, comes from a base
    # return without its mortgage-statement answer. The rendered statement questions
    # are covered live by tests/test_box7_reason_polish_live.py (box 7) and
    # tests/test_statement_question_labels_live.py (box 4 withholding labels).
    mortgage = "tax.us.2025.f1098-scope.no-mortgage-statement"
    acts = answers._harness().strip(list(ccr.base_return()), mortgage)
    found.append(("line12e/no-mortgage-answer", answers._run("btq-line12e", acts, withhold=(mortgage,))))

    # Render each sentence core v117 wrote on the product page as well, so a
    # KEEP quote cannot pass unclassified. The engine control that the current
    # core stores and draws the sentence is tests/test_blocked_plain_sentences_live.py.
    wording = json.loads(
        (ROOT / "docs/phases/engine-breadth/milestones/blocked-plain-sentences-evidence/wording.json").read_text(
            encoding="utf-8"
        )
    )
    question = "Are you filing Form 2555 for 2025?"
    seen_sentences: set[str] = set()
    for row in wording["replacements"]:
        sentence = row["new"]
        if sentence in seen_sentences:
            continue
        seen_sentences.add(sentence)
        index = len(seen_sentences)
        found.append((
            "v117/sentence/" + str(index),
            _v3_model(
                [_v3_section(
                    "line-v117-" + str(index),
                    explain=sentence,
                    reasons=[{"sentence": question}],
                    refs=[_ref("q-v117", 0)],
                    label="Probe line " + str(index),
                )],
                [_group("q-v117", question)],
            ),
        ))
    return found


@pytest.mark.live
def test_live_probe_explains_match_the_classified_decisions() -> None:
    """Render the probe set and pin every distinct explain the page shows.

    A sentence this evidence list has not classified fails the test, whether
    the page draws it or skips it.
    """
    classified = _classified_explains()
    pending: list[tuple[str, dict[str, Any]]] = []
    expected: dict[str, str] = {}
    for case, model in _probe_models():
        for section in model.get("sections") or []:
            resolved = section.get("resolved") or {}
            if resolved.get("disposition") != "blocked" or not resolved.get("questionRefs"):
                continue
            explain = ((section.get("field") or {}).get("dispositions") or {}).get("blocked", {}).get("explain")
            if not isinstance(explain, str) or not explain:
                raise AssertionError("unclassified empty explain on " + case + " " + str(section.get("id")))
            if explain not in classified:
                raise AssertionError("unclassified explain on " + case + ":\n" + explain)
            key = case + "::" + str(section.get("id"))
            pending.append((key, _slice_blocked_line(model, section)))
            expected[key] = explain
    reports = _render_batch(pending)
    seen: set[str] = set()
    for key, explain in expected.items():
        report = reports[key]
        assert report["section_errors"] == 0, (key, report.get("section_errors"), report.get("sample_leaks"))
        _assert_decision(_line_text(report), explain, classified[explain])
        seen.add(explain)
    # The evidence list also quotes sentences that removed cores stored; only the
    # ones the current core still declares must be drawn by the probe set.
    missing = sorted((set(classified) & _declared_blocked_explains()) - seen)
    assert not missing, "classified but not rendered:\n" + "\n".join(missing)


def _declared_blocked_explains() -> set[str]:
    """The blocked sentence of every form field the current core pins."""
    from tests import core_v1

    fields = {
        (body["id"], body["version"]): body
        for path in core_v1.CONTENT.glob("*form-field*.json")
        if isinstance(body := json.loads(path.read_text(encoding="utf-8")), dict) and "id" in body
    }
    found: set[str] = set()
    for member in core_v1.package()["members"]:
        if member.get("role") != "form-field":
            continue
        explain = fields[(member["id"], member["version"])]["dispositions"].get("blocked", {}).get("explain")
        if isinstance(explain, str):
            found.add(explain)
    return found
