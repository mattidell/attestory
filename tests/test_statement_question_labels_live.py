"""Saved Form 1099-B questions rendered through the page DOM checker."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader
from tests.helpers.current_core_upgrade import upgrade
from tools import recorded_replay as rr

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
MILESTONES = REPO / "docs/phases/engine-breadth/milestones"
PROBE = MILESTONES / "statement-question-labels-evidence/probe.py"
CHECKER = MILESTONES / "page-plain-words-evidence/check_page_dom.mjs"
PAGE = REPO / "packages/presentation/pages/citation-walk.v1.html"
WITHHOLDING_PROBE = MILESTONES / "statement-labels-forms-evidence/probe.py"

_LINE25B_REGRESSION_XFAIL = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "Real core v1 regression (introduced in core v120): rule.form1040-line25b.v11.json "
        "evaluates ref('tax.us.2025.f1099k.box4-amounts-ready') before require_paired; "
        "packages/derivation/runner.py pins that derived finding with origin='assertion', "
        "so _StatementQuestions.targets in presentation_projection.py fails closed on "
        "pin.get('origin') == 'derived' and drops statementLabel on line 25b."
    ),
)


def _say_stmt(
    h: Any, acts: rr.Acts, fact_type: str, statement: str, value: Any,
) -> rr.Acts:
    fact_id = h.fact_id_for(fact_type, (("statement", statement), ("tax-year", h.YEAR)))
    h._add(acts, "assertion", {
        "finding": h._attested(f"demo.sql.{fact_type.split('.')[-1]}.{statement}", fact_id, value),
    })
    return list(h.renumber(acts))


@cache
def _f1099b_cases() -> dict[str, tuple[rr.Acts, dict[str, list[str]]]]:
    probe: Any = evidence_loader.load(PROBE, "statement_labels_live_probe")
    h = rr._get_harness()

    def base_two() -> tuple[rr.Acts, str, str]:
        acts = h.opened()
        acts = h.sale(acts, "covered", "st", proceeds=5000, basis=4000, tag="b4_s1")
        acts = h.sale(acts, "covered", "st", proceeds=2000, basis=1500, tag="b4_s2")
        acts = h.answer(acts, **h.honest({"covered"}, loss=False))
        return acts, "demo.sfa.b4_s1.statement", "demo.sfa.b4_s2.statement"

    acts1, s1, s2 = base_two()
    acts1 = _say_stmt(h, acts1, probe.BOX4_AMOUNT, s1, 240.0)
    acts1 = _say_stmt(h, acts1, probe.BOX7, s1, "no")
    acts1 = upgrade(probe.relabel(acts1), complete=False)

    acts2, s1, s2 = base_two()
    acts2 = _say_stmt(h, acts2, probe.BOX7, s1, "no")
    acts2 = _say_stmt(h, acts2, probe.BOX7, s2, "no")
    acts2 = upgrade(
        probe.relabel(acts2, {s1: "demo statement", s2: "demo statement"}),
        complete=False,
    )

    acts3, s1, s2 = base_two()
    acts3 = _say_stmt(h, acts3, probe.BOX4_REPORTED, s1, "no")
    acts3 = _say_stmt(h, acts3, probe.BOX7, s1, "no")
    acts3 = _say_stmt(h, acts3, probe.BOX4_REPORTED, s2, "yes")
    acts3 = _say_stmt(h, acts3, probe.BOX7, s2, "no")
    acts3 = upgrade(probe.relabel(acts3), complete=False)

    acts4 = h.opened()
    stmts = []
    for idx in (1, 2, 3):
        tag = f"b7_s{idx}"
        acts4 = h.sale(acts4, "covered", "st", proceeds=3000 + idx * 100, basis=2000, tag=tag)
        stmts.append(f"demo.sfa.{tag}.statement")
    acts4 = h.answer(acts4, **h.honest({"covered"}, loss=False))
    for stmt in stmts:
        acts4 = _say_stmt(h, acts4, probe.BOX4_REPORTED, stmt, "no")
    acts4 = upgrade(probe.relabel(acts4), complete=False)

    return {
        "two.amount-and-box7.s2": (acts1, {"box4-amount": ["demo statement 2"], "box7": ["demo statement 2"]}),
        "two.amount.both.same-label": (acts2, {"box4-amount": ["demo statement", "demo statement"]}),
        "two.box4-no-beside-yes": (acts3, {"box4-amount": ["demo statement 2"]}),
        "three.box7.all": (acts4, {"box7": ["demo statement 1", "demo statement 2", "demo statement 3"]}),
    }


def _withholding_probe() -> Any:
    probe: Any = evidence_loader.load(WITHHOLDING_PROBE, "withholding_statement_labels_live_probe")
    probe.CORE = "v1"
    return probe


@pytest.mark.parametrize("case", [
    "two.amount-and-box7.s2",
    "two.amount.both.same-label",
    "two.box4-no-beside-yes",
    "three.box7.all",
])
def test_the_saved_page_names_each_unanswered_statement(case: str) -> None:
    probe: Any = evidence_loader.load(PROBE, "statement_labels_live_probe")
    acts, expected = _f1099b_cases()[case]
    saved = rr.saved_output(rr.resolve_core("v1"), acts, "demo.statement-labels.live")
    assert saved["outcome"] == "success", saved
    model = saved["model"]
    observed = probe.observe(model, saved["report"])
    assert probe.labels_by_fact(observed) == expected
    assert observed["groups"] == []
    assert all(not reason["linked"] for reason in observed["reasons"])
    assert all(reason["statementLabel"]["taxYear"] == "2025" for reason in observed["reasons"])

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for the saved page DOM check")
    expected_by_line: dict[str, Counter[str]] = {}
    for reason in observed["reasons"]:
        counts = expected_by_line.setdefault(reason["line"], Counter())
        counts[reason["statementLabel"]["statement"] + ":"] += 1
    inputs = [json.dumps({"key": "page", "model": model})]
    for section in model["sections"]:
        if section["id"] not in expected_by_line:
            continue
        # Render each line separately so the checker's text limit cannot
        # hide its labels. Keep only groups that the chosen line references.
        group_ids = {ref["groupId"] for ref in section["resolved"].get("questionRefs", [])}
        groups = [group for group in model["questionGroups"] if group["id"] in group_ids]
        inputs.append(json.dumps({"key": section["id"], "model": {
            **model, "sections": [section], "questionGroups": groups,
        }}))
    process = subprocess.run(
        [node, str(CHECKER), str(PAGE)], input="\n".join(inputs), text=True,
        capture_output=True, timeout=60, check=True, env={**os.environ, "PPW_CHECK_DETAIL": "1"},
    )
    results = json.loads(process.stdout)
    page = results.pop("page")
    assert page["section_errors"] == page["total_first_read_leaks"] == 0
    assert results.keys() == expected_by_line.keys()
    for line, result in results.items():
        assert result["section_errors"] == 0
        assert result["total_first_read_leaks"] == 0
        names = Counter(text.strip() for text in result["first_read_text"].splitlines()
                        if text.strip().startswith("demo statement") and text.strip().endswith(":"))
        assert names == expected_by_line[line]


@pytest.mark.parametrize("name", [
    *(pytest.param(f"demo.{form}.{shape}", marks=_LINE25B_REGRESSION_XFAIL)
      for form in ("int", "div", "ira", "g", "ssa")
      for shape in ("single", "two-missing", "three-one-zero")),
    pytest.param("demo.int.same-label", marks=_LINE25B_REGRESSION_XFAIL),
    pytest.param("demo.int.withholding-only-offset", marks=_LINE25B_REGRESSION_XFAIL),
    "demo.int.unclosed",
])
def test_line25b_names_unanswered_withholding_statements(name: str) -> None:
    probe = _withholding_probe()
    case = probe.cases()[name]
    saved = rr.saved_output(rr.resolve_core("v1"), upgrade(case.acts, complete=False), name)
    assert saved["outcome"] == "success", saved
    fact_type = probe.FORMS[case.form].withholding
    sentence = probe.questions()[fact_type][1]
    line = next(section["resolved"] for section in saved["model"]["sections"]
                if section["id"].endswith("line-25b"))
    reasons = line.get("reasons", [])
    indices = [index for index, reason in enumerate(reasons) if reason["sentence"] == sentence]
    labels = [{"sentence": sentence, "statementLabel": {"statement": label, "taxYear": "2025"}}
              for label in case.labels]
    linked = name in {"demo.int.single", "demo.ssa.single"}
    assert [reasons[index] for index in indices] == ([{"sentence": sentence}] if linked else []) + labels
    group_ids = {group["id"] for group in saved["model"]["questionGroups"]
                 if group["answerTarget"]["factTypeId"] == fact_type}
    refs = [ref for ref in line.get("questionRefs", []) if ref["groupId"] in group_ids]
    if linked:
        assert [ref["reasonIndices"] for ref in refs] == [[indices[0]]]
        assert indices == list(range(indices[0], indices[0] + len(indices)))
    else:
        assert refs == []


def test_t1_04_blank_statement_label_keeps_the_generic_question() -> None:
    probe = _withholding_probe()
    acts = probe.return_with_amounts("int", (None, None))
    probe.label_statements(acts, "int", ("demo Alpha", "   "))
    saved = rr.saved_output(rr.resolve_core("v1"), upgrade(probe.close_sale_scope(acts), complete=False), "demo.blank-label")
    assert saved["outcome"] == "success", saved
    sentence = probe.questions()[probe.FORMS["int"].withholding][1]
    line = next(section["resolved"] for section in saved["model"]["sections"]
                if section["id"].endswith("line-25b"))
    assert [reason for reason in line["reasons"] if reason["sentence"] == sentence] == [{"sentence": sentence}]
