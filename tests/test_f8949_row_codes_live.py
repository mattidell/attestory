"""Form 8949 column (f) on a live mixed return and its saved citation walk.

Each Form 8949 row shows its own code letters (B, W, BW or none) beside its
amounts and cites its own sale, and each part prints the subtotal of its
rows. The run is the row-codes census return on the current core (v1). The
projector refuses an attachment whose rows were deleted, duplicated,
reordered or given a forged finding id. The v118/v119 comparisons that
introduced the codes are history and were retired in Stage 2A-3.
"""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from functools import cache
import html
import json
from pathlib import Path
import re
import subprocess
from typing import Any, cast
from unittest.mock import patch

import pytest

from packages.derivation import live
from packages.derivation.live_session import PresentationSessionError, _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import (
    PresentationModelError,
    build_presentation_model,
    validate_presentation_model,
)
from packages.derivation.runner import Publication, _content_id, _sorted_pins, derived_finding_id
from tests import core_v1, evidence_loader
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tests.test_sli_line21_explanation_page import BROWSER

EVIDENCE = Path(__file__).resolve().parents[1] / (
    "docs/phases/engine-breadth/milestones/f8949-row-codes-evidence"
)

pytestmark = pytest.mark.live

# Per sale tag: (column f code, column g adjustment) as printed.
EXPECTED_CODES = {
    "a.b": ("B", "-200"), "a.w": ("W", "100"),
    "a.bw": ("BW", "-150"), "a.bw-zero-net": ("BW", "0"),
    "b.w": ("W", "100"), "b.none": ("", ""),
    "c.w": ("W", "100"), "d.b": ("B", "-200"), "d.w": ("W", "100"),
    "d.bw": ("BW", "-150"), "e.w": ("W", "100"), "f.w": ("W", "100"),
}
# Hand subtotals per part: (box, code B part, column) -> amount. Every sale is
# 1000 proceeds and 2000 basis, except b.w at 1200 proceeds; column (g) adds
# the adjustments above.
SUBTOTALS = {
    **{(box, False, "d"): 1000 for box in "ACDEF"}, ("B", False, "d"): 2200,
    **{(box, False, "e"): 2000 for box in "ACDEF"}, ("B", False, "e"): 4000,
    **{(box, False, "g"): 100 for box in "ABCDEF"},
    ("A", True, "d"): 3000, ("A", True, "e"): 6000, ("A", True, "g"): -350,
    ("D", True, "d"): 2000, ("D", True, "e"): 4000, ("D", True, "g"): -350,
}
HEADING = re.compile(r"Part I{1,2} box ([A-F]) column \(([deg])\)(, code B)?: ")


@cache
def _run_and_build_inputs() -> tuple[tuple[dict[str, Any], Any, bytes, bytes], dict[str, Any]]:
    """The census run, with the inputs the coordinator handed the projector."""
    census = evidence_loader.load(EVIDENCE / "census.py", "census")
    seen: dict[str, Any] = {}

    def observe(**kwargs: Any) -> Any:
        seen.update(deepcopy(kwargs))
        return build_presentation_model(**kwargs)

    with patch.object(live, "build_presentation_model", observe):
        result = census.synthetic_run(core_v1.PACKAGE_VERSION, distinguish_box_b=True)
    return cast(tuple[dict[str, Any], Any, bytes, bytes], result), seen


@pytest.fixture(scope="module")
def run() -> tuple[dict[str, Any], Any, bytes, bytes]:
    return _run_and_build_inputs()[0]


@pytest.fixture(scope="module")
def build_inputs() -> dict[str, Any]:
    return _run_and_build_inputs()[1]


def _tag(subject: str) -> str:
    sale_id, = (coordinate.split("=", 1)[1] for coordinate in subject.split("|", 1)[1].split(",")
                if coordinate.startswith(("sale=", "transaction=")))
    return sale_id.rsplit(".", 1)[0].split("rowcodes.", 1)[1]


def _rows(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        row["subject"]: row
        for group in model["citationGroups"] for part in group["parts"]
        for row in part.get("saleRows", [])
    }


def test_each_row_carries_its_own_code_and_the_return_publishes(
    run: tuple[Any, ...], build_inputs: dict[str, Any],
) -> None:
    saved = run[0]
    rows = _rows(saved["model"])
    assert len(rows) == 12
    assert {
        _tag(subject): (row["columnF"], row["columnD"], row["columnE"], row["columnG"] or "")
        for subject, row in rows.items()
    } == {
        tag: (code, "1200" if tag == "b.w" else "1000", "2000", adjustment)
        for tag, (code, adjustment) in EXPECTED_CODES.items()
    }
    # Every published Form 8949 part: its rows add up to its subtotal, and the
    # saved model prints that subtotal.
    attachment = _attachment(build_inputs["publications"])
    parts = attachment.finding["value"]["itemizations"]
    assert len(parts) == 24
    for part in parts:
        row_set, = part["row_sets"]
        total = sum((Decimal(row["value"]) for row in row_set["rows"]), Decimal(0))
        assert total == Decimal(row_set["row_sum"]) == Decimal(row_set["subtotal"]["value"]) == Decimal(
            part["part_sum"]), part["part_id"]
    group, = (group for group in saved["model"]["citationGroups"]
              if group["id"] == "tax.us.2025.rule.attachment.f8949")
    printed = sorted(part["tieOutText"] for part in group["parts"] if part.get("tieOutText"))
    assert printed == sorted(f"Reported subtotal: {part['part_sum']}" for part in parts)
    net_zero, = (finding for finding in saved["findings"].values()
                 if ".derived-adjustment|" in finding["symbol"] and "rowcodes.a.bw-zero-net" in finding["symbol"])
    assert float(net_zero["value"]) == 0
    published_forms = {
        section["field"]["form"]["form_id"]
        for section in saved["model"]["sections"]
        if section["resolved"].get("value") is not None
    }
    assert {"1040", "1040-SCH-D"} <= published_forms


def test_part_subtotals_on_the_saved_model_are_the_hand_values(run: tuple[Any, ...]) -> None:
    group, = (group for group in run[0]["model"]["citationGroups"]
              if group["id"] == "tax.us.2025.rule.attachment.f8949")
    printed: dict[tuple[str, bool, str], str] = {}
    for part in group["parts"]:
        match = HEADING.match(part["heading"])
        assert match is not None, part["heading"]
        box, column, code_b = match.groups()
        key = (box, code_b is not None, column)
        assert key not in printed, key
        printed[key] = part["tieOutText"]
        # The column (d) part carries the rows; their columns add to the
        # subtotals of the part's (d), (e) and (g) siblings.
        if part.get("saleRows"):
            assert column == "d"
            for letter in "deg":
                total = sum(Decimal(row["column" + letter.upper()] or 0) for row in part["saleRows"])
                assert total == SUBTOTALS[(box, code_b is not None, letter)], (key, letter)
    assert printed == {key: f"Reported subtotal: {amount}" for key, amount in SUBTOTALS.items()}


@pytest.mark.skipif(BROWSER is None, reason="headless Chromium unavailable")
def test_page_shows_description_amounts_and_code_per_subject(run: tuple[Any, ...], tmp_path: Path) -> None:
    saved, _, _, page = run
    render_path = tmp_path / "demo-row-codes.html"
    render_path.write_bytes(page)
    assert BROWSER is not None
    with browser_startup_slot():
        dom = subprocess.run(
            [BROWSER, "--headless", "--disable-gpu", "--no-sandbox",
             f"--user-data-dir={tmp_path / 'chrome'}", "--dump-dom", render_path.as_uri()],
            check=True, capture_output=True, text=True, timeout=60,
        ).stdout
    assert 'class="section-error"' not in dom
    drawn = re.findall(r'<tr data-sale-subject="([^"]+)">(.*?)</tr>', dom, re.S)
    assert len(drawn) == 12
    rows = _rows(saved["model"])
    assert {html.unescape(subject) for subject, _ in drawn} == rows.keys()
    descriptions = {}
    cases = {}
    for encoded_subject, cells in drawn:
        subject = html.unescape(encoded_subject)
        tag = _tag(subject)
        row = rows[subject]
        assert '<td data-column="a">' in cells
        label, = re.findall(r'<span class="citation-label">([^<]*)</span>', cells)
        description = html.unescape(label)
        assert description == row["description"] == saved["model"]["pinLabels"][row["citation"]["pinId"]]
        descriptions[tag] = description
        shown = dict(re.findall(r'<td data-column="([defg])">([^<]*)</td>', cells))
        assert shown["d"] == ("1200" if tag == "b.w" else "1000")
        assert shown["e"] == "2000"
        cases[tag] = (shown["f"], shown["g"])
    assert cases == EXPECTED_CODES
    assert descriptions["b.none"] == descriptions["b.w"]


@pytest.mark.parametrize("invalid", ["code", "citation", "subject"])
def test_row_payload_requires_valid_codes_and_unique_cited_subjects(
    run: tuple[Any, ...], invalid: str,
) -> None:
    model = deepcopy(run[0]["model"])
    part = next(part for group in model["citationGroups"] for part in group["parts"]
                if len(part.get("saleRows", [])) > 1)
    first, second = part["saleRows"][:2]
    if invalid == "code":
        first["columnF"] = "WB"
    elif invalid == "citation":
        first["citation"] = {**first["citation"], "pinId": "demo.unknown"}
    else:
        second["subject"] = first["subject"]
    with pytest.raises(PresentationModelError, match=r"\.saleRows\["):
        validate_presentation_model(model)


def test_saved_boundary_refuses_swapped_box_b_citations_codes_and_amounts(
    run: tuple[Any, ...], tmp_path: Path,
) -> None:
    path = tmp_path / "demo-row-codes.json"
    for field in ("citation", "columnF", "columnD", "columnG"):
        model = deepcopy(run[0]["model"])
        first, second = next(
            part["saleRows"] for group in model["citationGroups"] for part in group["parts"]
            if len(part.get("saleRows", [])) == 2 and part["saleRows"][0]["box"] == "B"
        )
        assert first[field] != second[field]
        first[field], second[field] = second[field], first[field]
        with pytest.raises(PresentationModelError, match=r"\.saleRows\[.*pinned sale"):
            validate_presentation_model(model)
        path.write_text(json.dumps(model), encoding="utf-8")
        with pytest.raises(PresentationSessionError, match="presentation-model-unavailable"):
            _render_page(EVIDENCE.parents[4], WorkspaceCapability(tmp_path), path)


@pytest.mark.parametrize(
    "edit", ["remove-root-and-rows", "remove-row", "swap-rows-and-citations", "swap-heading", "swap-subtotal"],
)
def test_saved_boundary_refuses_incomplete_or_misfiled_parts(
    run: tuple[Any, ...], tmp_path: Path, edit: str,
) -> None:
    model = deepcopy(run[0]["model"])
    group = next(group for group in model["citationGroups"]
                 if group["id"] == "tax.us.2025.rule.attachment.f8949")
    graph = model["explanationGraph"]
    root = next(root for root in graph["roots"]
                if graph["nodes"][root["target"]]["symbol"] == "tax.us.2025.form8949.disposition")
    box_b, box_c = (
        next(part for part in group["parts"] if part.get("saleRows") and part["saleRows"][0]["box"] == box)
        for box in ("B", "C")
    )

    if edit == "remove-root-and-rows":
        graph["roots"].remove(root)
        graph["nodes"].pop(root["target"])
        for part in group["parts"]:
            part.pop("saleRows", None)
    elif edit == "remove-row":
        removed = box_b["saleRows"].pop()
        box_b["citationSites"].remove(removed["citation"])
        # Remove the corresponding evidence row as well. The original
        # publication ID still attests to the complete itemization.
        attachment = graph["nodes"][root["target"]]
        item = next(item for item in attachment["value"]["itemizations"] if item["part_id"] == "box-b-proceeds")
        item["row_sets"][0]["rows"] = [
            row for row in item["row_sets"][0]["rows"]
            if any(node["id"] == row["finding_id"] and not node["symbol"].endswith("|" + removed["subject"])
                   for node in graph["nodes"].values())
        ]
    else:
        fields = {
            "swap-rows-and-citations": ("saleRows", "citationSites"),
            "swap-heading": ("heading",),
            "swap-subtotal": ("tieOutText",),
        }[edit]
        for field in fields:
            assert box_b[field] != box_c[field]
            box_b[field], box_c[field] = box_c[field], box_b[field]

    path = tmp_path / "demo-row-codes.json"
    path.write_text(json.dumps(model), encoding="utf-8")
    with pytest.raises(PresentationSessionError, match="presentation-model-unavailable"):
        _render_page(EVIDENCE.parents[4], WorkspaceCapability(tmp_path), path)


# Projector refusals on the derived Form 8949 rows (ADR 0092 Decision 3). Each
# control edits the attachment publication the coordinator handed the
# projector, re-derives its finding id and act so only the rows are wrong,
# and rebuilds the presentation.
ATTACHMENT = "tax.us.2025.form8949.disposition"


def _attachment(publications: list[Publication]) -> Publication:
    return next(p for p in publications if p.finding["symbol"] == ATTACHMENT
                and isinstance(p.finding["value"], dict) and "itemizations" in p.finding["value"])


def _rehash(publication: Publication, disposition: dict[str, Any], finding_id: str | None = None) -> str:
    finding = publication.finding
    finding["id"] = finding_id if finding_id is not None else derived_finding_id(finding)
    publication.act["finding"] = finding
    disposition.update(finding_id=finding["id"], act_id=_content_id("act:publication:", publication.act))
    return str(finding["id"])


def _replace_pin(pins: list[dict[str, Any]], old: str, new: str) -> None:
    for pin in pins:
        if pin["id"] == old:
            pin["id"] = new
    pins[:] = _sorted_pins(pins)


def _forge_first_row(poisoned: dict[str, Any], attachment: Publication, rows: list[dict[str, Any]]) -> None:
    """Point the first row at a re-hashed amount finding the run never published."""
    ledger = {row["finding_id"]: row for row in poisoned["dispositions"] if "finding_id" in row}
    amount_id = rows[0]["finding_id"]
    amount = next(p for p in poisoned["publications"] if p.finding["id"] == amount_id)
    forged = derived_finding_id({**amount.finding, "value": "999"})
    _rehash(amount, ledger[amount_id], finding_id=forged)
    for subtotal in poisoned["publications"]:
        if subtotal is attachment or not any(pin["id"] == amount_id for pin in subtotal.finding.get("pins", [])):
            continue
        old = subtotal.finding["id"]
        _replace_pin(subtotal.finding["pins"], amount_id, forged)
        _replace_pin(ledger[old]["pins"], amount_id, forged)
        _replace_pin(attachment.finding["pins"], old, _rehash(subtotal, ledger[old]))
    _replace_pin(attachment.finding["pins"], amount_id, forged)
    rows[0]["finding_id"] = forged


@pytest.mark.parametrize(("mode", "message"), [
    ("deleted", "ordered subtotal coverage"),
    ("duplicated", "ordered subtotal coverage"),
    ("reordered", "ordered subtotal coverage"),
    ("forged-row-id", "unrecorded finding|disagrees with its publication"),
])
def test_projector_refuses_deleted_duplicated_reordered_and_forged_rows(
    build_inputs: dict[str, Any], mode: str, message: str,
) -> None:
    build_presentation_model(**build_inputs)
    poisoned = {**build_inputs, "publications": deepcopy(build_inputs["publications"]),
                "dispositions": deepcopy(build_inputs["dispositions"])}
    attachment = _attachment(poisoned["publications"])
    keep = attachment.finding["id"]
    part = next(item for item in attachment.finding["value"]["itemizations"]
                if len(item["row_sets"][0]["rows"]) > 1)
    rows = part["row_sets"][0]["rows"]
    if mode == "deleted":
        rows.pop()
    elif mode == "duplicated":
        rows.append(deepcopy(rows[0]))
    elif mode == "reordered":
        rows.reverse()
    else:
        _forge_first_row(poisoned, attachment, rows)
    disposition = next(row for row in poisoned["dispositions"] if row.get("finding_id") == keep)
    disposition["pins"] = attachment.finding["pins"]
    _rehash(attachment, disposition)
    with pytest.raises(PresentationModelError, match=message):
        build_presentation_model(**poisoned)
