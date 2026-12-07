"""Box 7 reason polish on core v1, through live_coordinate_run and the saved page.

A covered sale at a loss with box 7 answered yes draws the current wording
(the long "each named statement" sentence) and the declared group key.
A gain with box 7 yes publishes 1,000. A loss with box 7 no publishes -1,000.
An unanswered box 7 asks the current question. Two statements keep entry
order. The page joins on ``box7LossGroup``.

The old starts came from the sale audit harness, which no longer imports.
These returns are covered short-term and long-term sales on the current
base. ``saved_output`` is not used: it loads that same harness.
"""

from __future__ import annotations

import json
import re
import subprocess
from copy import deepcopy
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.tax.loader import box7_loss_check_ids, box7_loss_reason_group
from tests import core_v1
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _add, _assert, _close, _head, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

ROOT = core_v1.ROOT
HARNESS_PAGE = ROOT / "tools/presentation_harness/examples/pages/citation-walk.v1.html"
P = "tax.us.2025."
LINE16 = "line-sch-d-16"
FOCUS = (LINE16, "line-21", "line-7a")
BOX7 = P + "f1099b.statement-box7-loss-not-allowed"
ONLY_BOX2A = P + "exception1.only-box2a-capital-gains"
NO_LOSSES = P + "exception1.no-capital-losses"
LT_CLOSURE = P + "f1099b.covered-lt.source-closure"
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
    "tax.us.2025.package.core-calculations", "v1", box7_loss_check_ids()[0],
)
assert isinstance(GROUP, str) and GROUP
FLAGS = (
    "box_1f_market_discount", "ordinary_indicated", "qof_indicated",
    "taxpayer_side_adjustment", "collectibles_or_special_rate",
)


def _browser() -> str | None:
    home = Path.home()
    candidates = [
        *sorted(home.glob("Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True),
        *sorted(home.glob(".cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
    ]
    found = next((str(path) for path in candidates if path.is_file()), None)
    if found:
        return found
    import shutil
    return shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")


def _drop(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(finding, dict) and str(finding.get("fact_id", "")).split("|", 1)[0] in types for finding in candidates):
            continue
        kept.append(json.loads(json.dumps(act)))
    return kept


def _introduce(acts: list[dict[str, Any]], entity_id: str, kind: str, label: str) -> None:
    _add(acts, "entity-introduced", {"entity": {
        "schema": "entity.v1", "id": entity_id, "kind": kind, "label": label,
    }})


def _latest_head(acts: list[dict[str, Any]], family: str) -> str:
    """Genesis, or the successor no later transition in this family names as predecessor."""
    genesis = _head(acts, family)
    predecessors: set[str] = set()
    successors: list[str] = []
    for act in acts:
        if act.get("kind") != "member-transition":
            continue
        payload = act["payload"]
        if payload.get("family", {}).get("id") != family:
            continue
        link = payload["successor"]
        successors.append(str(link["id"]))
        predecessors.add(str(link["predecessor"]))
    tips = [item for item in successors if item not in predecessors]
    return tips[-1] if tips else genesis


def _sale(
    acts: list[dict[str, Any]], family: str, tag: str, proceeds: float, basis: float,
    box7: str | None, *, long_term: str,
) -> None:
    _introduce(acts, f"demo.box7.{tag}.broker", "tax.us.f1099b-broker", f"demo broker {tag.upper()}")
    _introduce(acts, f"demo.box7.{tag}.statement", "tax.us.f1099b-statement", f"demo statement {tag.upper()}")
    _introduce(acts, f"demo.box7.{tag}.transaction", "tax.us.f1099b-transaction", f"demo sale {tag.upper()}")
    keys = (
        ("broker", f"demo.box7.{tag}.broker"),
        ("statement", f"demo.box7.{tag}.statement"),
        ("transaction", f"demo.box7.{tag}.transaction"),
    )
    value = {
        "proceeds": proceeds, "basis": basis, "covered_security": "yes",
        "basis_reported_to_irs": "yes", "long_term": long_term,
        "box_1g_wash_sale_adjustment": "no", **{flag: "no" for flag in FLAGS},
    }
    closure = family + ".source-closure"
    # A second sale in the same family continues the horizon the first wrote.
    # Drop the closure the previous sale recorded, then close again at the tip.
    kept = _drop(acts, {closure})
    acts.clear()
    acts.extend(kept)
    head = _latest_head(acts, family)
    step = sum(
        1 for act in acts
        if act.get("kind") == "member-transition" and act["payload"]["family"]["id"] == family
    )
    head = _transition(
        acts, (family, "v1"), head, f"demo.box7.{family.rsplit('.', 1)[-1]}.h{step + 1}",
        f"demo.box7.{tag}.member", family + "-txn", keys, value,
    )
    if box7 is not None:
        _assert(acts, f"demo.box7.{tag}.box7", BOX7, (("statement", f"demo.box7.{tag}.statement"),), box7)
    _close(acts, closure, head, f"demo.box7.{tag}.closure")


def _prepare(loss: bool, *closures: str) -> list[dict[str, Any]]:
    acts = _drop(base_return(), {ONLY_BOX2A, NO_LOSSES, *closures})
    _assert(acts, "demo.box7.only2a", ONLY_BOX2A, (), "no")
    _assert(acts, "demo.box7.noloss", NO_LOSSES, (), "no" if loss else "yes")
    return acts


def _starts() -> dict[str, list[dict[str, Any]]]:
    st = P + "f1099b.covered-st"
    lt = P + "f1099b.covered-lt"
    loss = _prepare(True, st + ".source-closure")
    _sale(loss, st, "s", 1000, 2000, "yes", long_term="no")
    gain = _prepare(False, st + ".source-closure")
    _sale(gain, st, "s", 5000, 4000, "yes", long_term="no")
    no_loss = _prepare(True, st + ".source-closure")
    _sale(no_loss, st, "s", 1000, 2000, "no", long_term="no")
    unanswered = _prepare(False, st + ".source-closure")
    _sale(unanswered, st, "s", 5000, 4000, None, long_term="no")
    two = _prepare(True, st + ".source-closure")
    _sale(two, st, "a", 1000, 2000, "yes", long_term="no")
    _sale(two, st, "b", 1000, 1500, "yes", long_term="no")
    families = _prepare(True, st + ".source-closure", lt + ".source-closure")
    _sale(families, st, "a", 1000, 2000, "yes", long_term="no")
    _sale(families, lt, "b", 1000, 1500, "yes", long_term="yes")
    same = _prepare(True, st + ".source-closure")
    _sale(same, st, "a", 1000, 2000, "yes", long_term="no")
    _sale(same, st, "b", 2000, 1000, None, long_term="no")
    other = _prepare(True, st + ".source-closure", lt + ".source-closure")
    _sale(other, st, "a", 1000, 2000, "yes", long_term="no")
    _sale(other, lt, "b", 2000, 1000, None, long_term="yes")
    open_lt = _drop(base_return(), {LT_CLOSURE})
    beside = _prepare(True, st + ".source-closure", LT_CLOSURE)
    _sale(beside, st, "s", 1000, 2000, "yes", long_term="no")
    return {
        "one_loss/covered-st": loss,
        "yes_gain": gain,
        "no_loss": no_loss,
        "unanswered_gain": unanswered,
        "two_statements_two_losses": two,
        "two_statements_two_families": families,
        "loss_beside_unanswered_same_family": same,
        "loss_beside_unanswered_other_family": other,
        "count_not_ready_alone": open_lt,
        "loss_beside_count_not_ready": beside,
    }


def _relabel(acts: list[dict[str, Any]], labels: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = json.loads(json.dumps(acts))
    for act in out:
        if act.get("kind") == "entity-introduced":
            entity = act["payload"]["entity"]
            if entity["id"] in labels:
                entity["label"] = labels[entity["id"]]
    return out


@cache
def _saved(case: str) -> dict[str, Any]:
    withhold = (LT_CLOSURE,) if "count_not_ready" in case else ()
    return _run(case, _starts()[case], withhold)


def _run(name: str, acts: list[dict[str, Any]], withhold: tuple[str, ...] = ()) -> dict[str, Any]:
    finished = _finish(acts, note="demo.box7-polish." + name.replace("/", "."), withhold=withhold)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id="demo.box7-polish." + name.replace("/", "."),
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None
        return {"model": json.loads(outcome.presentation_path.read_text(encoding="utf-8"))}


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
    ("one_loss/covered-st", LINE16, ("S",)),
    ("two_statements_two_losses", LINE16, ("A", "B")),
    ("two_statements_two_families", LINE16, ("A", "B")),
    ("one_loss/covered-st", "line-21", ("S",)),
    ("one_loss/covered-st", "line-7a", ("S",)),
])
def test_named_line_wording(case: str, section: str, names: tuple[str, ...]) -> None:
    _assert_polished_losses(_saved(case), section, names)


def test_two_statement_page_draws_one_sentence_in_entry_order() -> None:
    for case in ("two_statements_two_losses", "two_statements_two_families"):
        reasons = [reason for reason in _resolved(_saved(case))["reasons"] if reason["sentence"] == WORDING]
        assert [reason["statementLabel"]["statement"] for reason in reasons] == [
            "demo statement A", "demo statement B",
        ]


def test_mixed_family_labels_the_box7_question_and_keeps_it_unlinked() -> None:
    saved = _saved("loss_beside_unanswered_other_family")
    assert _resolved(saved)["reasons"] == [
        _question_reason("B"),
        _loss_reason("A"),
    ]
    assert not _questions(saved)


def test_unanswered_question_is_labelled_on_the_three_lines() -> None:
    saved = _saved("unanswered_gain")
    for section in FOCUS:
        assert _resolved(saved, section)["reasons"] == [_question_reason("S")]
        assert WORDING not in {reason["sentence"] for reason in _resolved(saved, section)["reasons"]}
        assert not _questions(saved, section)


@pytest.mark.parametrize("case,disposition", [
    ("yes_gain", "published_value"),
    ("no_loss", "published_value"),
    ("loss_beside_unanswered_same_family", "blocked"),
    ("count_not_ready_alone", "blocked"),
    ("loss_beside_count_not_ready", "blocked"),
])
def test_guards_keep_their_result(case: str, disposition: str) -> None:
    saved = _saved(case)
    assert _resolved(saved)["disposition"] == disposition
    if case in {"yes_gain", "no_loss"}:
        assert _resolved(saved)["value"] == (1000 if case == "yes_gain" else -1000)
        return
    if case == "loss_beside_unanswered_same_family":
        assert _resolved(saved)["reasons"] == [_question_reason("B")]
        assert not _questions(saved)
        return
    if case == "count_not_ready_alone":
        question, = _questions(saved)
        assert question[0] == LT_CLOSURE
    if case == "loss_beside_count_not_ready":
        assert not _resolved(saved).get("reasons")


@cache
def _entry_saved() -> dict[str, Any]:
    acts = _relabel(_starts()["two_statements_two_families"], {
        "demo.box7.a.statement": "demo statement Z",
        "demo.box7.b.statement": "demo statement A",
    })
    return _run("entry", acts)


@cache
def _collision_saved() -> dict[str, Any]:
    acts = _relabel(_starts()["two_statements_two_families"], {
        "demo.box7.a.statement": "demo statement A",
        "demo.box7.b.statement": "demo statement A",
    })
    return _run("collision", acts)


def test_entry_order_wins_over_label_sort() -> None:
    reasons = [reason for reason in _resolved(_entry_saved())["reasons"] if reason["sentence"] == WORDING]
    assert [reason["statementLabel"]["statement"] for reason in reasons] == [
        "demo statement Z", "demo statement A",
    ]


def test_equal_labels_keep_both_broker_names() -> None:
    assert [reason for reason in _resolved(_collision_saved())["reasons"] if reason["sentence"] == WORDING] == [
        _loss_reason("A", "A"), _loss_reason("A", "B"),
    ]


def test_chromium_draws_one_box7_sentence_on_both_pages(tmp_path: Path) -> None:
    browser = _browser()
    if browser is None:
        pytest.skip("headless Chromium unavailable")
    checks = [
        (_saved("one_loss/covered-st"), WORDING, ("demo statement S: ",), FOCUS),
        (_saved("two_statements_two_losses"), WORDING, ("demo statement A and demo statement B: ",), (LINE16,)),
        (_saved("two_statements_two_families"), WORDING, ("demo statement A and demo statement B: ",), (LINE16,)),
        (_entry_saved(), WORDING, ("demo statement Z and demo statement A: ",), (LINE16,)),
        (
            _collision_saved(), WORDING,
            ("demo statement A, demo broker A and demo statement A, demo broker B: ",),
            (LINE16,),
        ),
    ]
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


def _copy(case: str) -> dict[str, Any]:
    model = deepcopy(_saved(case)["model"])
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


def _without_group(model: dict[str, Any]) -> dict[str, Any]:
    for reason in _section_reasons(model):
        reason.pop("box7LossGroup", None)
    return model


def test_grouping_follows_the_declared_key(tmp_path: Path) -> None:
    """The page joins on box7LossGroup. Sentence text does not select the group."""
    browser = _browser()
    if browser is None:
        pytest.skip("headless Chromium unavailable")

    current = _copy("two_statements_two_losses")
    polished = _product_page(current, tmp_path, "plain")
    assert b"function box7LossGroup" in _renderer_bytes(polished)

    altered_sentence = "Demo altered loss sentence for the named statements."
    altered = _copy("two_statements_two_losses")
    keyed = [reason for reason in _section_reasons(altered) if reason.get("box7LossGroup") == GROUP]
    assert [reason["statementLabel"]["statement"] for reason in keyed] == [
        "demo statement A", "demo statement B",
    ]
    for reason in keyed:
        reason["sentence"] = altered_sentence
    expected_group = [f"demo statement A and demo statement B: {altered_sentence}"]
    for name, page in {
        "product": _product_page(altered, tmp_path, "altered"),
        "harness": _harness_page(altered),
    }.items():
        assert _drawn(browser, page, tmp_path, f"altered-{name}") == expected_group

    swapped = _without_group(_copy("two_statements_two_losses"))
    separate = [f"demo statement A: {WORDING}", f"demo statement B: {WORDING}"]
    assert _drawn(browser, _product_page(swapped, tmp_path, "swapped"), tmp_path, "swapped-product") == separate
    assert _drawn(browser, _harness_page(swapped), tmp_path, "swapped-harness") == separate

    unrelated = _copy("two_statements_two_losses")
    unrelated_reasons = _section_reasons(unrelated)
    for name in ("C", "D"):
        unrelated_reasons.append({"sentence": FRAGMENT, "statementLabel": _label(name)})
    unrelated_expected = [
        f"demo statement A and demo statement B: {WORDING}",
        f"demo statement C: {FRAGMENT}",
        f"demo statement D: {FRAGMENT}",
    ]
    for name, page in {
        "product": _product_page(unrelated, tmp_path, "unrelated"),
        "harness": _harness_page(unrelated),
    }.items():
        drawn = _drawn(browser, page, tmp_path, f"unrelated-{name}")
        assert drawn == unrelated_expected
        assert f"demo statement C and demo statement D: {FRAGMENT}" not in drawn

    labelled = _without_group(_copy("two_statements_two_losses"))
    labelled_names = []
    for reason in _section_reasons(labelled):
        label = reason.get("statementLabel")
        if isinstance(label, dict) and isinstance(label.get("statement"), str):
            label["statement"] = f"{label['statement']} {LABEL_FRAGMENT}"
            labelled_names.append(label["statement"])
    assert labelled_names
    drawn_labels = _drawn(
        browser, _product_page(labelled, tmp_path, "labelled"), tmp_path, "labelled-product",
    )
    assert drawn_labels == [f"{name}: {WORDING}" for name in labelled_names]
