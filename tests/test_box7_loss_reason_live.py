"""Box 7 explanations through live_coordinate_run and the saved page."""

from copy import deepcopy
from functools import cache
import json
from pathlib import Path
import subprocess
from typing import Any

import pytest

from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.tax.loader import labels_empty_selection_blocks
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tools import recorded_replay as rr


ROOT = Path(__file__).resolve().parents[1]
CENSUS = ROOT / "docs/phases/engine-breadth/milestones/box7-loss-reason-evidence/census.py"
HARNESS_PAGE = ROOT / "tools/presentation_harness/examples/pages/citation-walk.v1.html"
BASE = "v122"
CORE = "v123"
LINE16 = "line-sch-d-16"
BOX7_QUESTION = (
    'For each Form 1099-B or substitute statement you recorded a sale from, is box 7 '
    '("If checked, loss is not allowed based on amount in 1d") checked for any sale on it?'
)
WORDING = (
    "You answered yes to box 7 for this statement, and a sale on it is at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so the line is not worked out. "
    "If no sale on this statement has box 7 checked, change your box 7 answer for it to no."
)


@cache
def _census() -> Any:
    return rr._module("box7_loss_reason_live_census", CENSUS)


@cache
def _starts() -> dict[str, rr.Acts]:
    return dict(_census().targeted_starts())


@cache
def _saved(version: str, case: str) -> dict[str, Any]:
    acts = _starts()[f"targeted/{case}"]
    saved = rr.saved_output(version, acts, "demo.box7-loss.live", capture_publications=True)
    assert saved["outcome"] == "success"
    return saved


def _resolved(saved: dict[str, Any], section_id: str = LINE16) -> dict[str, Any]:
    resolved, = (s["resolved"] for s in saved["model"]["sections"] if s["id"] == section_id)
    return dict(resolved)


def _questions(saved: dict[str, Any], section_id: str = LINE16) -> list[tuple[str, str]]:
    resolved = _resolved(saved, section_id)
    groups = {group["id"]: group for group in saved["model"]["questionGroups"]}
    return [
        (groups[ref["groupId"]]["answerTarget"]["factTypeId"], resolved["reasons"][index]["sentence"])
        for ref in resolved.get("questionRefs", []) for index in ref["reasonIndices"]
    ]


def _assert_loss_reasons(
    saved: dict[str, Any], section: str, labels: tuple[str, ...], brokers: tuple[str, ...] = (),
) -> None:
    resolved = _resolved(saved, section)
    assert resolved["disposition"] == "blocked"
    assert resolved["activeCodes"] == ["DEPENDENCY_ABSENT"]
    reasons = resolved.get("reasons", [])
    expected = [
        {"sentence": WORDING, "statementLabel": {"statement": f"demo statement {label}", "taxYear": "2025"}}
        for label in labels
    ]
    if brokers:
        for reason, broker in zip(expected, brokers, strict=True):
            reason["statementPayerLabel"] = f"demo broker {broker}"
    assert [reason for reason in reasons if reason["sentence"] == WORDING] == expected, "loss reasons differ"


def _assert_same_state(old: dict[str, Any], new: dict[str, Any]) -> None:
    comparison = _census().compare_saved(old, new)
    assert not comparison["protected_violation"], comparison["diff_attributes"]
    assert comparison["report_rows"] and comparison["publications"]


@pytest.mark.parametrize("case,section,labels", [
    *((f"one_loss/{slug}", LINE16, ("S",)) for slug in (
        "covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
        "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt",
    )),
    ("two_statements_two_losses", LINE16, ("A", "B")),
    ("two_statements_two_families", LINE16, ("A", "B")),
    ("loss_beside_yes_gain", LINE16, ("A",)),
    ("loss_beside_no_loss", LINE16, ("A",)),
    ("same_statement_gain_and_loss", LINE16, ("A",)),
    ("loss_beside_unanswered_other_family", LINE16, ("A",)),
    ("one_loss/covered-st", "line-21", ("S",)),
    ("one_loss/covered-st", "line-7a", ("S",)),
])
def test_loss_reason_with_unchanged_live_state(case: str, section: str, labels: tuple[str, ...]) -> None:
    old, new = (_saved(version, case) for version in (BASE, CORE))
    _assert_same_state(old, new)
    _assert_loss_reasons(new, section, labels)
    with pytest.raises(AssertionError, match="loss reasons differ"):
        _assert_loss_reasons(old, section, labels)
    new_reasons = _resolved(new, section)["reasons"]
    if case == "loss_beside_unanswered_other_family":
        assert not _resolved(old, section).get("reasons")
        assert [reason for reason in new_reasons if reason["sentence"] != WORDING] == [
            {"sentence": BOX7_QUESTION},
        ]
    else:
        assert len(new_reasons) == len(labels)
        assert not _questions(new, section)


@pytest.mark.parametrize("case,disposition", [
    ("yes_gain", "published_value"),
    ("no_loss", "published_value"),
    ("unanswered_gain", "blocked"),
    ("loss_beside_unanswered_same_family", "blocked"),
    ("count_not_ready_alone", "blocked"),
    ("loss_beside_count_not_ready", "blocked"),
])
def test_other_outcomes_keep_their_live_state(case: str, disposition: str) -> None:
    old, new = (_saved(version, case) for version in (BASE, CORE))
    _assert_same_state(old, new)
    assert _resolved(new)["disposition"] == disposition
    if disposition == "published_value":
        assert _resolved(old)["value"] == _resolved(new)["value"] == (1000 if case == "yes_gain" else -1000)
        return
    assert _resolved(new) == _resolved(old)
    if case in {"unanswered_gain", "loss_beside_unanswered_same_family"}:
        assert _resolved(new)["reasons"] == [{"sentence": BOX7_QUESTION}]
    if case == "count_not_ready_alone":
        question, = _questions(new)
        assert question[0] == "tax.us.2025.f1099b.covered-lt.source-closure"
    if case == "loss_beside_count_not_ready":
        assert not _resolved(new).get("reasons")


def test_statement_loss_explanation_starts_at_v123() -> None:
    core = "tax.us.2025.package.core-calculations"
    assert not labels_empty_selection_blocks(core, BASE)
    assert labels_empty_selection_blocks(core, CORE)
    assert labels_empty_selection_blocks(core, "v124")
    assert not labels_empty_selection_blocks("demo.package.other", CORE)


@cache
def _equal_label_acts() -> rr.Acts:
    acts = deepcopy(_starts()["targeted/two_statements_two_families"])
    _census()._relabel(acts, {"demo.sfa.b.statement": "demo statement A"})
    return acts


def test_equal_statement_labels_use_distinguishable_brokers() -> None:
    old, new = (
        rr.saved_output(version, _equal_label_acts(), "demo.box7-loss.collision", capture_publications=True)
        for version in (BASE, CORE)
    )
    assert old["outcome"] == new["outcome"] == "success"
    _assert_same_state(old, new)
    _assert_loss_reasons(new, LINE16, ("A", "A"), ("A", "B"))
    assert len(_resolved(new)["reasons"]) == 2
    with pytest.raises(AssertionError, match="loss reasons differ"):
        _assert_loss_reasons(old, LINE16, ("A", "A"), ("A", "B"))


def test_loss_reason_shows_age_and_blindness_questions_without_links() -> None:
    unanswered = ("tax.us.2025.taxpayer-over-65|", "tax.us.2025.taxpayer-blind|")
    acts = [
        act for act in _starts()["targeted/one_loss/covered-st"]
        if not str(act["payload"].get("finding", {}).get("fact_id", "")).startswith(unanswered)
    ]
    old, new = (
        rr.saved_output(version, acts, "demo.box7-loss.age-and-blindness", capture_publications=True)
        for version in (BASE, CORE)
    )
    assert old["outcome"] == new["outcome"] == "success"
    _assert_same_state(old, new)
    _assert_loss_reasons(new, "line-15", ("S",))
    with pytest.raises(AssertionError, match="loss reasons differ"):
        _assert_loss_reasons(old, "line-15", ("S",))
    content = ROOT / "packages/content/tax/2025"
    questions = [
        json.loads((content / f"input-question.taxpayer-{name}.v1.json").read_text())["question"]
        for name in ("over-65", "blind")
    ]
    reasons = _resolved(new, "line-15")["reasons"]
    assert [reason for reason in reasons if reason["sentence"] != WORDING] == [
        {"sentence": question} for question in questions
    ]
    assert not _questions(old, "line-15")
    assert not _questions(new, "line-15")


@pytest.mark.parametrize("case,prefixes", [
    ("same_statement_gain_and_loss", ("demo statement A: ",)),
    ("two_statements_two_losses", ("demo statement A: ", "demo statement B: ")),
    ("equal_labels", ("demo statement A, demo broker A: ", "demo statement A, demo broker B: ")),
])
def test_chromium_renders_exact_loss_prefixes_on_both_pages(
    tmp_path: Path, case: str, prefixes: tuple[str, ...],
) -> None:
    probe = rr._module("box7_loss_browser_probe", _census().LE)
    browser = probe._browser()
    if browser is None:
        pytest.skip("headless Chromium unavailable")
    if case == "equal_labels":
        saved = rr.saved_output(CORE, _equal_label_acts(), "demo.box7-loss.browser")
        assert saved["outcome"] == "success"
    else:
        saved = _saved(CORE, case)
    model = json.dumps(saved["model"], ensure_ascii=True).replace("<", "\\u003c")
    model_path = tmp_path / "model.json"
    model_path.write_text(model, encoding="utf-8")
    pages = {
        "product": _render_page(ROOT, WorkspaceCapability(tmp_path), model_path),
        "harness": HARNESS_PAGE.read_text(encoding="utf-8").replace("__FIXTURE_JSON__", model).encode(),
    }
    script = f"""<script>
    (() => {{
      const wording = {json.dumps(WORDING)};
      const expected = {json.dumps(prefixes)};
      const matched = {json.dumps([LINE16, "line-21", "line-7a"])}.every(id => {{
        const reasons = Array.from(document.querySelectorAll("#" + id + " .blocked-reasons li"))
          .filter(item => item.lastChild?.textContent === wording);
        return reasons.length === expected.length && reasons.every((item, index) =>
          item.querySelector("strong")?.textContent === expected[index] &&
          item.textContent === expected[index] + wording);
      }});
      document.body.dataset.prefixCheck = matched ? "matched" : "mismatch";
    }})();
    </script>"""
    for page_name, page in pages.items():
        path = tmp_path / f"{page_name}.html"
        path.write_bytes(page.replace(b"</body>", script.encode() + b"</body>"))
        with browser_startup_slot():
            dom = subprocess.run(
                [browser, "--headless", "--disable-gpu", "--no-sandbox", "--dump-dom", path.as_uri()],
                check=True, capture_output=True, text=True, timeout=90,
            ).stdout
        assert 'data-prefix-check="matched"' in dom, page_name
