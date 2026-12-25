"""Live core v1 closure-question coverage for covered-W families and Form 1099-K.

Restored for Stage 2A-3 on core v1:
- Open covered short-term and long-term wash-sale families (with and without a
  recorded sale member) block their synthesized member-validation producer with
  ``SOURCE_SET_UNCLOSED`` and name their pinned closure question on every
  blocked line (zero silent blocked lines).
- Form 1099-K with one recorded member and an open family closure blocks the
  two Schedule 1 selection rows (``sch1-10`` and ``sch1-top``) and names both
  the Form 1099-K closure question and the selection reason sentence on each.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, evidence_loader
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover, _splice_many
from tests.test_refund_or_amount_owed_track1 import _finish

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
AUDIT = REPO / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py"
P = "tax.us.2025."

# Pinned expected closure questions (non-tautological; independent of reading content).
EXPECTED_CLOSURE_QUESTIONS: dict[str, str] = {
    P + "f1099b.covered-w-st": (
        "Have you recorded every covered short-term sale with a wash-sale loss adjustment "
        "(a loss disallowed because you bought the same investment within 30 days before "
        "or after the sale) on every Form 1099-B you or your spouse received for 2025?"
    ),
    P + "f1099b.covered-w-lt": (
        "Have you recorded every covered long-term sale with a wash-sale loss adjustment "
        "(a loss disallowed because you bought the same investment within 30 days before "
        "or after the sale) on every Form 1099-B you or your spouse received for 2025?"
    ),
    P + "f1099k": (
        "Have you recorded every gross payment amount in box 1a of every Form 1099-K "
        "you or your spouse received for 2025 for personal items you sold?"
    ),
}

_WASH_CASES = (
    ("f1099b.covered-w-st", "st", "none"),
    ("f1099b.covered-w-st", "st", "members"),
    ("f1099b.covered-w-lt", "lt", "none"),
    ("f1099b.covered-w-lt", "lt", "members"),
)
_SELECTION_LINES = ("sch1-10", "sch1-top")
EXPECTED_F1099K_CIRCUMSTANCE_REASON = (
    "The question regarding single item sale scope has no current answer."
)
F1099K_AMOUNT_QUESTION = json.loads(
    (REPO / "packages/content/tax/2025/input-question.f1099k-error-or-personal-loss-amount.v1.json").read_text()
)["question"]


def _harness() -> Any:
    return evidence_loader.load(AUDIT, "cqc_v1_audit_harness")


def _strip_fact(acts: list[dict[str, Any]], fact_prefix: str) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(fact_prefix + "|"):
            continue
        kept.append(act)
    return kept


def _has_fact(acts: list[dict[str, Any]], fact_prefix: str) -> bool:
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(fact_prefix + "|"):
            return True
    return False


def _run_v1(
    acts: list[dict[str, Any]],
    run_id: str,
    root: Path,
    *,
    strip_closure: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    finished = _handover(
        _finish(
            copy.deepcopy(acts),
            package_path=core_v1.PACKAGE,
            package_version=core_v1.PACKAGE_VERSION,
            release_path=core_v1.RELEASE,
            release_version=core_v1.RELEASE_VERSION,
            note=run_id,
        ),
        surface=core_v1.SURFACE,
        reconfirm=True,
    )
    # Remove the target family's closure attestation after completion so the
    # family is genuinely open on core v1 (never re-closed by upgrade).
    open_acts = _strip_fact(cast(list[dict[str, Any]], finished), strip_closure)
    assert not _has_fact(open_acts, strip_closure), f"{strip_closure} still present"
    renumbered = ccr._renumbered(open_acts)
    outcome = live_coordinate_run(
        WorkspaceCapability(root / "L"),
        repo_root=REPO,
        authoritative_acts=renumbered,
        workspace_revision=len(renumbered),
        run_scope={"jurisdiction": "us", "year": "2025"},
        scope_user=ccr.USER,
        request={"schema": "run-request.v1"},
        run_id=run_id,
        governance_pins=[],
        surface=core_v1.SURFACE,
        output_name="out.json",
    )
    assert outcome.refusal is None, outcome.refusal
    assert outcome.output_path is not None and outcome.presentation_path is not None
    report = cast(dict[str, Any], json.loads(outcome.output_path.read_text(encoding="utf-8")))
    model = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
    assert report["stop_reason"] == "saturated"
    return report, model


def _blocked_sections(model: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for section in model.get("sections") or []:
        resolved = section.get("resolved") or {}
        if resolved.get("disposition") != "blocked":
            continue
        field = section.get("field") or {}
        field_id = str(field.get("id") or field.get("line"))
        found[field_id] = list(resolved.get("reasons") or [])
    return found


@pytest.mark.parametrize(("short", "term", "variant"), _WASH_CASES)
def test_open_covered_w_names_its_closure_question(
    short: str, term: str, variant: str, tmp_path: Path,
) -> None:
    h = _harness()
    family_id = P + short
    closure_fact = family_id + ".source-closure"
    acts = cast(list[dict[str, Any]], h.opened())
    if variant == "members":
        acts = cast(
            list[dict[str, Any]],
            h.sale(acts, "w", term, proceeds=1000.0, basis=2000.0, wash=500.0, tag=f"cqc.{term}"),
        )
    # Answer Exception 1 so Schedule D evaluates the covered-W family.
    acts = cast(list[dict[str, Any]], h.answer(acts, **h.honest({"w"}, loss=True)))
    acts = cast(list[dict[str, Any]], h.say(acts, P + "exception1.only-box2a-capital-gains", "no", f"cqc.{term}.exc1"))
    report, model = _run_v1(
        acts,
        f"demo.cqc.v1.{short.replace('.', '-')}.{variant}",
        tmp_path,
        strip_closure=closure_fact,
    )
    synthesized = [
        row for row in report.get("dispositions") or []
        if row.get("disposition") == "blocked"
        and row.get("artifact_id") == family_id + ".member-validation.synthesized"
    ]
    assert len(synthesized) == 1, synthesized
    assert synthesized[0]["code"] == "SOURCE_SET_UNCLOSED"
    assert synthesized[0]["missing"] == [family_id]

    question = EXPECTED_CLOSURE_QUESTIONS[family_id]
    blocked = _blocked_sections(model)
    watched_field = P + ("schedule-d.line-1b" if term == "st" else "schedule-d.line-8b")
    assert watched_field in blocked, sorted(blocked)
    silent = [
        field_id for field_id, reasons in blocked.items()
        if question not in [str(r.get("sentence")) for r in reasons]
    ]
    assert silent == [], f"blocked lines missing closure question for {short} ({variant}): {silent}"


def test_f1099k_with_one_member_names_every_sentence(tmp_path: Path) -> None:
    family_id = P + "f1099k"
    closure_fact = family_id + ".source-closure"
    acts = _splice_many(
        ccr.base_return(),
        statements=[(0.0, P + "f1099k.covers-only-single-item")],
        closed=False,
        box4_family=True,
    )
    report, model = _run_v1(
        cast(list[dict[str, Any]], acts),
        "demo.cqc.v1.f1099k.members",
        tmp_path,
        strip_closure=closure_fact,
    )
    blocked_rules = {
        (row.get("artifact_id"), row.get("code"))
        for row in report.get("dispositions") or []
        if row.get("disposition") == "blocked"
    }
    assert (P + "rule.schedule1-top-entry", "SOURCE_SET_UNCLOSED") in blocked_rules

    question = EXPECTED_CLOSURE_QUESTIONS[family_id]
    by_line = {
        str((s.get("field") or {}).get("line") or (s.get("field") or {}).get("id")): list(
            (s.get("resolved") or {}).get("reasons") or []
        )
        for s in model.get("sections") or []
        if (s.get("resolved") or {}).get("disposition") == "blocked"
    }
    for line in _SELECTION_LINES:
        assert line in by_line, (line, sorted(by_line))
        sentences = [str(r.get("sentence")) for r in by_line[line]]
        assert sorted(sentences) == sorted([question, EXPECTED_F1099K_CIRCUMSTANCE_REASON, F1099K_AMOUNT_QUESTION]), (line, sentences)
