"""Live controls: a blocked line names, in one run, every cause it can know.

The synthetic demo.* base return of the P0 census, made complete for core
v117, runs twice on v117 and v118 through the saved page:

* with every closure answer withheld, line 25a names the W-2 wage closure
  and the W-2 box 2 closure in round one (v117 names only the wage closure);
* with the scope answers withheld, line 25b names the Form 1099-B no-sale
  box 4 question beside the amounts it already names (v117 does not).

Both controls fail on core v117. Each run also checks that nothing else
moves: dispositions, codes, values and the rows' order are unchanged, the
recorded ``missing`` stays a prefix, and only requires-blocked rows grow.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader
from tools import recorded_replay as rr

pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[1]
CENSUS = ROOT / "docs/phases/engine-breadth/milestones/blocked-cause-named-evidence/census.py"
P = "tax.us.2025."
CORE = P + "package.core-calculations"
LINE_25A = P + "form1040.line-25a"
LINE_25B = P + "form1040.line-25b"
RULE_25A = P + "rule.form1040-line25a"
RULE_25B = P + "rule.form1040-line25b"
W2 = P + "w2"
W2_BOX2 = P + "w2-box2"
NO_SALE_PRESENT = P + "f1099b.no-sale-box4-present"
NO_SALE_EFFECTIVE = P + "f1099b.no-sale-box4-effective-presence"
# Projection readers that match a blocked row's ``missing`` exactly.
EXACT_MATCH_RULES = (RULE_25B, P + "rule.schedule-d-line3", P + "rule.schedule-d-line10")
# Saved-page attributes that carry the line's result, not its reasons.
RESULT_ATTRIBUTE = re.compile(r"(?:.*\.)?(?:value|disposition|code|guard_result|symbol)")

_CACHE: dict[str, Any] = {}


def _census() -> Any:
    if "census" not in _CACHE:
        _CACHE["census"] = evidence_loader.load(CENSUS, "bcn_track1_census")
    return _CACHE["census"]


def _runs(mode: str) -> dict[str, dict[str, Any]]:
    """The base persona with one group of answers withheld, on v117 and v118."""
    key = f"runs:{mode}"
    if key not in _CACHE:
        census = _census()
        if "base" not in _CACHE:
            _CACHE["base"] = census.personas(rr.resolve_core("v117"))["base"]
        base = _CACHE["base"]
        acts = census.materialize(base, census.withhold(base, mode))
        runs = {}
        for version in ("v117", "v118"):
            saved = rr.saved_output(version, acts, f"demo.bcn.track1.{mode}")
            assert saved["outcome"] == "success", (version, saved.get("error"), saved.get("message"))
            runs[version] = saved
        _CACHE[key] = runs
    runs_out: dict[str, dict[str, Any]] = _CACHE[key]
    return runs_out


def _row(report: dict[str, Any], rule_id: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = [row for row in report["dispositions"] if row.get("artifact_id") == rule_id]
    assert len(rows) == 1, rule_id
    return rows[0]


def _sentences(model: dict[str, Any], field_id: str) -> list[str]:
    found = [
        section for section in model.get("sections") or []
        if (section.get("field") or {}).get("id") == field_id
    ]
    assert len(found) == 1, field_id
    assert found[0]["resolved"]["disposition"] == "blocked"
    return [str(reason["sentence"]) for reason in found[0]["resolved"].get("reasons") or []]


def _nothing_else_moves(runs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows keep order, disposition, code and pins; missing only grows; returns grown rows."""
    before = runs["v117"]["report"]["dispositions"]
    after = runs["v118"]["report"]["dispositions"]
    assert len(before) == len(after)
    grown: list[dict[str, Any]] = []
    for old, new in zip(before, after):
        assert old["artifact_id"] == new["artifact_id"]
        assert old.get("disposition") == new.get("disposition")
        assert old.get("code") == new.get("code")
        assert len(old.get("pins") or []) == len(new.get("pins") or [])
        old_missing = list(old.get("missing") or [])
        new_missing = list(new.get("missing") or [])
        assert new_missing[: len(old_missing)] == old_missing, old["artifact_id"]
        assert len(set(new_missing)) == len(new_missing), old["artifact_id"]
        if new_missing != old_missing:
            # Only finalize_unreached's requires branch grows: it records no pins.
            assert old.get("disposition") == "blocked"
            assert old.get("code") == "DEPENDENCY_ABSENT"
            assert new.get("pins") == [] and old.get("pins") == []
            assert old_missing, old["artifact_id"]
            if old["artifact_id"] in EXACT_MATCH_RULES:
                assert len(old_missing) > 1, old["artifact_id"]
            grown.append({"old": old, "new": new})

    snaps = {version: rr.snapshot(runs[version]["model"], runs[version]["report"]) for version in runs}
    classified = rr.classify_full(snaps["v117"], snaps["v118"], [rr.version_change(CORE, "v117", "v118")])
    for diff in classified["unexpected"]:
        if diff["kind"] == "row":
            assert diff["attribute"] == "missing", diff["attribute"]
        assert diff["kind"] in ("page", "model", "row"), diff["kind"]
        assert not (diff["change"] == "changed" and RESULT_ATTRIBUTE.fullmatch(diff["attribute"])
                    and diff["kind"] in ("page", "row")), diff["attribute"]
    return grown


def test_line_25a_names_the_wage_and_box_2_closures_in_round_one() -> None:
    runs = _runs("closures")
    catalog = _census().catalog()
    wage, box2 = catalog["family_sentence"][W2], catalog["family_sentence"][W2_BOX2]

    old = _row(runs["v117"]["report"], RULE_25A)["missing"]
    new = _row(runs["v118"]["report"], RULE_25A)["missing"]
    assert old == [P + "w2.closure-check"]
    assert new[0] == old[0]
    assert W2_BOX2 in new and W2 in new
    assert new.index(W2_BOX2) < new.index(W2)

    old_page = _sentences(runs["v117"]["model"], LINE_25A)
    new_page = _sentences(runs["v118"]["model"], LINE_25A)
    assert wage in old_page and box2 not in old_page
    assert wage in new_page and box2 in new_page

    grown = _nothing_else_moves(runs)
    assert RULE_25A in {row["new"]["artifact_id"] for row in grown}


def test_line_25b_names_the_no_sale_box_4_question_beside_its_amounts() -> None:
    runs = _runs("scope")
    question = _census().catalog()["fact_sentence"][NO_SALE_PRESENT]

    old = _row(runs["v117"]["report"], RULE_25B)["missing"]
    new = _row(runs["v118"]["report"], RULE_25B)["missing"]
    assert old and NO_SALE_EFFECTIVE not in old
    assert new[: len(old)] == old
    assert NO_SALE_EFFECTIVE in new[len(old):]

    old_page = _sentences(runs["v117"]["model"], LINE_25B)
    new_page = _sentences(runs["v118"]["model"], LINE_25B)
    assert question not in old_page
    assert question in new_page
    assert set(old_page) <= set(new_page)

    _nothing_else_moves(runs)


def test_line_25b_names_each_statement_closure_past_a_settles_true_arm() -> None:
    # Each statement arm is any(all(require_closed, require_paired), ref).
    # A blocked closure ends that any once answered, so the all reads on.
    runs = _runs("closures")
    families = (P + "f1099div.1a", P + "f1099g.1", P + "f1099r.ira-fully-taxable")
    catalog = _census().catalog()

    old = _row(runs["v117"]["report"], RULE_25B)["missing"]
    new = _row(runs["v118"]["report"], RULE_25B)["missing"]
    assert new[: len(old)] == old
    old_page = _sentences(runs["v117"]["model"], LINE_25B)
    new_page = _sentences(runs["v118"]["model"], LINE_25B)
    for family in families:
        assert family not in old and family in new[len(old):], family
        sentence = catalog["family_sentence"][family]
        assert sentence not in old_page and sentence in new_page, family
    assert set(old_page) <= set(new_page)
