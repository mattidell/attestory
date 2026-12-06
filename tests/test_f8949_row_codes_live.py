"""Form 8949 column (f) on a live mixed return and its saved citation walk.

Each Form 8949 row shows its own code letters (B, W, BW or none) beside its
amounts and cites its own sale. The run is the row-codes census return on
the current core (v1). The v118/v119 comparisons that introduced the codes
are history and were retired in Stage 2A-3.
"""

from __future__ import annotations

from copy import deepcopy
import html
import json
from pathlib import Path
import re
import subprocess
from typing import Any, cast

import pytest

from packages.derivation.live_session import PresentationSessionError, _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import PresentationModelError, validate_presentation_model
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


@pytest.fixture(scope="module")
def run() -> tuple[dict[str, Any], Any, bytes, bytes]:
    census = evidence_loader.load(EVIDENCE / "census.py", "census")
    return cast(tuple[dict[str, Any], Any, bytes, bytes],
                census.synthetic_run(core_v1.PACKAGE_VERSION, distinguish_box_b=True))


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


def test_each_row_carries_its_own_code_and_the_return_publishes(run: tuple[Any, ...]) -> None:
    saved = run[0]
    rows = _rows(saved["model"])
    assert len(rows) == 12
    assert {_tag(subject): row["columnF"] for subject, row in rows.items()} == {
        tag: code for tag, (code, _) in EXPECTED_CODES.items()
    }
    net_zero, = (finding for finding in saved["findings"].values()
                 if ".derived-adjustment|" in finding["symbol"] and "rowcodes.a.bw-zero-net" in finding["symbol"])
    assert float(net_zero["value"]) == 0
    published_forms = {
        section["field"]["form"]["form_id"]
        for section in saved["model"]["sections"]
        if section["resolved"].get("value") is not None
    }
    assert {"1040", "1040-SCH-D"} <= published_forms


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
