"""Plain-word mappings and fallback behavior of the saved reader.

Check the reader's code dictionary directly. Only generic synthetic sections
and attachments pass through the DOM probe.
"""
from __future__ import annotations

from functools import cache
import json
import os
from pathlib import Path
import subprocess
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parents[1]
PAGE = Path(os.environ.get("PPW_PAGE", ROOT / "packages/presentation/pages/citation-walk.v1.html"))
CHECKER = ROOT / "docs/phases/engine-breadth/milestones/page-plain-words-evidence/check_page_dom.mjs"

LINE_BADGES = {
    "published_value": "Amount",
    "computed_zero": "Zero",
    "closure_backed_zero": "Confirmed none",
    "published_categorical": "Determined",
    "blocked": "No result",
    "guard_inapplicable": "Not applicable",
}
ATTACHMENT_BADGES = {
    "published": "Complete",
    "blocked": "Not ready",
    "guard_inapplicable": "Not required",
}
LINE_CODES = {
    "DEPENDENCY_ABSENT": (
        "Required information is missing.",
        "This line is waiting on missing information.",
        "Add or confirm the missing information.",
    ),
    "LAYER_CONFLICT": (
        "A saved answer disagrees with the details on record.",
        "Conflicting answers affect this line.",
        "Review the answer and its supporting details, then correct whichever is wrong.",
    ),
    "DEPENDENCY_INVALID": (
        "A rule could not use the saved information as it stands.",
        "This line could not use the saved information as it stands.",
        "Review the related answers and entries for this line.",
    ),
    "CATEGORICAL_DOMAIN_MISMATCH": (
        "A recorded answer is not one of the answers this line accepts.",
        "A recorded answer does not fit this line.",
        "Replace the answer with one this line accepts.",
    ),
    "SOURCE_SET_UNCLOSED": (
        "A set of tax forms has not been confirmed as complete.",
        "A set of forms has not been confirmed complete.",
        "Confirm whether this set of forms is complete.",
    ),
    "F1098_SCOPE_CONTRADICTION": (
        "A saved answer says there is no mortgage statement, but a mortgage statement is recorded.",
        "The mortgage statement answers disagree.",
        "Correct the no-statement answer, or remove the recorded mortgage statement.",
    ),
    "SLI_MFS_INELIGIBLE": (
        "The student-loan interest deduction is not available when the filing status is married filing separately.",
        "Married filing separately does not allow this deduction.",
        "This deduction stays unavailable while the filing status is married filing separately.",
    ),
    "SLI_SCHEDULE1_PART_II_OUT_OF_SCOPE": (
        "Another Schedule 1, part II adjustment is recorded, and this calculation does not include it, so the student-loan deduction is not worked out.",
        "Another Schedule 1, part II adjustment is recorded.",
        "Review your answers about other Schedule 1, part II adjustments.",
    ),
    "SLI_UNIVERSAL_COMPONENT_VIOLATION": (
        "A condition the student-loan interest deduction requires on every return is not met.",
        "A required student-loan condition is not met.",
        "Review the student-loan conditions that apply to every return.",
    ),
    "ACCRUED_EXCEEDS_ASSOCIATED_REPORT": (
        "The accrued interest claimed is more than the associated report shows.",
        "Accrued interest is more than the associated report.",
        "Correct the accrued interest or the report it is tied to.",
    ),
    "AGGREGATE_ACCRUED_EXCEEDS_REPORT": (
        "The accrued interest claimed across the reports is more than the report shows.",
        "Combined accrued interest is more than the report.",
        "Correct the accrued amounts so they do not exceed the report.",
    ),
    "NOMINEE_ALLOCATIONS_EXCEED_REPORT": (
        "Nominee amounts add up to more than the report shows.",
        "Nominee amounts exceed the report.",
        "Correct the nominee amounts so they do not exceed the report.",
    ),
    "SUPPORTABILITY_NOT_ESTABLISHED": (
        "The records do not yet show that this adjustment is supported.",
        "Support for this adjustment is not established.",
        "Add the records that show this adjustment is supported.",
    ),
    "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES": (
        "You entered an itemized-deduction total and also recorded gambling losses. This line needs one itemized figure, so it cannot use both.",
        "A typed-in itemized total and gambling losses are both recorded.",
        "Remove the typed itemized total and keep the gambling losses, or remove the gambling losses and keep the typed total.",
    ),
    "FAMILY_VALIDATION_BLOCKED": (
        "A sale you recorded did not pass one of the checks this line makes on its entries.",
        "A recorded sale needs a correction.",
        "Check the sale's recorded amounts, dates, wash-sale entries, and category against the broker statement, and correct what differs.",
    ),
    "LOOKUP_MISS": (
        "This line's table or limit has no row for the key it was given.",
        "This line's table or limit has no row for its key.",
        "Correct that key only when it is one you entered.",
    ),
    "EXCLUSIVE_PRESENCE_CONFLICT": (
        "Two records that cannot both apply are present.",
        "Conflicting records are both present.",
        "Keep only one of the conflicting records.",
    ),
}
ATTACHMENT_CODES = {
    "DEPENDENCY_ABSENT": (
        "Required information is missing.",
        "This attachment is waiting on missing information.",
        "Add the missing information this attachment requires.",
    ),
    "LAYER_CONFLICT": (
        "A saved answer disagrees with the details on record.",
        "Conflicting answers affect this attachment.",
        "Review the answer and its supporting details, then correct whichever is wrong.",
    ),
    "DEPENDENCY_INVALID": (
        "A rule could not use the saved information as it stands.",
        "This attachment could not use the saved information as it stands.",
        "Review the related answers and entries for this attachment.",
    ),
    "COMPLETENESS_VALUE_VIOLATION": (
        "A required confirmation answer does not match what this form needs.",
        "A required answer does not match what this form needs.",
        "Change the answer to the one this form requires.",
    ),
    "ITEMIZATION_TIE_OUT_VIOLATION": (
        "Itemized entries do not match the total.",
        "The itemized entries do not match the total.",
        "Correct the entries or the total so they match.",
    ),
    "EXCLUSIVE_PRESENCE_CONFLICT": (
        "Two records that cannot both apply are present.",
        "Conflicting records are both present.",
        "Keep only one of the conflicting records.",
    ),
}


def _field(line: str, dispositions: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": f"Synthetic line {line}",
        "line": line,
        "dispositions": dispositions,
        "citation": {"id": "demo.citation.line", "version": "v1"},
    }


def _section(section_id: str, disposition: str, **resolved_extra: object) -> dict[str, Any]:
    instruction_key = "published_value" if disposition == "published_categorical" else disposition
    instruction: dict[str, object] = {"explain": "Saved explanation for this line."}
    if disposition == "published_categorical":
        instruction["render"] = "checked"
    elif disposition in {"published_value", "computed_zero", "closure_backed_zero"}:
        instruction["render"] = "{value}"
    else:
        instruction["render"] = ""
        instruction["codes"] = list(LINE_CODES)
    resolved: dict[str, object] = {"disposition": disposition}
    resolved.update(resolved_extra)
    return {
        "id": section_id,
        "field": _field("11", {instruction_key: instruction}),
        "resolved": resolved,
        "citationSites": [],
    }


def _model(sections: list[dict[str, Any]], attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    model: dict[str, Any] = {
        "schema": "presentation-model.flat",
        "runId": "demo.run.ppw-render",
        "pinLabels": {},
        "questionGroups": [],
        "sections": sections,
        "attachments": attachments or [],
        "citationGroups": [],
        "diagnostics": [],
    }
    return model


def _render(model: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"key": "case", "model": model}) + "\n"
    env = os.environ.copy()
    env["PPW_CHECK_DETAIL"] = "1"
    proc = subprocess.run(
        ["node", str(CHECKER), str(PAGE)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
        env=env,
    )
    return dict(json.loads(proc.stdout)["case"])


@cache
def _reader_labels() -> dict[str, Any]:
    """Call the reader's own label lookups without drawing any return."""
    source = PAGE.read_text(encoding="utf-8")
    codes = source[source.index("const BLOCKED_CODE_COPY"):source.index("function uniqueTexts")]
    start = source.index("const linkDispositionLabels")
    links = source[start:source.index("const root =", start)]
    probe = """
    function copy(surface) {
      return Object.fromEntries(Object.keys(BLOCKED_CODE_COPY)
        .filter(code => BLOCKED_CODE_COPY[code][surface + "Heading"])
        .map(code => {
          const {sentence, heading, remedy} = blockedCopyFor(code, surface);
          return [code, [sentence, heading, remedy]];
        }));
    }
    let refused;
    try { linkDispositionLabel("surprise-token"); } catch (error) { refused = error.message; }
    process.stdout.write(JSON.stringify({
      line: copy("line"), attachment: copy("attachment"),
      affirmed: linkDispositionLabel("affirmed"), refused,
    }));
    """
    proc = subprocess.run(
        ["node", "-e", "class SectionError extends Error {}\n" + codes + links + probe],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return dict(json.loads(proc.stdout))


def test_page_copy_covers_every_mapped_code() -> None:
    assert set(_reader_labels()["line"]) == set(LINE_CODES)
    assert set(_reader_labels()["attachment"]) == set(ATTACHMENT_CODES)


@pytest.mark.parametrize("disposition", list(LINE_BADGES))
def test_line_badge_is_plain_words(disposition: str) -> None:
    extra: dict[str, object] = {}
    if disposition in {"published_value", "computed_zero", "closure_backed_zero"}:
        extra["value"] = 0 if disposition != "published_value" else 42000
    if disposition == "blocked":
        extra["activeCodes"] = ["DEPENDENCY_ABSENT"]
    report = _render(_model([_section(f"line-{disposition}", disposition, **extra)]))
    assert report["section_errors"] == 0
    assert report["total_first_read_leaks"] == 0
    assert LINE_BADGES[disposition] in report["badge_texts"]
    assert disposition.replace("_", " ") not in report["first_read_text"]
    assert disposition not in report["badge_texts"]


@pytest.mark.parametrize("code", list(LINE_CODES))
def test_blocked_line_words_come_from_the_code(code: str) -> None:
    assert tuple(_reader_labels()["line"][code]) == LINE_CODES[code]


def test_unmapped_line_code_fails_closed() -> None:
    report = _render(_model([
        _section("line-blocked", "blocked", activeCodes=["NOT_A_REAL_CODE"]),
    ]))
    assert report["section_errors"] == 1
    assert report["reason_codes"] == ["unmapped-blocked-code"]
    assert "NOT_A_REAL_CODE" not in report["first_read_text"]
    assert "This section reported a reason code this page does not recognize." in report["first_read_text"]


@pytest.mark.parametrize("disposition", list(ATTACHMENT_BADGES))
def test_attachment_badge_is_plain_words(disposition: str) -> None:
    resolved: dict[str, object] = {"disposition": disposition}
    if disposition == "blocked":
        resolved["activeCodes"] = ["DEPENDENCY_ABSENT"]
    report = _render(_model([], attachments=[{
        "id": "demo.attachment.one",
        "title": "Synthetic attachment",
        "resolved": resolved,
    }]))
    assert report["section_errors"] == 0
    assert report["total_first_read_leaks"] == 0
    assert ATTACHMENT_BADGES[disposition] in report["badge_texts"]


@pytest.mark.parametrize("code", list(ATTACHMENT_CODES))
def test_blocked_attachment_words_come_from_the_code(code: str) -> None:
    assert tuple(_reader_labels()["attachment"][code]) == ATTACHMENT_CODES[code]


def test_unmapped_attachment_code_fails_closed() -> None:
    report = _render(_model([], attachments=[{
        "id": "demo.attachment.one",
        "title": "Synthetic attachment",
        "resolved": {"disposition": "blocked", "activeCodes": ["NOT_A_REAL_CODE"]},
    }]))
    assert report["section_errors"] == 1
    assert report["reason_codes"] == ["unrecognized-attachment-code"]
    assert "NOT_A_REAL_CODE" not in report["first_read_text"]


def _waiting_attachment(reasons: list[object]) -> dict[str, Any]:
    return _render(_model([], attachments=[{
        "id": "demo.attachment.one", "title": "Synthetic attachment",
        "resolved": {"disposition": "blocked", "activeCodes": ["DEPENDENCY_ABSENT"], "reasons": reasons},
    }]))


def test_blocked_attachment_shows_its_questions_as_text() -> None:
    report = _waiting_attachment([{"sentence": "Do you have a demo account <b>abroad</b>?"}])
    assert report["section_errors"] == 0
    assert "Do you have a demo account <b>abroad</b>?" in report["first_read_text"]


def test_unreadable_attachment_reason_fails_closed() -> None:
    report = _waiting_attachment([{"sentence": ""}])
    assert report["section_errors"] == 1
    assert report["reason_codes"] == ["unrecognized-attachment-reason"]


def test_known_mortgage_link_disposition_stays_plain() -> None:
    assert _reader_labels()["affirmed"] == "Confirmed"


def test_unknown_mortgage_link_disposition_fails_closed() -> None:
    assert _reader_labels()["refused"] == "unrecognized-mortgage-link"


def test_first_read_rejects_a_raw_id() -> None:
    report = _render(_model([
        _section("line-published", "published_value", value=42000),
    ]))
    assert report["total_first_read_leaks"] == 0
    assert report["section_errors"] == 0
    assert "demo.citation.line" not in report["first_read_text"]
