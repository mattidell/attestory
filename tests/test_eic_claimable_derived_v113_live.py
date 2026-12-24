"""Line 12a No answers the earned income credit question (eic-claimable-derived).

Every case is a real ``live_coordinate_run`` (``tools/recorded_replay.saved_output``)
on the current core. Synthetic ``demo.*`` returns only.

A recorded credit answer wins, beside line 12a No and beside line 12a Yes.
Line 12a No alone proves the favorable answer and pins that assertion. A
recorded Yes proves nothing, and neither answer still asks. A joint return
does not read the effective answer.
"""

from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import core_v1, evidence_loader
from tests.helpers.current_core_upgrade import finish
from tools import recorded_replay as rr

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
P = "tax.us.2025."
EIC = P + "eic.not-claimable-as-dependent"
LINE12A = P + "standard-deduction.can-be-claimed-as-dependent"
PROOF = P + "eic.line12a-proves-not-claimable"
CONTRARY = "tax.us.2025.standard-deduction.can-be-claimed-as-dependent-current-yes"
EFFECTIVE = P + "eic.not-claimable-as-dependent-effective"
RULE = P + "rule.eic.not-claimable-as-dependent-effective"
CONSUMER = P + "eic.answer.not-claimable-as-dependent"
QUESTION = json.loads(
    (rr.CONTENT / "input-question.eic-not-claimable-as-dependent.v1.json").read_text(encoding="utf-8")
)["question"]

# template, explicit credit answer, line 12a answer
CASES: dict[str, tuple[str, str | None, str | None]] = {
    "single-agree-eligible": ("single/none/7000", "yes", "no"),
    "single-exception": ("single/none/7000", "yes", "yes"),
    "single-disagree": ("single/none/7000", "no", "no"),
    "single-agree-ineligible": ("single/none/7000", "no", "yes"),
    "single-line12-no": ("single/none/7000", None, "no"),
    "single-line12-yes": ("single/none/7000", None, "yes"),
    "single-neither": ("single/none/7000", None, None),
    "line12a-corrected": ("single/none/7000", None, "yes"),
    "joint-combined-yes": ("mfj/none/16000", None, "yes"),
    "joint-neither": ("mfj/none/16000", None, None),
}
PROVED = {"single-line12-no", "line12a-corrected"}
JOINT = {"joint-combined-yes", "joint-neither"}
# The credit answer says "can be claimed" and line 12a proves the opposite.
CONFLICT = "single-disagree"
Saved = dict[str, Any]


def _probe() -> Any:
    path = REPO / "docs/phases/engine-breadth/milestones/eic-answer-questions-evidence/probe.py"
    return evidence_loader.load(path, "eic_claimable_live_probe", owner=__name__)


@cache
def _acts(name: str) -> tuple[dict[str, Any], ...]:
    probe = _probe()
    harness = probe.h
    template, explicit, line12a = CASES[name]
    acts = probe.drop(copy.deepcopy(probe.build(template, "-")), [EIC, LINE12A])
    if explicit is not None:
        acts = harness.say(acts, EIC, explicit, f"claimable.{name}.eic")
    if line12a is not None:
        acts = harness.say(acts, LINE12A, line12a, f"claimable.{name}.line12a")
    if name == "line12a-corrected":
        fact_id = harness.fact_id_for(LINE12A, (("tax-year", harness.YEAR),))
        harness._add(acts, "assertion", {"finding": harness._attested(
            "demo.claimable.line12a-corrected.current", fact_id, "no")})
        acts = harness.renumber(acts)
    return tuple(acts)


def _withhold(name: str) -> tuple[str, ...]:
    """Answers this case leaves out on purpose, so completion must not fill them."""
    _template, explicit, line12a = CASES[name]
    held: list[str] = []
    if explicit is None:
        held.append(EIC)
    if line12a is None:
        held.append(LINE12A)
    return tuple(held)


def _run(name: str, acts: tuple[dict[str, Any], ...]) -> Saved:
    harness = rr._get_harness()
    run_id = f"demo.claimable.{name}"
    finished = harness._handover(
        finish(list(acts), note=run_id, withhold=_withhold(name)),
        surface=core_v1.SURFACE, reconfirm=True,
    )
    saved = rr.saved_output("v1", finished, run_id, capture_publications=True)
    assert saved["outcome"] == "success", saved
    return saved


def _line(saved: Saved, section_id: str) -> tuple[Any, Any]:
    for section in saved["model"]["sections"]:
        if section["id"] == section_id:
            resolved = section["resolved"]
            return resolved.get("disposition"), resolved.get("value")
    raise AssertionError(section_id)


def _asks(saved: Saved) -> bool:
    for section in saved["model"]["sections"]:
        reasons = section["resolved"].get("reasons") or []
        if any(reason.get("sentence") == QUESTION for reason in reasons):
            return True
    return False


def _by_symbol(saved: Saved) -> dict[str, dict[str, Any]]:
    findings = saved["findings"]
    return {str(finding.get("symbol")): finding for finding in findings.values()}


def _input_ids(finding: dict[str, Any]) -> list[str]:
    return [str(pin["id"]) for pin in finding["pins"] if pin["role"] == "input"]


def _line12a_pin(name: str) -> str:
    if name == "line12a-corrected":
        return "demo.claimable.line12a-corrected.current"
    return f"demo.sfa.answer.claimable.{name}.line12a"


def _credit_pin(name: str) -> str:
    return f"demo.sfa.answer.claimable.{name}.eic"


@pytest.mark.parametrize("name", sorted(CASES))
def test_saved_return_uses_line_12a_only_as_a_one_way_proof(name: str) -> None:
    acts = _acts(name)
    saved = _run(name, acts)
    _explicit, explicit, line12a = CASES[name]
    proved = name in PROVED
    if proved or explicit == "yes":
        assert _line(saved, "line-27a") == ("published_value", 537)
        assert not _asks(saved)
    elif name == CONFLICT:
        assert _line(saved, "line-27a") == ("blocked", None)
        assert not _asks(saved)
        (row,) = [r for r in saved["report"]["dispositions"] if r["artifact_id"] == RULE]
        assert row["code"] == "LAYER_CONFLICT"
    elif explicit == "no":
        assert _line(saved, "line-27a") == ("computed_zero", 0)
        assert not _asks(saved)
    elif name in JOINT:
        assert _line(saved, "line-27a")[0] == "published_value"
        assert not _asks(saved)
    else:
        assert _line(saved, "line-27a") == ("blocked", None)
        assert _asks(saved)

    findings = _by_symbol(saved)
    helper = findings[PROOF]
    # The contrary answer is read too: it would withhold the ordinary default.
    contrary = findings[CONTRARY]["id"]
    assert _input_ids(helper) == ([] if line12a is None else [_line12a_pin(name)])
    favorable = proved or (line12a == "no" and name != "line12a-corrected")
    # A recorded Yes, including the value a correction replaces, proves nothing.
    assert helper["value"] == ("1" if favorable or proved else "0")

    if name == CONFLICT:
        assert EFFECTIVE not in findings
    elif explicit is not None:
        effective = findings[EFFECTIVE]
        assert effective["value"] == explicit
        assert effective["resolution"]["level"] == "shortcut"
        assert set(_input_ids(effective)) == {_credit_pin(name), helper["id"], contrary}
    elif proved:
        effective = findings[EFFECTIVE]
        assert effective["value"] == "yes"
        assert set(_input_ids(effective)) == {findings[PROOF]["id"], contrary}
    else:
        assert EFFECTIVE not in findings

    consumer = findings.get(CONSUMER)
    if name in JOINT:
        assert consumer is not None and consumer["value"] == "1"
        assert EFFECTIVE not in _input_ids(consumer)
        assert findings[EFFECTIVE]["id"] not in _input_ids(consumer) if EFFECTIVE in findings else True
    elif name != CONFLICT and (explicit is not None or proved):
        assert consumer is not None
        assert findings[EFFECTIVE]["id"] in _input_ids(consumer)
        assert consumer["value"] == ("1" if (explicit or "yes") == "yes" else "0")
    else:
        assert consumer is None
