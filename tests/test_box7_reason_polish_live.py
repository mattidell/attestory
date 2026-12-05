"""Box 7 reason polish through live_coordinate_run and the saved page."""

from copy import deepcopy
from functools import cache
import json
from pathlib import Path
import re
import subprocess
from typing import Any

import pytest

from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.tax.loader import box7_loss_check_ids, box7_loss_reason_group
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tools import recorded_replay as rr


ROOT = Path(__file__).resolve().parents[1]
LOSS = ROOT / "docs/phases/engine-breadth/milestones/box7-loss-reason-evidence/census.py"
POLISH = ROOT / "docs/phases/engine-breadth/milestones/box7-reason-polish-evidence/census.py"
HARNESS_PAGE = ROOT / "tools/presentation_harness/examples/pages/citation-walk.v1.html"
BASE = "v124"
CORE = "v125"
LINE16 = "line-sch-d-16"
FOCUS = (LINE16, "line-21", "line-7a")
BOX7_QUESTION = (
    'For each Form 1099-B or substitute statement you recorded a sale from, is box 7 '
    '("If checked, loss is not allowed based on amount in 1d") checked for any sale on it?'
)
WORDING = (
    "You answered yes to box 7 for each named statement, and each has a sale at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so line 16 and the lines that use it "
    "are not worked out. If no sale on a named statement has box 7 checked, change your box 7 answer "
    "for it to no."
)
OLD_WORDING = (
    "You answered yes to box 7 for this statement, and a sale on it is at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so the line is not worked out. "
    "If no sale on this statement has box 7 checked, change your box 7 answer for it to no."
)
FRAGMENT = (
    "Another rule says each named statement waits because "
    "line 16 and the lines that use it are not worked out."
)
LABEL_FRAGMENT = "line 16 and the lines that use it are not worked out"
GROUP = box7_loss_reason_group(
    "tax.us.2025.package.core-calculations", CORE, box7_loss_check_ids()[0],
)
assert isinstance(GROUP, str) and GROUP


@cache
def _loss() -> Any:
    return rr._module("box7_reason_polish_loss_census", LOSS)


@cache
def _polish() -> Any:
    return rr._module("box7_reason_polish_census", POLISH)


@cache
def _starts() -> dict[str, rr.Acts]:
    return dict(_loss().targeted_starts())


@cache
def _saved(version: str, case: str) -> dict[str, Any]:
    saved = rr.saved_output(version, _starts()[f"targeted/{case}"], "demo.box7-polish.live", capture_publications=True)
    assert saved["outcome"] == "success"
    return saved


def _resolved(saved: dict[str, Any], section_id: str = LINE16) -> dict[str, Any]:
    resolved, = (section["resolved"] for section in saved["model"]["sections"] if section["id"] == section_id)
    return dict(resolved)


def _questions(saved: dict[str, Any], section_id: str = LINE16) -> list[tuple[str, str]]:
    resolved = _resolved(saved, section_id)
    groups = {group["id"]: group for group in saved["model"]["questionGroups"]}
    return [
        (groups[ref["groupId"]]["answerTarget"]["factTypeId"], resolved["reasons"][index]["sentence"])
        for ref in resolved.get("questionRefs", []) for index in ref["reasonIndices"]
    ]


def _stable_sections(saved: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Disposition, value, codes, missing names and question links, without generated ids."""
    kept = ("disposition", "value", "activeCodes", "missing", "questionRefs")
    return {
        section["id"]: {key: section["resolved"][key] for key in kept if key in section["resolved"]}
        for section in saved["model"]["sections"]
    }


def _label(name: str) -> dict[str, str]:
    return {"statement": f"demo statement {name}", "taxYear": "2025"}


def _loss_reason(name: str, broker: str | None = None) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "sentence": WORDING, "statementLabel": _label(name), "box7LossGroup": GROUP,
    }
    if broker is not None:
        reason["statementPayerLabel"] = f"demo broker {broker}"
    return reason


def _question_reason(name: str) -> dict[str, Any]:
    return {"sentence": BOX7_QUESTION, "statementLabel": _label(name)}


def _assert_polished_losses(saved: dict[str, Any], section: str, names: tuple[str, ...]) -> None:
    reasons = _resolved(saved, section).get("reasons", [])
    assert [reason for reason in reasons if reason.get("sentence") == WORDING] == [
        _loss_reason(name) for name in names
    ]
    assert OLD_WORDING not in {reason.get("sentence") for reason in reasons}
    assert not _questions(saved, section)


@pytest.mark.parametrize("case,section,names", [
    *((f"one_loss/{slug}", LINE16, ("S",)) for slug in (
        "covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
        "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt",
    )),
    ("two_statements_two_losses", LINE16, ("A", "B")),
    ("two_statements_two_families", LINE16, ("A", "B")),
    ("one_loss/covered-st", "line-21", ("S",)),
    ("one_loss/covered-st", "line-7a", ("S",)),
])
def test_named_line_wording_fails_on_v124(case: str, section: str, names: tuple[str, ...]) -> None:
    old, new = (_saved(version, case) for version in (BASE, CORE))
    assert _stable_sections(old) == _stable_sections(new)
    assert not _polish().compare_saved(old, new)["protected_violation"]
    _assert_polished_losses(new, section, names)
    with pytest.raises(AssertionError):
        _assert_polished_losses(old, section, names)
    assert [reason["sentence"] for reason in _resolved(old, section)["reasons"] if "statementLabel" in reason] == [
        OLD_WORDING for _name in names
    ]


def test_two_statement_page_draws_one_sentence_in_entry_order() -> None:
    for case in ("two_statements_two_losses", "two_statements_two_families"):
        new = _saved(CORE, case)
        reasons = [reason for reason in _resolved(new)["reasons"] if reason["sentence"] == WORDING]
        assert [reason["statementLabel"]["statement"] for reason in reasons] == [
            "demo statement A", "demo statement B",
        ]


def test_mixed_family_labels_the_box7_question_and_keeps_it_unlinked() -> None:
    old, new = (_saved(version, "loss_beside_unanswered_other_family") for version in (BASE, CORE))
    assert _stable_sections(old) == _stable_sections(new)
    assert not _polish().compare_saved(old, new)["protected_violation"]
    assert _resolved(new)["reasons"] == [
        _question_reason("B"),
        _loss_reason("A"),
    ]
    assert not _questions(new)
    assert _resolved(old)["reasons"] == [
        {"sentence": BOX7_QUESTION},
        {"sentence": OLD_WORDING, "statementLabel": _label("A")},
    ]
    with pytest.raises(AssertionError):
        assert _resolved(old)["reasons"] == [_question_reason("B"), _loss_reason("A")]


def test_unanswered_question_is_labelled_on_the_three_lines() -> None:
    old, new = (_saved(version, "unanswered_gain") for version in (BASE, CORE))
    assert _stable_sections(old) == _stable_sections(new)
    assert not _polish().compare_saved(old, new)["protected_violation"]
    for section in FOCUS:
        assert _resolved(new, section)["reasons"] == [_question_reason("S")]
        assert WORDING not in {reason["sentence"] for reason in _resolved(new, section)["reasons"]}
        assert not _questions(new, section)
        assert _resolved(old, section)["reasons"] == [{"sentence": BOX7_QUESTION}]
        with pytest.raises(AssertionError):
            assert _resolved(old, section)["reasons"] == [_question_reason("S")]


@pytest.mark.parametrize("case,disposition", [
    ("yes_gain", "published_value"),
    ("no_loss", "published_value"),
    ("loss_beside_unanswered_same_family", "blocked"),
    ("count_not_ready_alone", "blocked"),
    ("loss_beside_count_not_ready", "blocked"),
])
def test_guards_keep_their_result(case: str, disposition: str) -> None:
    old, new = (_saved(version, case) for version in (BASE, CORE))
    comparison = _polish().compare_saved(old, new)
    assert not comparison["protected_violation"], comparison["diff_attributes"]
    assert _resolved(new)["disposition"] == _resolved(old)["disposition"] == disposition
    if case in {"yes_gain", "no_loss"}:
        assert _stable_sections(old) == _stable_sections(new)
        assert _resolved(new)["value"] == (1000 if case == "yes_gain" else -1000)
        assert not comparison["changed"]
        return
    if case == "loss_beside_unanswered_same_family":
        assert _stable_sections(old) == _stable_sections(new)
        assert _resolved(new)["reasons"] == [_question_reason("B")]
        assert _resolved(old)["reasons"] == [{"sentence": BOX7_QUESTION}]
        assert not _questions(new)
        return
    assert _stable_sections(old) == _stable_sections(new)
    assert _resolved(old).get("reasons") == _resolved(new).get("reasons")
    if case == "count_not_ready_alone":
        question, = _questions(new)
        assert question[0] == "tax.us.2025.f1099b.covered-lt.source-closure"
    if case == "loss_beside_count_not_ready":
        assert not _resolved(new).get("reasons")


def _relabelled(labels: dict[str, str]) -> Any:
    acts = deepcopy(_starts()["targeted/two_statements_two_families"])
    return _loss()._relabel(acts, labels)


@cache
def _entry_pair() -> tuple[dict[str, Any], dict[str, Any]]:
    acts = _relabelled({"demo.sfa.a.statement": "demo statement Z", "demo.sfa.b.statement": "demo statement A"})
    saved = tuple(
        rr.saved_output(version, acts, "demo.box7-polish.entry", capture_publications=True)
        for version in (BASE, CORE)
    )
    assert saved[0]["outcome"] == saved[1]["outcome"] == "success"
    return saved[0], saved[1]


@cache
def _collision_saved() -> dict[str, Any]:
    acts = _relabelled({"demo.sfa.b.statement": "demo statement A"})
    saved = rr.saved_output(CORE, acts, "demo.box7-polish.collision", capture_publications=True)
    assert saved["outcome"] == "success"
    return saved


def test_entry_order_wins_over_label_sort() -> None:
    old, new = _entry_pair()
    assert _stable_sections(old) == _stable_sections(new)
    reasons = [reason for reason in _resolved(new)["reasons"] if reason["sentence"] == WORDING]
    assert [reason["statementLabel"]["statement"] for reason in reasons] == [
        "demo statement Z", "demo statement A",
    ]


def test_equal_labels_keep_both_broker_names() -> None:
    assert [reason for reason in _resolved(_collision_saved())["reasons"] if reason["sentence"] == WORDING] == [
        _loss_reason("A", "A"), _loss_reason("A", "B"),
    ]


def test_chromium_draws_one_box7_sentence_on_both_pages(tmp_path: Path) -> None:
    probe = rr._module("box7_polish_browser_probe", _loss().LE)
    browser = probe._browser()
    if browser is None:
        pytest.skip("headless Chromium unavailable")
    checks = [
        (_saved(CORE, "one_loss/covered-st"), WORDING, ("demo statement S: ",), FOCUS),
        (_saved(CORE, "two_statements_two_losses"), WORDING, ("demo statement A and demo statement B: ",), (LINE16,)),
        (_saved(CORE, "two_statements_two_families"), WORDING, ("demo statement A and demo statement B: ",), (LINE16,)),
        (_saved(BASE, "two_statements_two_losses"), OLD_WORDING, ("demo statement A: ", "demo statement B: "), (LINE16,)),
    ]
    checks.append((_entry_pair()[1], WORDING, ("demo statement Z and demo statement A: ",), (LINE16,)))
    checks.append((
        _collision_saved(), WORDING,
        ("demo statement A, demo broker A and demo statement A, demo broker B: ",),
        (LINE16,),
    ))
    for saved, wording, prefixes, sections in checks:
        model = json.dumps(saved["model"], ensure_ascii=True).replace("<", "\\u003c")
        model_path = tmp_path / "model.json"
        model_path.write_text(model, encoding="utf-8")
        pages = {
            "product": _render_page(ROOT, WorkspaceCapability(tmp_path), model_path),
            "harness": HARNESS_PAGE.read_text(encoding="utf-8").replace("__FIXTURE_JSON__", model).encode(),
        }
        script = f"""<script>
        (() => {{
          const wording = {json.dumps(wording)};
          const expected = {json.dumps(prefixes)};
          const matched = {json.dumps(list(sections))}.every(id => {{
            const reasons = Array.from(document.querySelectorAll("#" + id + " .blocked-reasons li"))
              .filter(item => (item.lastChild && item.lastChild.textContent) === wording);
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


def _copy(version: str, case: str) -> dict[str, Any]:
    model = deepcopy(_saved(version, case)["model"])
    assert isinstance(model, dict)
    return model


def _section_reasons(model: dict[str, Any], section: str = LINE16) -> list[dict[str, Any]]:
    resolved, = (item["resolved"] for item in model["sections"] if item["id"] == section)
    reasons = resolved.get("reasons")
    assert isinstance(reasons, list)
    return reasons


def _product_page(model: dict[str, Any], directory: Path, name: str) -> bytes:
    path = directory / f"{name}.json"
    path.write_text(json.dumps(model), encoding="utf-8")
    return _render_page(ROOT, WorkspaceCapability(directory), path)


def _harness_page(model: dict[str, Any]) -> bytes:
    payload = json.dumps(model, ensure_ascii=True).replace("<", "\\u003c")
    return HARNESS_PAGE.read_text(encoding="utf-8").replace("__FIXTURE_JSON__", payload).encode()


def _renderer_bytes(page: bytes) -> bytes:
    """The served page aside from the inlined model."""
    text = page.decode("utf-8")
    start = text.index("const MODEL = Object.freeze(")
    end = text.index(");\n\nconst KNOWN_DISPOSITIONS", start)
    return (text[:start] + text[end:]).encode("utf-8")


def _drawn(browser: str, page: bytes, directory: Path, name: str, section: str = LINE16) -> list[str]:
    script = (
        "<script>(() => {"
        f'const items = Array.from(document.querySelectorAll("#{section} .blocked-reasons li"))'
        ".map((item) => item.textContent);"
        'const node = document.createElement("pre");'
        'node.id = "drawn-items";'
        "node.textContent = JSON.stringify(items);"
        "document.body.appendChild(node);"
        "})();</script>"
    )
    path = directory / f"{name}.html"
    path.write_bytes(page.replace(b"</body>", script.encode() + b"</body>", 1))
    with browser_startup_slot():
        dom = subprocess.run(
            [browser, "--headless", "--disable-gpu", "--no-sandbox", "--dump-dom", path.as_uri()],
            check=True, capture_output=True, text=True, timeout=90,
        ).stdout
    found = re.search(r'<pre id="drawn-items">(.*?)</pre>', dom, re.DOTALL)
    assert found is not None, name
    loaded = json.loads(found.group(1))
    assert isinstance(loaded, list)
    return [str(item) for item in loaded]


def test_grouping_follows_the_declared_key(tmp_path: Path) -> None:
    """The page joins on box7LossGroup. Sentence text does not select the group or the script."""
    probe = rr._module("box7_polish_group_probe", _loss().LE)
    browser = probe._browser()
    if browser is None:
        pytest.skip("headless Chromium unavailable")

    plain_v124 = _product_page(_copy(BASE, "two_statements_two_losses"), tmp_path, "plain-v124")
    previous = _renderer_bytes(plain_v124)
    assert b"box7LossGroup" not in previous
    assert b"BEGIN BOX 7 REASON POLISH" not in plain_v124

    polished = _product_page(_copy(CORE, "two_statements_two_losses"), tmp_path, "plain-v125")
    assert b"function box7LossGroup" in _renderer_bytes(polished)
    assert _renderer_bytes(polished) != previous

    altered_sentence = "Demo altered loss sentence for the named statements."
    altered = _copy(CORE, "two_statements_two_losses")
    keyed = [reason for reason in _section_reasons(altered) if reason.get("box7LossGroup") == GROUP]
    assert [reason["statementLabel"]["statement"] for reason in keyed] == [
        "demo statement A", "demo statement B",
    ]
    for reason in keyed:
        reason["sentence"] = altered_sentence
    altered_pages = {
        "product": _product_page(altered, tmp_path, "altered-v125"),
        "harness": _harness_page(altered),
    }
    expected_group = [f"demo statement A and demo statement B: {altered_sentence}"]
    for name, page in altered_pages.items():
        assert _drawn(browser, page, tmp_path, f"altered-{name}") == expected_group

    swapped = _copy(BASE, "two_statements_two_losses")
    swapped_reasons = [
        reason for reason in _section_reasons(swapped) if reason.get("sentence") == OLD_WORDING
    ]
    assert len(swapped_reasons) == 2
    for reason in swapped_reasons:
        assert "box7LossGroup" not in reason
        reason["sentence"] = WORDING
    swapped_page = _product_page(swapped, tmp_path, "swapped-v124")
    assert _renderer_bytes(swapped_page) == previous
    separate = [f"demo statement A: {WORDING}", f"demo statement B: {WORDING}"]
    assert _drawn(browser, swapped_page, tmp_path, "swapped-product") == separate
    assert _drawn(browser, _harness_page(swapped), tmp_path, "swapped-harness") == separate

    unrelated = _copy(CORE, "two_statements_two_losses")
    unrelated_reasons = _section_reasons(unrelated)
    for name in ("C", "D"):
        unrelated_reasons.append({"sentence": FRAGMENT, "statementLabel": _label(name)})
    unrelated_expected = [
        f"demo statement A and demo statement B: {WORDING}",
        f"demo statement C: {FRAGMENT}",
        f"demo statement D: {FRAGMENT}",
    ]
    for name, page in {
        "product": _product_page(unrelated, tmp_path, "unrelated-v125"),
        "harness": _harness_page(unrelated),
    }.items():
        drawn = _drawn(browser, page, tmp_path, f"unrelated-{name}")
        assert drawn == unrelated_expected
        assert f"demo statement C and demo statement D: {FRAGMENT}" not in drawn

    labelled = _copy(BASE, "two_statements_two_losses")
    labelled_names = []
    for reason in _section_reasons(labelled):
        label = reason.get("statementLabel")
        if isinstance(label, dict) and isinstance(label.get("statement"), str):
            label["statement"] = f"{label['statement']} {LABEL_FRAGMENT}"
            labelled_names.append(label["statement"])
    assert labelled_names
    labelled_page = _product_page(labelled, tmp_path, "labelled-v124")
    assert _renderer_bytes(labelled_page) == previous
    drawn_labels = _drawn(browser, labelled_page, tmp_path, "labelled-product")
    assert drawn_labels == [f"{name}: {OLD_WORDING}" for name in labelled_names]
