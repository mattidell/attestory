"""Blocked explanations and their question references on the saved model.

The evidence census still detects missing or unclassified explanations.
The synthetic disclosure and remedy controls live in the citation walk tests.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINE16 = "tax.us.2025.form1040.line-16"
LINE7A = "tax.us.2025.form1040.line-7a"
SLI_MODEL = (
    ROOT / "packages/sample_data/f1098e_student_loan_interest_track6"
    / "presentation/universal-violation.presentation-model.v1.json"
)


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
        assert explain
        groups = {group["id"]: group for group in model["questionGroups"]}
        for ref in section["resolved"]["questionRefs"]:
            question = groups[ref["groupId"]]["question"]
            assert all(section["resolved"]["reasons"][i]["sentence"] == question for i in ref["reasonIndices"])


@pytest.mark.live
def test_saved_blocked_line_without_questions_keeps_its_explanation() -> None:
    model = json.loads(SLI_MODEL.read_text(encoding="utf-8"))
    section = next(s for s in model["sections"] if s["id"] == "line-10")
    explain = section["field"]["dispositions"]["blocked"]["explain"]
    assert section["resolved"]["disposition"] == "blocked"
    assert not section["resolved"].get("reasons")
    assert not section["resolved"].get("questionRefs")
    assert explain
    assert "DEPENDENCY_ABSENT" in section["resolved"]["activeCodes"]


EVIDENCE = (
    ROOT / "docs/phases/engine-breadth/milestones"
    / "blocked-text-with-questions-evidence/track1.md"
)
_DECISION_SECTION = "## Which explains are drawn"


def _classified_explains() -> dict[str, str]:
    """Every probe explain, as KEEP or SKIP, from the evidence note.

    A sentence the note does not classify cannot pass: the caller compares
    this map to the sentences supplied by the projection.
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


def test_each_classified_explain_follows_its_decision() -> None:
    """Check the reader's pure filter against the evidence without building a DOM."""
    source = (ROOT / "packages/presentation/pages/citation-walk.v1.html").read_text()
    predicate = source[source.index("function blockedExplainNamesTheWait"):source.index("function renderLine(")]
    classified = _classified_explains()
    probe = """
    const explains = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
    process.stdout.write(JSON.stringify(explains.map(blockedExplainNamesTheWait)));
    """
    result = subprocess.run(
        ["node", "-e", predicate + probe], input=json.dumps(list(classified)),
        text=True, check=True, capture_output=True, timeout=30,
    )
    for sentence, keep in zip(classified, json.loads(result.stdout), strict=True):
        assert keep == (classified[sentence] == "KEEP"), sentence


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
            model = v93._run(helper, acts, missing, "btq-" + case.replace(".", "-"), Path(tmp))
        found.append(("line6b/" + case, model))

    # The statement-label and recorded Form 1099-B cases came from the Form 1099-B
    # Track 0 evidence, which loads removed package v81 and no longer builds, and
    # the sale audit harness cannot build a covered Form 1099-B sale on the current
    # core. Line 12e's blocked sentence, which one of them drew, comes from a base
    # return without its mortgage-statement answer. The statement questions
    # are covered live by tests/test_box7_reason_polish_live.py (box 7) and
    # tests/test_statement_question_labels_live.py (box 4 withholding labels).
    mortgage = "tax.us.2025.f1098-scope.no-mortgage-statement"
    acts = answers._harness().strip(list(ccr.base_return()), mortgage)
    found.append(("line12e/no-mortgage-answer", answers._run("btq-line12e", acts, withhold=(mortgage,))))

    return found


@pytest.mark.live
def test_live_probe_explains_match_the_classified_decisions() -> None:
    """Every projected blocked explanation with a question is classified."""
    classified = _classified_explains()
    inventory = ROOT / "docs/phases/engine-breadth/milestones/blocked-plain-sentences-evidence/wording.json"
    seen = {row["new"] for row in json.loads(inventory.read_text())["replacements"]}
    assert seen <= classified.keys()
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
            seen.add(explain)
    missing = sorted((set(classified) & _declared_blocked_explains()) - seen)
    assert not missing, "classified but absent:\n" + "\n".join(missing)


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
