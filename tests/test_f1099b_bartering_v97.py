"""A Form 1099-B box 13 bartering amount is not lost, on the current core.

P0's nine probe returns go through live_coordinate_run, the real presentation
projection and the saved page model, once each on core v1 (registry and
release v1). The engine cannot see box 13 (no fact type carries it), so the
filer's honest answers decide the outcome: answered no, the return computes
exactly as a return with no Form 1099-B; answered yes (or left unanswered) the
return refuses at Schedule 1 line 10 and the page asks the new sentence.

Measured reason for the live marker: each live_coordinate_run with page
rendering took about 20 s, above the 3.0 s fast-lane budget. The question
check at the end reads content only and stays in the fast lane.

On v1 a single filer's return also leaves the two spouse-TIN credit rules
blocked (``SPOUSE_ONLY``). They were added after v97, read spouse facts a
single filer never records, and change no line the probe watches.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from tests import core_v1, evidence_loader

live = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
MILESTONES = REPO / "docs/phases/engine-breadth/milestones"
EVIDENCE = MILESTONES / "f1099b-bartering-evidence"
SENTENCE = ("Also answer yes if a Form 1099-B you received shows an amount above zero in box 13 (Bartering), "
            "even if you do not think of it as a business.")
COMPUTES = ("alone/as-asked", "zero/as-asked", "control/base", "sale/as-asked")
REFUSES = ("alone/business", "alone/business-all", "alone/other-income", "sale/business")
REFUSED_LINES = ("form1040.line-8", "form1040.line-9", "form1040.line-34", "form1040.line-37")
SPOUSE_ONLY = {"ctc.spouse-ssn-or-itin-effective", "odc.spouse-tin-effective"}


@lru_cache(maxsize=1)
def _probe() -> Any:
    return evidence_loader.load(EVIDENCE / "probe.py", "bart_t1_probe")


@lru_cache(maxsize=None)
def _run(key: str) -> dict[str, Any]:
    probe = _probe()
    core = probe.h.CURRENT
    assert core.package_path.name == f"package.core-calculations.{core_v1.PACKAGE_VERSION}.json"
    return dict(probe.observe(core, key))


def _line(run: dict[str, Any], name: str) -> tuple[Any, Any]:
    row = run["lines"][name]
    return row["disposition"], row["value"]


@live
def test_the_probe_names_the_nine_returns() -> None:
    assert set(_probe().KEYS) == set(COMPUTES) | set(REFUSES) | {"alone/unanswered"}


@live
@pytest.mark.parametrize("key", COMPUTES)
def test_box_13_answered_no_still_computes_as_the_questions_are_worded(key: str) -> None:
    run = _run(key)
    assert run["stop"] == "saturated"
    assert {row[0] for row in run["blocked_rules"]} <= SPOUSE_ONLY
    assert run["reason_sentences"] == []
    assert _line(run, "schedule1.line-10") == ("computed_zero", 0)
    assert run["attachments"]["schedule-1"] == "guard_inapplicable"
    if key == "sale/as-asked":
        assert _line(run, "form1040.line-9") == ("published_value", 70000)
        assert _line(run, "form1040.line-37") == ("published_value", 2355)
    else:
        assert _line(run, "form1040.line-9") == ("published_value", 50000)
        assert _line(run, "form1040.line-34") == ("published_value", 625)
        assert _line(run, "form1040.line-37") == ("computed_zero", 0)


@live
def test_a_box_13_statement_answered_no_equals_a_return_with_no_form_1099b() -> None:
    control = _run("control/base")
    for key in ("alone/as-asked", "zero/as-asked"):
        assert _run(key)["lines"] == control["lines"]


@live
@pytest.mark.parametrize("key", REFUSES)
def test_box_13_answered_yes_refuses_line_10_and_blocks_lines_8_through_37(key: str) -> None:
    run = _run(key)
    assert run["stop"] == "saturated"
    assert _line(run, "schedule1.line-10") == ("guard_inapplicable", None)
    for name in REFUSED_LINES:
        assert _line(run, name) == ("blocked", None), name
    assert run["blocked_rules"], key
    assert run["guard_sentences"]["schedule1.line-10"]


@live
def test_box_13_unanswered_shows_the_new_sentence_on_the_page() -> None:
    run = _run("alone/unanswered")
    assert _line(run, "schedule1.line-10") == ("blocked", None)
    for name in REFUSED_LINES:
        assert _line(run, name) == ("blocked", None), name
    questions = [s for s in run["reason_sentences"] if SENTENCE in s]
    assert questions and all(s.startswith("In 2025, did you receive alimony, or have income or loss") for s in questions)
    # The five questions share one sentence; the page draws it once, and only
    # with the bartering clause. Two near-identical sentences mean one of the
    # five successors lost the clause (review BART-R5).
    shared = {s for s in run["reason_sentences"] if s.startswith("In 2025, did you receive alimony, or have income or loss")}
    assert len(shared) == 1 and SENTENCE in next(iter(shared)), shared
    for answered in COMPUTES:
        assert not any(SENTENCE in s for s in _run(answered)["reason_sentences"])


QUESTIONS = (
    "input-question.schedule1-part1-scope-no-sch1-line2a-alimony.json",
    "input-question.schedule1-part1-scope-no-sch1-line3-business.json",
    "input-question.schedule1-part1-scope-no-sch1-line4-other-gains.json",
    "input-question.schedule1-part1-scope-no-sch1-line5-rental.json",
    "input-question.schedule1-part1-scope-no-sch1-line6-farm.json",
)


def test_the_five_schedule1_scope_questions_share_the_bartering_sentence() -> None:
    texts = []
    for name in QUESTIONS:
        body = core_v1.load_content(core_v1.content_path(name).name)
        question = body["question"]
        assert question.startswith("In 2025, did you receive alimony, or have income or loss")
        assert SENTENCE in question
        texts.append(question)
    assert len(set(texts)) == 1
