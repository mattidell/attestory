"""Live controls for the two blocked codes the P0 census saw on synthetic returns.

Line 12e with a typed itemized total and gambling losses, and a wash sale
saved on a gain, go through live_coordinate_run on the current core (v1; the
census ran on core v117). The closing record keeps
the code (derivation-record.v1 since the squash; it was v11). The page says what is wrong for
line 12e. The wash-sale line keeps the family sentences it already had.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.records import RECORD_SCHEMA, RECORD_STREAM_FILENAME
from tests import evidence_loader
from tests import test_w2g_gambling as w2g
from tests.helpers import current_core_returns as ccr
from tools import recorded_replay as rr

ROOT = Path(__file__).resolve().parents[1]
CENSUS = ROOT / "docs/phases/engine-breadth/milestones/block-code-kept-evidence/census.py"
PAGE = ROOT / "packages/presentation/pages/citation-walk.v1.html"
CHECKER = ROOT / "docs/phases/engine-breadth/milestones/page-plain-words-evidence/check_page_dom.mjs"
LINE_12E = "tax.us.2025.form1040.line-12e"
ITEMIZED = "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES"
FAMILY = "FAMILY_VALIDATION_BLOCKED"
ITEMIZED_SENTENCE = (
    "You entered an itemized-deduction total and also recorded gambling losses. "
    "This line needs one itemized figure, so it cannot use both."
)
ITEMIZED_HEADING = "A typed-in itemized total and gambling losses are both recorded."
ITEMIZED_REMEDY = (
    "Remove the typed itemized total and keep the gambling losses, "
    "or remove the gambling losses and keep the typed total."
)
ITEMIZED_WAITING = (
    "Line 12e has no value yet. It is waiting for your standard deduction "
    "and your itemized deductions."
)
GENERIC = "A rule could not use the saved information as it stands."


def _cases() -> tuple[Any, dict[str, list[dict[str, Any]]]]:
    census = evidence_loader.load(CENSUS, "bck_track1_census")
    core = rr.resolve_core("v1")
    built = {
        "base-return": census._v117_ready(list(ccr.base_return())),
        "itemized-total-with-gambling-losses": census._v117_ready(ccr.add_itemized_assertion(
            ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0]),
            20000.0,
        )),
        "gambling-losses-no-itemized-assertion": census._v117_ready(
            ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0])
        ),
        "itemized-assertion-no-losses": census._v117_ready(
            ccr.add_itemized_assertion(w2g._w2g_return([(6000.0, 1440.0)]), 20000.0)
        ),
        "family-validation-code-w-on-gain": census._sale_case(core, "w", "st", "CODE_W_ON_GAIN"),
        "family-validation-valid-loss-control": census._sale_case(core, "w", "st", "valid_loss"),
    }
    return core, built


def _run(core: Any, name: str, acts: list[dict[str, Any]]) -> dict[str, Any]:
    harness = rr._get_harness()
    with harness.loader_entries(core):
        finished = harness._handover(
            harness._finish(
                acts,
                package_path=core.package_path,
                package_version=core.version,
                release_path=core.release_path,
                release_version=core.release_version,
                note=name,
            ),
            surface=core.surface(),
            reconfirm=True,
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "L"
            outcome = live_coordinate_run(
                WorkspaceCapability(root),
                repo_root=ROOT,
                authoritative_acts=finished,
                workspace_revision=len(finished),
                run_scope={"jurisdiction": "us", "year": harness.YEAR},
                scope_user=ccr.USER,
                request={"schema": "run-request.v1"},
                run_id=f"demo.bck.track1.{name}",
                governance_pins=[],
                surface=core.surface(),
                output_name="out.json",
            )
            assert outcome.refusal is None, (name, outcome.refusal)
            assert outcome.presentation_path is not None and outcome.output_path is not None
            stream = (root / "records" / RECORD_STREAM_FILENAME).read_text(encoding="utf-8")
            return {
                "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
                "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
                "records": [json.loads(line) for line in stream.splitlines() if line],
            }


def _blocked(report: dict[str, Any], code: str) -> list[dict[str, Any]]:
    return [
        row for row in report["dispositions"]
        if row.get("disposition") == "blocked" and row.get("code") == code
    ]


def _closing(records: list[dict[str, Any]]) -> dict[str, Any]:
    closings = [row for row in records if row.get("phase") != "started"]
    assert len(closings) == 1
    return closings[0]


def _closing_codes(records: list[dict[str, Any]]) -> set[str]:
    return {str(row.get("code")) for row in _closing(records).get("dispositions", [])}


def _render(model: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"key": "case", "model": model}) + "\n"
    env = os.environ.copy()
    env["PPW_CHECK_DETAIL"] = "1"
    env.pop("FORCE_COLOR", None)
    env.pop("NO_COLOR", None)
    proc = subprocess.run(
        ["node", str(CHECKER), str(PAGE)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=60,
        check=True,
        env=env,
    )
    return dict(json.loads(proc.stdout)["case"])


def _one_section(model: dict[str, Any], section: dict[str, Any]) -> dict[str, Any]:
    refs = section["resolved"].get("questionRefs") or []
    group_ids = {ref["groupId"] for ref in refs}
    slim = dict(model)
    slim["sections"] = [section]
    slim["attachments"] = []
    slim["citationGroups"] = []
    slim["diagnostics"] = []
    slim["questionGroups"] = [group for group in model.get("questionGroups", []) if group["id"] in group_ids]
    return slim


def test_line_12e_records_and_shows_the_itemized_gambling_code() -> None:
    core, cases = _cases()
    observed = _run(core, "itemized-total-with-gambling-losses", cases["itemized-total-with-gambling-losses"])
    rows = _blocked(observed["report"], ITEMIZED)
    assert rows, observed["report"]["dispositions"]
    assert _closing(observed["records"])["schema"] == RECORD_SCHEMA
    assert ITEMIZED in _closing_codes(observed["records"])
    assert all(row["schema"] == "derivation-record.v1" for row in observed["records"] if row["phase"] == "started")
    section = next(s for s in observed["model"]["sections"] if s["field"]["id"] == LINE_12E)
    assert ITEMIZED in section["resolved"]["activeCodes"]
    report = _render(_one_section(observed["model"], section))
    assert report["section_errors"] == 0, report
    text = report["first_read_text"]
    assert ITEMIZED_SENTENCE in text
    assert ITEMIZED_HEADING in text
    assert ITEMIZED_REMEDY in text
    assert GENERIC not in text
    assert ITEMIZED not in text
    assert ITEMIZED_WAITING not in text


def test_the_itemized_and_gambling_controls_do_not_record_that_code() -> None:
    core, cases = _cases()
    for name in ("base-return", "gambling-losses-no-itemized-assertion", "itemized-assertion-no-losses"):
        observed = _run(core, name, cases[name])
        assert _blocked(observed["report"], ITEMIZED) == [], name
        assert ITEMIZED not in _closing_codes(observed["records"]), name


def test_wash_on_gain_records_family_validation_and_keeps_the_constraint_names() -> None:
    core, cases = _cases()
    observed = _run(core, "family-validation-code-w-on-gain", cases["family-validation-code-w-on-gain"])
    rows = _blocked(observed["report"], FAMILY)
    assert rows
    missing = {name for row in rows for name in row.get("missing", [])}
    assert "CODE_W_ON_GAIN" in missing
    assert "ADJUSTMENT_EXCEEDS_LOSS" in missing
    assert _closing(observed["records"])["schema"] == RECORD_SCHEMA
    assert FAMILY in _closing_codes(observed["records"])
    # No form field binds the synthesized family-validation rule, so the
    # page keeps the constraint sentences on the lines that wait on that
    # sale. The new code stays on the record.
    carried = [
        section for section in observed["model"]["sections"]
        if FAMILY in (section["resolved"].get("activeCodes") or [])
    ]
    assert carried == []
    waiting = [
        section for section in observed["model"]["sections"]
        if any("wash-sale loss" in str(reason.get("sentence")) for reason in section["resolved"].get("reasons") or [])
    ]
    assert waiting
    report = _render(_one_section(observed["model"], waiting[0]))
    assert report["section_errors"] == 0, report
    text = report["first_read_text"]
    assert "wash-sale loss" in text
    assert FAMILY not in text
    control = _run(core, "family-validation-valid-loss-control", cases["family-validation-valid-loss-control"])
    assert _blocked(control["report"], FAMILY) == []
