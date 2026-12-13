"""Live acceptance controls for Form 1099-K box 4 and prior revision replay."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for
from packages.kernel.horizons import current_horizon_id
from packages.tax import f1099k_box4 as box4
from packages.tax.f1099k_statement_recording import (
    F1099KRecordingRefused,
    close_f1099k_box4_durably,
    record_f1099k_box4_durably,
    record_f1099k_statement_durably,
    retract_f1099k_statement_durably,
)
from packages.tax.f1099k_statement_review import prepare_f1099k_statement_review
from tests import core_v1
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tests.helpers.current_core_returns import state_taxpayer_facts
from tests.test_f1099k_personal_item_sale_track1 import Q5
from tests.test_form_1099_k_income import _splice_many, _supported_answers
from tests.test_form_1099_withholding import (
    G_B4,
    G_B4_CLOSURE,
    G_B4_FAMILY,
    ROOT,
    USER,
    _close,
    _head,
    _transition,
    _unemployment,
    _w2_withholding,
)
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.helpers.browsers import dump_chrome
from tools import recorded_replay as rr
from tools.sale_amounts_migration import act_finding, registry

BROWSER = dump_chrome()

pytestmark = pytest.mark.live

AT = "2026-12-02T12:00:00Z"
KEYS_A = {"payer": "demo.platform.a", "statement": "demo.stmt.a", "tax-year": "2025"}
KEYS_B = {"payer": "demo.platform.b", "statement": "demo.stmt.b", "tax-year": "2025"}
CLOSURE_QUESTION = "Have you checked box 4 on every Form 1099-K"
AMOUNT_QUESTION = "What federal income tax was withheld in box 4"
REVIEW_QUESTION = "Can you review the Form 1099-K"


@pytest.fixture(scope="module")
def base() -> list[dict[str, Any]]:
    harness = rr._get_harness()
    acts = harness.answer(harness.opened(), **harness.honest(set()))
    acts = harness.say(acts, "tax.us.2025.f1099b.no-sale-box4-present", "no", "demo.f1099k-box4.no-b")
    return state_taxpayer_facts(acts, core="v1")


def finished(acts: list[dict[str, Any]], *, withhold: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    staged = _finish(
        acts, note="demo.f1099k-box4",
        withhold=(box4.CLOSURE, *withhold),
    )
    return cast(list[dict[str, Any]], rr._get_harness()._handover(staged, surface=core_v1.SURFACE, reconfirm=True))


def journal(path: Path, acts: list[dict[str, Any]], *, withhold: tuple[str, ...] = ()) -> ActLog:
    log = ActLog(path, registry())
    entries = finished(acts, withhold=withhold)
    package_act, = (act for act in entries if act["kind"] == "package-adoption")
    ordered = [package_act, *(act for act in entries if act is not package_act)]
    for index, act in enumerate(ordered):
        act["committed_against"] = index
    log.append_batch(ordered, expected_revision=0)
    return log


def provenance(log: ActLog, note: str) -> dict[str, Any]:
    return {"submission_id": f"demo.f1099k-box4.{note}", "actor": USER, "at": AT,
            "expected_revision": log.read().revision}


def answer(log: ActLog, amounts: list[tuple[dict[str, str], float]], note: str, **options: Any) -> dict[str, Any]:
    return record_f1099k_box4_durably(log, log.registry, amounts=amounts, **provenance(log, note), **options)


def close(log: ActLog, note: str) -> dict[str, Any]:
    return close_f1099k_box4_durably(log, log.registry, **provenance(log, note))


def saved(path: Path, acts: tuple[dict[str, Any], ...], version: str, note: str) -> dict[str, Any]:
    outcome = live_coordinate_run(
        WorkspaceCapability(path), repo_root=ROOT, authoritative_acts=acts, workspace_revision=len(acts),
        run_scope={"jurisdiction": "us", "year": "2025"}, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id=f"demo.f1099k-box4.{note}",
        governance_pins=[], surface=rr.resolve_core(version).surface(), output_name=f"{note}.json",
    )
    assert outcome.refusal is None
    assert outcome.output_path is not None and outcome.presentation_path is not None
    return {
        "report": json.loads(outcome.output_path.read_text()),
        "model": json.loads(outcome.presentation_path.read_text()),
        "findings": {publication.finding["symbol"]: publication.finding for publication in outcome.publications or ()},
    }


def line(run: dict[str, Any], number: str) -> dict[str, Any]:
    return next(section["resolved"] for section in run["model"]["sections"] if section["id"] == "line-" + number)


def reachable(run: dict[str, Any], number: str) -> set[str]:
    model = run["model"]
    graph = model["explanationGraph"]
    pending = [graph["roots"][model["sectionRoots"]["line-" + number]["root"]]["target"]]
    visited: set[str] = set()
    while pending:
        key = pending.pop()
        if key not in visited:
            visited.add(key)
            pending.extend(edge["target"] for edge in graph["nodes"][key]["edges"])
    return {graph["nodes"][key]["id"] for key in visited}


def amount(run: dict[str, Any], number: str) -> Decimal:
    return Decimal(str(line(run, number)["value"]))


def blocked(run: dict[str, Any], code: str, question: str) -> list[dict[str, Any]]:
    field = line(run, "25b")
    assert field["disposition"] == "blocked"
    assert code in field["activeCodes"]
    reasons = [row for row in field["reasons"] if row["sentence"].startswith(question)]
    assert reasons
    for dependent in ("25d", "33", "35a", "37"):
        assert line(run, dependent)["disposition"] == "blocked"
    return reasons


def test_nonzero_moves_payments_refund_and_balance_due(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    for label, withheld, bottom, direction in (("refund", 4500, "35a", 1), ("owed", 2000, "37", -1)):
        acts = deepcopy(base)
        _w2_withholding(acts, withheld)
        runs = []
        for value in (0.0, 150.0):
            log = journal(tmp_path / f"{label}.{value}", _splice_many(acts, statements=[(value, None)]))
            answer(log, [(KEYS_A, value)], label)
            close(log, label)
            runs.append(saved(tmp_path / f"{label}.run.{value}", log.read().acts, core_v1.PACKAGE_VERSION, label))
        zero, positive = runs
        for number in ("25b", "25d", "33"):
            assert amount(positive, number) - amount(zero, number) == 150
        assert amount(positive, bottom) - amount(zero, bottom) == 150 * direction
        if label == "refund":
            assert (amount(zero, bottom), amount(positive, bottom)) == (Decimal(625), Decimal(775))
        for symbol, finding in zero["findings"].items():
            if ".income." in symbol or ".tax." in symbol or ".schedule1." in symbol:
                assert positive["findings"][symbol]["value"] == finding["value"]


def test_named_cents_inputs_are_reachable_through_subtotal(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = journal(tmp_path / "log", _splice_many(base, statements=[(0.0, None), (0.0, None)]))
    # Half-up rounding each 0.29 separately would give zero.
    entered = answer(log, [(KEYS_A, 0.29), (KEYS_B, 0.29)], "cents")
    close(log, "cents")
    run = saved(tmp_path / "run", log.read().acts, core_v1.PACKAGE_VERSION, "cents")
    assert amount(run, "25b") == 1
    subtotal = run["findings"]["tax.us.2025.f1099k.b4-withholding-subtotal"]
    line_finding = run["findings"]["tax.us.2025.payments.line25b"]
    assert Decimal(subtotal["value"]) == Decimal("0.58")
    assert subtotal["id"] in {pin["id"] for pin in line_finding["pins"]}
    assert set(entered["finding_ids"]) <= {pin["id"] for pin in subtotal["pins"]}
    assert [run["model"]["pinLabels"][fid] for fid in entered["finding_ids"]] == ["Synthetic (Synthetic)", "Synthetic (Synthetic)"]
    assert {subtotal["id"], *entered["finding_ids"]} <= reachable(run, "25b")


def test_independent_closure_empty_zero_false_and_displaced(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    cases: list[tuple[str, list[tuple[float, str | None]]]] = [("empty", []), ("zero", [(0.0, None)])]
    for label, statements in cases:
        log = journal(tmp_path / label, _splice_many(base, statements=statements))
        if statements:
            answer(log, [(KEYS_A, 0.0)], label)
        run = saved(tmp_path / f"{label}.open", log.read().acts, core_v1.PACKAGE_VERSION, label)
        blocked(run, "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
        closure = close(log, label)
        closed = log.read().acts
        run = saved(tmp_path / f"{label}.closed", closed, core_v1.PACKAGE_VERSION, label)
        assert (amount(run, "25b"), amount(run, "33"), amount(run, "35a")) == (Decimal(0), Decimal(4500), Decimal(625))
        false = deepcopy(closed)
        next(act_finding(act) for act in false if act_finding(act).get("id") == closure["finding_ids"][0])["value"] = False
        blocked(saved(tmp_path / f"{label}.false", false, core_v1.PACKAGE_VERSION, label), "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)


def test_unmatched_and_missing_amounts_block_even_when_closed(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    orphan = [
        act for act in _splice_many([], statements=[(150.0, None)])
        if act["kind"] == "entity-introduced" or act_finding(act).get("fact_id", "").startswith(box4.LEGACY_BOX4 + "|")
    ]
    log = journal(tmp_path / "orphan", [*_splice_many(base, statements=[]), *orphan])
    before_close = saved(tmp_path / "orphan.open", log.read().acts, core_v1.PACKAGE_VERSION, "orphan.open")
    blocked(before_close, "SOURCE_SET_UNCLOSED", REVIEW_QUESTION)
    close(log, "orphan")
    run = saved(tmp_path / "orphan.run", log.read().acts, core_v1.PACKAGE_VERSION, "orphan")
    assert blocked(run, "DEPENDENCY_ABSENT", REVIEW_QUESTION)[0]["statementLabel"]["statement"] == "Synthetic"

    # The second payer shares the first payer's statement entity.
    mixed: list[dict[str, Any]] = _splice_many(base, statements=[(0.0, None), (0.0, Q5)])
    same_id = [
        json.loads(json.dumps(act).replace("demo.stmt.b", "demo.stmt.a"))
        for act in mixed
        if act["payload"].get("entity", {}).get("id") != "demo.stmt.b"
        and act_finding(act).get("id") != "demo.fk.f1099k.box4.1"
    ]
    log = journal(tmp_path / "same", same_id)
    answer(log, [(KEYS_A, 0.0)], "same")
    close(log, "same")
    run = saved(tmp_path / "same.run", log.read().acts, core_v1.PACKAGE_VERSION, "same")
    assert len(blocked(run, "DEPENDENCY_ABSENT", AMOUNT_QUESTION)) == 1
    refs = {ref["groupId"] for ref in line(run, "25b")["questionRefs"]}
    targets = [
        group["answerTarget"]["factId"] for group in run["model"]["questionGroups"]
        if group["id"] in refs and group["question"].startswith(AMOUNT_QUESTION)
    ]
    assert targets == [box4.BOX4 + "|payer=demo.platform.b,statement=demo.stmt.a,tax-year=2025"]
    assert line(run, "sch1-10")["disposition"] == "blocked"
    keys_b = {**KEYS_B, "statement": KEYS_A["statement"]}
    second = answer(log, [(keys_b, 1.0)], "same.b")
    close(log, "same.b")
    answered = log.read().acts
    run = saved(tmp_path / "same.answered", answered, core_v1.PACKAGE_VERSION, "same.b")
    assert amount(run, "25b") == 1
    assert line(run, "sch1-10")["disposition"] == "blocked"
    unreadable = deepcopy(answered)
    next(act_finding(act) for act in unreadable if act_finding(act).get("id") == second["finding_ids"][0])["value"] = 1.001
    blocked(saved(tmp_path / "unreadable", unreadable, core_v1.PACKAGE_VERSION, "unreadable"), "DEPENDENCY_ABSENT", AMOUNT_QUESTION)


def test_current_box4_answers_preserve_history_and_enforce_lifecycle(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = journal(tmp_path / "log", _splice_many(base, statements=[(150.0, None)]))
    old = log.read()
    original = saved(tmp_path / "before", old.acts, core_v1.PACKAGE_VERSION, "pinned")
    blocked(original, "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    pinned_model, = (tmp_path / "before").rglob("pinned.presentation.json")
    original_bytes = pinned_model.read_bytes()
    with pytest.raises(F1099KRecordingRefused, match="batch with no acts"):
        answer(log, [], "upgrade.empty")
    assert log.read().acts == old.acts
    upgraded = answer(log, [(KEYS_A, 150.0)], "upgrade")
    assert log.read().acts[:old.revision] == old.acts
    assert "demo.fk.f1099k.box4" in upgraded["state"].findings
    current = compute_currency(upgraded["state"]).current_finding_ids
    assert "demo.fk.f1099k.box4" not in current
    new_id, = upgraded["finding_ids"]
    assert new_id in current
    new_finding = upgraded["state"].findings[new_id]
    assert new_finding["fact_id"] == fact_id_for(box4.BOX4, tuple(sorted(KEYS_A.items())))
    assert new_finding["value"] == 150
    assert not any(upgraded["state"].findings[fid]["fact_id"].startswith(box4.CLOSURE + "|") for fid in current)
    blocked(saved(tmp_path / "open", log.read().acts, core_v1.PACKAGE_VERSION, "open"), "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    closed = close(log, "upgrade")
    closed_id, = closed["finding_ids"]
    state = closed["state"]
    horizon = current_horizon_id(state.horizon_state, family={"id": box4.FAMILY, "version": "v1"},
                                 scope={"tax-year": "2025", "subject": "demo.primary"})
    assert {new_id, closed_id} <= compute_currency(state).current_finding_ids
    assert state.findings[closed_id]["fact_id"] == f"{box4.CLOSURE}|family-horizon={horizon},tax-year=2025"
    assert state.findings[closed_id]["value"] is True
    closed_run = saved(tmp_path / "closed", log.read().acts, core_v1.PACKAGE_VERSION, "closed")
    assert amount(closed_run, "25b") == 150
    assert new_id in reachable(closed_run, "25b")

    before_dup = log.read()
    with pytest.raises(F1099KRecordingRefused):
        answer(log, [(KEYS_A, 150.0)], "upgrade")
    assert log.read().acts == before_dup.acts
    answer(log, [(KEYS_A, 151.0)], "corrected", corrected=True)
    assert amount(saved(tmp_path / "corrected", log.read().acts, core_v1.PACKAGE_VERSION, "corrected"), "25b") == 151
    assert pinned_model.read_bytes() == original_bytes

    late = record_f1099k_statement_durably(
        log, log.registry, payer_id="demo.platform.late", statement_ref="demo.late",
        box1a=880, box4=2, evidence_id="demo.f1099k-box4.late.evidence",
        payer_label="Demo marketplace", statement_label="Demo late statement",
        answers=_supported_answers(),
        answer_evidence_ids={fact: f"demo.f1099k-box4.late.{i}" for i, fact in enumerate(_supported_answers())},
        **provenance(log, "late"),
    )
    blocked(saved(tmp_path / "late", log.read().acts, core_v1.PACKAGE_VERSION, "late"), "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    close(log, "late")
    combined = saved(tmp_path / "combined", log.read().acts, core_v1.PACKAGE_VERSION, "combined")
    assert amount(combined, "25b") == 153
    assert "Demo late statement" in combined["model"]["pinLabels"].values()
    retract_f1099k_statement_durably(log, log.registry, statement_keys=late["statement_keys"], **provenance(log, "remove"))
    blocked(saved(tmp_path / "removed", log.read().acts, core_v1.PACKAGE_VERSION, "removed"), "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    close(log, "removed")
    assert amount(saved(tmp_path / "reclosed", log.read().acts, core_v1.PACKAGE_VERSION, "reclosed"), "25b") == 151


def test_zero_box4_preserves_other_form_withholding(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    acts = deepcopy(base)
    _unemployment(acts, [6000.0], authority=None)
    horizon = _transition(
        acts, (G_B4_FAMILY, "v1"), _head(acts, G_B4_FAMILY),
        "demo.f1099k-box4.other.horizon", "demo.f1099k-box4.other.amount", G_B4,
        (("payer", "demo.fw.g.payer.0"), ("statement", "demo.fw.g.stmt.0")), 600.0,
    )
    _close(acts, G_B4_CLOSURE, horizon, "demo.f1099k-box4.other.closure")
    control = journal(tmp_path / "control", _splice_many(acts, statements=[]))
    close(control, "control")
    original = saved(tmp_path / "control.run", control.read().acts, core_v1.PACKAGE_VERSION, "control")
    log = journal(tmp_path / "zero", _splice_many(acts, statements=[(0.0, None)]))
    answer(log, [(KEYS_A, 0.0)], "zero")
    close(log, "zero")
    answered = saved(tmp_path / "answered", log.read().acts, core_v1.PACKAGE_VERSION, "answered")
    assert amount(original, "25b") == amount(answered, "25b") == 600
    for number in ("25d", "33", "35a", "37"):
        assert amount(original, number) == amount(answered, number)


def test_statement_review_tracks_the_reanswered_and_corrected_box4(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = journal(tmp_path / "log", _splice_many(base, statements=[(150.0, None)]))

    def statement() -> dict[str, Any]:
        review = prepare_f1099k_statement_review(
            log, log.registry, review_id="demo.f1099k-box4.review", shown_at=AT, statement_keys=KEYS_A,
        )
        return cast(dict[str, Any], review["statement"])

    prior = statement()
    assert (prior["keys"], prior["box4"], prior["box4FindingId"]) == (KEYS_A, None, None)
    entered = answer(log, [(KEYS_A, 150.0)], "review")
    review = statement()
    assert review["keys"] == KEYS_A
    assert review["box4"] == 150.0
    assert review["box4FindingId"] == entered["finding_ids"][0]
    close(log, "review")
    corrected = answer(log, [(KEYS_A, 151.25)], "review.corrected", corrected=True)
    review = statement()
    assert review["keys"] == KEYS_A
    assert review["box4"] == 151.25
    assert review["box4FindingId"] == corrected["finding_ids"][0]
    current = compute_currency(corrected["state"]).current_finding_ids
    assert review["box4FindingId"] in current
    assert entered["finding_ids"][0] not in current


@pytest.mark.parametrize("missing_type", [
    "tax.us.2025.f1099b.no-sale-box4-present",
    "tax.us.2025.f1099int.b4.source-closure",
    "tax.us.2025.f1099div.1a.source-closure",
    "tax.us.2025.f1099r.box4.source-closure",
    "tax.us.2025.f1099g.b4.source-closure",
    "tax.us.2025.ssa1099.b6.source-closure",
])
def test_open_k_closure_keeps_the_earlier_line25b_questions(
    tmp_path: Path, base: list[dict[str, Any]], missing_type: str,
) -> None:
    acts = [act for act in base if act_finding(act).get("fact_id", "").partition("|")[0] != missing_type]
    staged = finished(acts, withhold=(missing_type,))
    run = saved(tmp_path / "both-open", tuple(staged), core_v1.PACKAGE_VERSION, "questions")
    blocked(run, "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    log = journal(tmp_path / "close-k", acts, withhold=(missing_type,))
    close(log, "close-k")
    earlier = saved(tmp_path / "one-open", log.read().acts, core_v1.PACKAGE_VERSION, "questions")
    before = {reason["sentence"] for reason in line(earlier, "25b")["reasons"]}
    after = {reason["sentence"] for reason in line(run, "25b")["reasons"]}
    assert before and before < after


@pytest.mark.parametrize("case, question", [("legacy-amount", AMOUNT_QUESTION), ("orphan", REVIEW_QUESTION)])
def test_closed_k_closure_with_a_box4_gap_keeps_the_earlier_line25b_question(
    tmp_path: Path, base: list[dict[str, Any]], case: str, question: str,
) -> None:
    no_b = [act for act in base
            if act_finding(act).get("fact_id", "").partition("|")[0] != "tax.us.2025.f1099b.no-sale-box4-present"]
    if case == "legacy-amount":
        # A legacy box 4 assertion does not answer the current amount question.
        acts = _splice_many(no_b, statements=[(150.0, None)])
    else:
        orphan = [
            act for act in _splice_many([], statements=[(150.0, None)])
            if act["kind"] == "entity-introduced" or act_finding(act).get("fact_id", "").startswith(box4.LEGACY_BOX4 + "|")
        ]
        acts = [*_splice_many(no_b, statements=[]), *orphan]
    no_box4_answer = "tax.us.2025.f1099b.no-sale-box4-present"
    log = journal(tmp_path / "log", acts, withhold=(no_box4_answer,))
    closed = close(log, case)
    assert closed["state"].findings[closed["finding_ids"][0]]["value"] is True
    run = saved(tmp_path / "closed", log.read().acts, core_v1.PACKAGE_VERSION, case)
    reasons = blocked(run, "DEPENDENCY_ABSENT", question)
    after = {reason["sentence"] for reason in line(run, "25b")["reasons"]}
    assert reasons and any("1099-B" in sentence for sentence in after)
    assert not any(sentence.startswith(CLOSURE_QUESTION) for sentence in after)


@pytest.mark.skipif(BROWSER is None, reason="headless Chromium unavailable")
@pytest.mark.parametrize("page_kind", [
    "product",
    pytest.param("harness", marks=pytest.mark.xfail(
        strict=True, raises=AssertionError,
        reason="The citation-walk example skips the explanation graph on presentation-model.v1.",
    )),
])
def test_rendered_box4_trace_names_each_colliding_statement_and_its_amount(
    tmp_path: Path, base: list[dict[str, Any]], page_kind: str,
) -> None:
    acts = _splice_many(base, statements=[(0.0, None), (0.0, None)])
    for act in acts:
        payload = act["payload"]
        if isinstance(payload, dict) and "entity" in payload:
            entity = payload["entity"]
            if entity["id"] == KEYS_A["payer"]:
                entity["label"] = "Demo Marketplace A"
            if entity["id"] == KEYS_B["payer"]:
                entity["label"] = "Demo Marketplace B"
    log = journal(tmp_path / "log", acts)
    entered = answer(log, [(KEYS_A, 150.0), (KEYS_B, 151.0)], "trace")
    close(log, "trace")
    location = tmp_path / "run"
    run = saved(location, log.read().acts, core_v1.PACKAGE_VERSION, "trace")
    assert amount(run, "25b") == 301
    model_path, = location.rglob("trace.presentation.json")
    if page_kind == "product":
        page = _render_page(ROOT, WorkspaceCapability(location), model_path).decode()
    else:
        page = (ROOT / "tools/presentation_harness/examples/pages/citation-walk.v1.html").read_text()
        page = page.replace("__FIXTURE_JSON__", json.dumps(run["model"]).replace("</", "<\\/"))
    # A block keeps the walk's names off the page's global scope (window.top).
    script = """{
    const line = document.getElementById("line-25b");
    const details = line.querySelector("details.shared-explanation");
    details.open = true;
    details.dispatchEvent(new Event("toggle"));
    const buttons = (node) => [...node.children].filter(child => child.dataset.explanationTarget);
    const top = line.querySelector("[data-explanation-node]");
    const subtotal = buttons(top).find(button => button.dataset.pinId === SUBTOTAL_ID);
    subtotal.click();
    const group = subtotal.nextElementSibling.firstElementChild;
    for (const [id, label, value] of EXPECTED) {
      const button = buttons(group).find(button => button.dataset.pinId === id);
      button.click();
      const caption = button.nextElementSibling.firstElementChild.querySelector("span");
      if (button.textContent === "Show Recorded input: " + label &&
          caption.textContent === "Recorded input: " + label + " (" + value + ")") {
        const result = document.createElement("output");
        result.dataset.confirmedFinding = id;
        document.body.appendChild(result);
      }
    }
    }"""
    assertions = [
        (entered["finding_ids"][0], "Synthetic (Demo Marketplace A)", "150"),
        (entered["finding_ids"][1], "Synthetic (Demo Marketplace B)", "151"),
    ]
    script = script.replace("SUBTOTAL_ID", json.dumps(run["findings"]["tax.us.2025.f1099k.b4-withholding-subtotal"]["id"]))
    script = script.replace("EXPECTED", json.dumps(assertions))
    assert BROWSER is not None
    path = tmp_path / f"{page_kind}.html"
    path.write_text(page.replace("</body>", f"<script>{script}</script></body>"))
    with browser_startup_slot():
        dom = subprocess.run(
            [BROWSER, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp_path / page_kind}",
             "--dump-dom", path.as_uri()], check=True, capture_output=True, text=True, timeout=40,
        ).stdout
    assert all(f'<output data-confirmed-finding="{finding_id}"></output>' in dom
               for finding_id in entered["finding_ids"]), page_kind
