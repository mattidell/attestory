"""Track 8: presentation models for the Form 1098-E / Student Loan Interest
Deduction / AGI milestone on core v1.

Three distinct disposition paths run live through ``live_coordinate_run`` on
``core_v1.SURFACE``:

- ``below-floor``: single statement ($3,000), full eligibility, MAGI below the
  phaseout floor -> full $2,500-capped deduction flows through to AGI and the
  Schedule 1 attachment publishes.
- ``closed-empty``: closed empty Form 1098-E family -> line 21 is a
  closure-backed zero.
- ``universal-violation``: ``no-related-person-interest`` answered ``no`` ->
  line 21 blocks with ``SLI_UNIVERSAL_COMPONENT_VIOLATION`` and downstream
  lines block with ``DEPENDENCY_ABSENT``.
"""

from __future__ import annotations

import functools
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import project_presentation_v1, validate_presentation_model
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
FAMILY = P + "f1098e.1"
BOX1 = P + "f1098e.box1-student-loan-interest"
BOX2 = P + "f1098e.box2-checked-authority"
CLOSURE = FAMILY + ".source-closure"
WITNESS_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)
SECTIONS = ("line-10", "line-11a", "line-11b", "line-sch1-21")


def _drop(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(f, dict) and str(f.get("fact_id", "")).split("|", 1)[0] in types for f in candidates):
            continue
        kept.append(act)
    return kept


def _scenario_acts(name: str) -> list[dict[str, Any]]:
    if name == "closed-empty":
        return _finish(base_return(), note="demo.f1098e.t8.closed-empty")
    acts = _drop(base_return(), {CLOSURE})
    tag = "bf" if name == "below-floor" else "uv"
    amount = 3000.0 if name == "below-floor" else 1000.0
    lender, stmt = f"demo.f1098e.t8.lender.{tag}", f"demo.f1098e.t8.stmt.{tag}"
    _introduce(acts, lender, "tax.us.student-loan-lender")
    _introduce(acts, stmt, "tax.us.1098e-statement")
    keys = (("lender", lender), ("statement", stmt))
    _assert(acts, f"demo.f1098e.t8.box2.{tag}", BOX2, keys, False)
    head = _head(acts, FAMILY)
    successor = _transition(
        acts, (FAMILY, "v1"), head, f"demo.f1098e.t8.h1.{tag}",
        f"demo.f1098e.t8.box1.{tag}", BOX1, keys, amount,
    )
    _close(acts, CLOSURE, successor, f"demo.f1098e.t8.closure.{tag}")
    for tail in WITNESS_TAILS:
        value = "no" if (name == "universal-violation" and tail == "no-related-person-interest") else "yes"
        _assert(acts, f"demo.f1098e.t8.{tag}.{tail}", P + "f1098e." + tail, keys, value)
    return _finish(acts, note=f"demo.f1098e.t8.{name}")


def _run_model(name: str) -> dict[str, Any]:
    acts = _scenario_acts(name)
    with TemporaryDirectory() as raw:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(raw) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=f"demo.f1098e.t8.{name}",
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name=f"{name}.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None
        return project_presentation_v1(
            cast(dict[str, Any], json.loads(outcome.presentation_path.read_text("utf-8")))
        )


@functools.cache
def _models() -> dict[str, dict[str, Any]]:
    return {name: _run_model(name) for name in ("below-floor", "closed-empty", "universal-violation")}


def _sections_by_id(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in model["sections"]}


class ProductionShapedPresentation(unittest.TestCase):
    def test_regeneration_is_deterministic_and_validates(self) -> None:
        first = _models()
        second = _run_model("below-floor")
        self.assertEqual(first["below-floor"], second)
        for model in first.values():
            validate_presentation_model(model)

    def test_every_model_binds_all_four_form_field_symbols_exactly_once(self) -> None:
        models = _models()
        for name, model in models.items():
            seen = [s["id"] for s in model["sections"]]
            for section_id in SECTIONS:
                self.assertEqual(seen.count(section_id), 1, (name, section_id, seen))


class BelowFloorFullDeduction(unittest.TestCase):
    """Path (b): single statement, full eligibility, MAGI below the phaseout
    floor. Full $2,500-capped deduction publishes; AGI reflects it."""

    def test_full_capped_deduction_flows_through_to_agi(self) -> None:
        models = _models()
        sections = _sections_by_id(models["below-floor"])
        self.assertEqual(sections["line-sch1-21"]["resolved"]["disposition"], "published_value")
        self.assertEqual(sections["line-sch1-21"]["resolved"]["value"], 2500)
        self.assertEqual(sections["line-10"]["resolved"]["value"], 2500)
        self.assertEqual(sections["line-11a"]["resolved"]["disposition"], "published_value")
        self.assertEqual(sections["line-11a"]["resolved"]["value"], 47500)
        self.assertEqual(sections["line-11b"]["resolved"]["value"], sections["line-11a"]["resolved"]["value"])
        attachments = {a["id"]: a for a in models["below-floor"]["attachments"]}
        self.assertEqual(
            attachments["tax.us.2025.rule.attachment.schedule-1"]["resolved"]["disposition"], "published"
        )


class ClosedEmptyComputedZero(unittest.TestCase):
    """Path (a): closed family, zero current members. Line 21 is a
    closure-backed computed zero, never a fabricated positive value."""

    def test_closed_empty_family_is_closure_backed_zero(self) -> None:
        models = _models()
        sections = _sections_by_id(models["closed-empty"])
        self.assertEqual(sections["line-sch1-21"]["resolved"]["disposition"], "closure_backed_zero")
        self.assertEqual(sections["line-sch1-21"]["resolved"]["value"], 0)
        self.assertEqual(sections["line-10"]["resolved"]["value"], 0)
        self.assertEqual(sections["line-11a"]["resolved"]["disposition"], "published_value")


class UniversalComponentViolationBlocks(unittest.TestCase):
    """Path (f): a universal eligibility witness answers "no". The whole
    route blocks with SLI_UNIVERSAL_COMPONENT_VIOLATION, never a silent
    zero and never a silent full-box-1 pass-through."""

    def test_related_person_interest_blocks_line21_and_downstream(self) -> None:
        models = _models()
        sections = _sections_by_id(models["universal-violation"])
        self.assertEqual(sections["line-sch1-21"]["resolved"]["disposition"], "blocked")
        self.assertEqual(sections["line-sch1-21"]["resolved"]["activeCodes"], ["SLI_UNIVERSAL_COMPONENT_VIOLATION"])
        # Downstream lines (10, 11a, 11b) redact rather than fabricate an AGI
        # that omits the disqualified statement's own interest -- their own
        # dependency is absent because line 21/26 never published.
        self.assertEqual(sections["line-10"]["resolved"]["disposition"], "blocked")
        self.assertEqual(sections["line-10"]["resolved"]["activeCodes"], ["DEPENDENCY_ABSENT"])


if __name__ == "__main__":
    unittest.main()
