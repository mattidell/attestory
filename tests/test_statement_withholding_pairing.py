"""Statement identity and line 25 withholding on the current core."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.findings import FindingModelError
from tests import core_v1, evidence_loader
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover
from tests.test_form_1099_withholding import YEAR
from tests.test_refund_or_amount_owed_track1 import _finish

ROOT = Path(__file__).resolve().parents[1]
PROBE_PATH = (
    ROOT
    / "docs"
    / "phases"
    / "engine-breadth"
    / "milestones"
    / "statement-withholding-pairing-evidence"
    / "probe.py"
)
ORACLE_PATH = PROBE_PATH.with_name("probe-output.json")
P = "tax.us.2025."

WITHHOLDING = {
    "int": P + "f1099int.box4-withholding",
    "div": P + "f1099div.box4-withholding",
    "ira": P + "f1099r.ira-box4-withholding",
    "g": P + "f1099g.box4-withholding",
    "ssa": P + "ssa1099.box6-voluntary-withholding",
    "w2": P + "w2.box2-withholding",
    "cross": P + "f1099div.box4-withholding",
}
QUESTIONS = {
    P + "f1099int.box4-withholding": (
        "Enter the federal income tax withheld in box 4 of each Form 1099-INT "
        "you (and your spouse, on a joint return) received for 2025. If box 4 is blank, enter $0."
    ),
    P + "f1099div.box4-withholding": (
        "Enter the federal income tax withheld in box 4 of each Form 1099-DIV "
        "you (and your spouse, on a joint return) received for 2025. If box 4 is blank, enter $0."
    ),
    P + "f1099r.ira-box4-withholding": (
        "Enter the federal income tax withheld in box 4 of each Form 1099-R "
        "you (and your spouse, on a joint return) received for 2025. If box 4 is blank, enter $0."
    ),
    P + "f1099g.box4-withholding": (
        "Enter the federal income tax withheld in box 4 of each Form 1099-G "
        "you (and your spouse, on a joint return) received for 2025. If box 4 is blank, enter $0."
    ),
    P + "ssa1099.box6-voluntary-withholding": (
        "Enter the federal income tax withheld on each Form SSA-1099 (box 6) or Form RRB-1099 (box 10) you "
        "(and your spouse, on a joint return) received for 2025. If the box is blank, enter $0."
    ),
    P + "w2.box2-withholding": (
        "Enter the federal income tax withheld in box 2 of each Form W-2 you "
        "(and your spouse, on a joint return) received for 2025. If box 2 is blank, enter $0."
    ),
}
def _load_probe() -> Any:
    return evidence_loader.load(PROBE_PATH, "statement_withholding_pairing_probe")


PROBE = _load_probe()
CASES: list[tuple[Any, ...]] = list(PROBE.case_table())
ORACLE = {
    row["id"]: row
    for row in json.loads(ORACLE_PATH.read_text(encoding="utf-8"))["cases"]
}


def _money(amount: float) -> str:
    return format(Decimal(str(amount)), "f")


def _family(case_id: str) -> str:
    return "w2" if case_id.startswith("w2.") else case_id.split(".", 1)[0]


def _line_name(case_id: str) -> str:
    return "line25a" if case_id.startswith("w2.") else "line25b"


def _section_id(case_id: str) -> str:
    return "line-25a" if case_id.startswith("w2.") else "line-25b"


def _expects_block(case_id: str) -> bool:
    if case_id.endswith(".same-statement-second"):
        return False
    return case_id == "cross.int-answered-div-open" or case_id.endswith(("offset", "unanswered"))


def _run(acts: list[dict[str, object]], name: str) -> dict[str, Any]:
    surface = core_v1.SURFACE
    finished = _handover(_finish(acts, note=name), surface=surface, reconfirm=True)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": YEAR},
            scope_user=ccr.USER,
            request={"schema": "run-request.v1"},
            run_id=name,
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        if outcome.refusal is not None:
            return {"reachable": False, "refusal": f"{outcome.refusal.reason} {outcome.refusal.detail}"}
        assert outcome.output_path is not None and outcome.presentation_path is not None
        pubs = {str(item.finding["symbol"]): item.finding for item in outcome.publications or ()}
        report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
        model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    lines: dict[str, str | None] = {}
    for label, symbol in PROBE.LINES.items():
        lines[label] = _money(float(pubs[symbol]["value"])) if symbol in pubs else None
    blocks = []
    for row in report.get("dispositions", []):
        if row.get("disposition") != "blocked":
            continue
        artifact = str(row.get("artifact_id", ""))
        if "line25a" in artifact or "line25b" in artifact:
            blocks.append(
                {
                    "artifact": artifact,
                    "code": row.get("code"),
                    "missing": [str(item) for item in row.get("missing", [])],
                }
            )
    return {"reachable": True, "lines": lines, "line_blocks": blocks, "model": model, "pubs": pubs}


def _sentences(model: dict[str, Any], section_id: str) -> list[str]:
    section = next(item for item in model["sections"] if item["id"] == section_id)
    reasons = section["resolved"].get("reasons") or []
    return [str(reason["sentence"]) for reason in reasons]


def _case_acts(case_id: str, builder: Any) -> list[dict[str, object]]:
    box, _, status = case_id.rpartition(".")
    if box not in {"int.box8", "div.box7", "div.box12"}:
        return cast(list[dict[str, object]], builder())
    spec = next(spec for spec in PROBE.OTHERS if spec["id"] == box)
    acts = PROBE._record_other(PROBE._no_statements(), spec)
    family = PROBE.FORMS[spec["form_key"]]["family"]
    [amount_act] = [
        act for act in acts if act["kind"] == "member-transition" and act["payload"]["family"]["id"] == family
    ]
    if status == "answered":
        amount_act["payload"]["member"]["finding"]["value"] = PROBE.ORPHAN
        return cast(list[dict[str, object]], acts)
    return cast(list[dict[str, object]], PROBE._set_closure(
        [act for act in acts if act is not amount_act], spec["form_key"], "head",
    ))


@pytest.mark.parametrize(("case_id", "builder"), [(row[0], row[4]) for row in CASES], ids=[row[0] for row in CASES])
def test_current_statement_pairing(case_id: str, builder: Any) -> None:
    recorded = ORACLE[case_id]
    if case_id.endswith(".same-statement-second"):
        assert recorded["reachable"] is False
        with pytest.raises(FindingModelError, match="already in the family"):
            _run(builder(), f"demo.swp.{case_id}")
        return
    result = _run(_case_acts(case_id, builder), f"demo.swp.{case_id}")
    assert result["reachable"] is True, result.get("refusal")
    fact = WITHHOLDING[_family(case_id)]
    line = _line_name(case_id)
    if _expects_block(case_id):
        assert result["lines"][line] is None
        target = [block for block in result["line_blocks"] if str(block["artifact"]).endswith("rule.form1040-" + line)]
        assert target == [
            {
                "artifact": P + "rule.form1040-" + line,
                "code": "DEPENDENCY_ABSENT",
                "missing": [fact],
            }
        ]
        assert QUESTIONS[fact] in _sentences(result["model"], _section_id(case_id))
        # Tax withheld on a form with no income also holds that income, and the tax with it.
        assert (result["lines"]["line24"] is None) == (not case_id.endswith("unanswered"))
        held = ("line25a",) if line == "line25b" else ("line25b",)
        for label in held:
            assert result["lines"][label] == recorded["lines"][label]
        return
    for label in ("line25a", "line25b", "line25d"):
        assert result["lines"][label] == recorded["lines"][label]
    assert result["line_blocks"] == []


def test_no_form_1099_publishes_zero_line25b() -> None:
    assert len(CASES) == 44
    assert set(ORACLE) == {row[0] for row in CASES}
    result = _run(PROBE._no_statements(), "demo.swp.no-1099")
    assert result["reachable"] is True
    assert result["lines"]["line25a"] == "4500.0"
    assert result["lines"]["line25b"] == "0.0"
    assert result["line_blocks"] == []


BOX3_ON_FIRST_INT = (
    "tax.us.2025.f1099int.box3-interest"
    "|payer=demo.fw.int.payer.0,statement=demo.fw.int.stmt.0,tax-year=2025"
)


def _finding_for_fact(acts: list[dict[str, object]], fact_id: str) -> str:
    """Finding id of the recorded row whose fact id is ``fact_id``.

    The guard pins that finding id. The fact id is the row's identity.
    """
    for act in acts:
        payload = act.get("payload")
        if not isinstance(payload, dict):
            continue
        member = payload.get("member")
        candidates: tuple[object, ...] = (
            member.get("finding") if isinstance(member, dict) else None,
            payload.get("finding"),
        )
        for finding in candidates:
            if isinstance(finding, dict) and finding.get("fact_id") == fact_id:
                return str(finding["id"])
    raise AssertionError(fact_id)


def _two_income_boxes_one_answer() -> list[dict[str, object]]:
    """Box 1 and box 3 on demo.fw.int.stmt.0, and box 4 of 40 on that statement."""
    acts = PROBE.family_return("int", 1, [40.0])
    return cast(
        list[dict[str, object]],
        PROBE.ccr._record_members(
            acts,
            PROBE.P + "f1099int.b3",
            [PROBE.OTHER_AMOUNT],
            tag="b3same",
            entities={"payer": "demo.fw.int.payer.0", "statement": "demo.fw.int.stmt.0"},
        ),
    )


def _closed_empty_income_family() -> list[dict[str, object]]:
    """No Form 1099-INT box 1 row, that family already closed, one box 4 of 7."""
    return cast(
        list[dict[str, object]],
        PROBE._add_orphan(PROBE._no_statements(), "int", PROBE.ORPHAN),
    )


def test_two_income_boxes_one_answer_publishes_forty() -> None:
    acts = _two_income_boxes_one_answer()
    box3 = _finding_for_fact(acts, BOX3_ON_FIRST_INT)
    result = _run(acts, "demo.swp.two-boxes")
    assert result["reachable"] is True, result.get("refusal")
    assert result["lines"]["line25b"] == "40.0"
    assert result["line_blocks"] == []
    pins = result["pubs"][PROBE.LINES["line25b"]]["pins"]
    assert any(pin.get("role") == "input" and pin.get("id") == box3 for pin in pins)


def test_closed_empty_income_family_publishes_the_withholding() -> None:
    result = _run(_closed_empty_income_family(), "demo.swp.closed-empty")
    assert result["reachable"] is True, result.get("refusal")
    assert result["lines"]["line25b"] == "7.0"
    assert result["line_blocks"] == []


def test_joint_return_with_two_statements_counts_both_answers() -> None:
    acts = PROBE.family_return("int", 2, [50.0, 30.0], joint=True)
    result = _run(acts, "demo.swp.joint")
    assert result["reachable"] is True, result.get("refusal")
    assert result["lines"]["line25b"] == "80.0"
    assert result["line_blocks"] == []
