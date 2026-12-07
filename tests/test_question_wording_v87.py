"""Live core v1 display-condition checks for the SLI dependent question.

Restored for Stage 2A-3 on core v1: verifies non-tautologically that the
decided student loan interest dependent question appears on Schedule 1 line 21
when neither the explicit SLI answer nor its proving standard-deduction answer
is recorded, is settled without asking when the proving answer says the filer
cannot be claimed as a dependent, and is not shown when explicitly answered
either ``yes`` (not claimed) or ``no`` (claimed).
"""

from __future__ import annotations

import contextlib
import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, evidence_loader, test_collect_closure as cc
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover
from tests.test_refund_or_amount_owed_track1 import _finish

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
AUDIT = REPO / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py"
P = "tax.us.2025."
SLI_DEPENDENT_FACT = P + "sli-scope.not-claimed-as-dependent"
STD_DEPENDENT_FACT = P + "standard-deduction.can-be-claimed-as-dependent"
SLI_DEPENDENT_QUESTION = (
    "Is someone else claiming you (or your spouse, on a joint return) as a dependent "
    "on their 2025 return?"
)
RETIRED_V86_SLI_QUESTION = (
    "Can someone else claim you (or your spouse on a joint return) as a dependent "
    "on their 2025 return?"
)


def _strip_facts(acts: list[dict[str, Any]], fact_types: tuple[str, ...]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and any(
            str(finding.get("fact_id", "")).startswith(ft + "|") for ft in fact_types
        ):
            continue
        kept.append(act)
    return kept


def _set_fact(acts: list[dict[str, Any]], fact_type: str, value: object, tag: str) -> list[dict[str, Any]]:
    h = evidence_loader.load(AUDIT, "qw_v1_audit_harness")
    return cast(list[dict[str, Any]], h.renumber(h.say(acts, fact_type, value, f"qw.{tag}")))


def _has_fact(acts: list[dict[str, Any]], fact_type: str) -> bool:
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(fact_type + "|"):
            return True
    return False


def _run_sli(
    acts: list[dict[str, Any]],
    case: str,
    root: Path,
    *,
    withhold: tuple[str, ...] = (),
) -> dict[str, Any]:
    for fact in withhold:
        assert not _has_fact(acts, fact), f"{fact} present before finish"
    finished = _handover(
        _finish(
            copy.deepcopy(acts),
            package_path=core_v1.PACKAGE,
            package_version=core_v1.PACKAGE_VERSION,
            release_path=core_v1.RELEASE,
            release_version=core_v1.RELEASE_VERSION,
            note=f"demo.qw.v1.{case}",
            withhold=withhold,
        ),
        surface=core_v1.SURFACE,
        reconfirm=True,
    )
    for fact in withhold:
        assert not _has_fact(cast(list[dict[str, Any]], finished), fact), f"{fact} reinstated by finish"
    cap = WorkspaceCapability(root / "L")
    outcome = live_coordinate_run(
        cap,
        repo_root=REPO,
        authoritative_acts=finished,
        workspace_revision=len(finished),
        run_scope={"jurisdiction": "us", "year": "2025"},
        scope_user=ccr.USER,
        request={"schema": "run-request.v1"},
        run_id=f"demo.qw.v1.{case}",
        governance_pins=[],
        surface=core_v1.SURFACE,
        output_name="out.json",
    )
    assert outcome.refusal is None, outcome.refusal
    assert outcome.output_path is not None and outcome.presentation_path is not None
    report = cast(dict[str, Any], json.loads(outcome.output_path.read_text(encoding="utf-8")))
    assert report["stop_reason"] == "saturated"
    projected = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
    page = root / f"demo.qw.v1.{case}.page.html"
    page.write_bytes(_render_page(REPO, cap, outcome.presentation_path))
    text = page.read_text(encoding="utf-8")
    marker = "const MODEL = Object.freeze("
    saved, _ = json.JSONDecoder().raw_decode(text, text.index(marker) + len(marker))
    assert saved == projected
    return cast(dict[str, Any], saved)


def _line21(model: dict[str, Any]) -> dict[str, Any]:
    return next(
        cast(dict[str, Any], section)
        for section in model["sections"]
        if section["field"]["id"] == P + "schedule1.line-21"
    )


def _all_reasons(model: dict[str, Any]) -> list[str]:
    return [
        str(reason.get("sentence"))
        for section in model["sections"]
        for reason in section["resolved"].get("reasons", [])
    ]


def _v1_package_index() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    pkg = core_v1.package()
    idx: dict[tuple[str, str], dict[str, Any]] = {}
    for path in core_v1.CONTENT.glob("*.json"):
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(body, dict) and "id" in body and "version" in body:
            idx[(body["id"], body["version"])] = body
    members = [idx[(m["id"], m["version"])] for m in pkg["members"]]
    families = {m["id"]: m for m in members if str(m.get("schema", "")).startswith("source-family")}
    mappings = {
        m["family"]["id"]: m
        for m in members
        if str(m.get("schema", "")).startswith("source-closure-mapping") and isinstance(m.get("family"), dict)
    }
    fact_types: dict[str, Any] = {}
    bundles: dict[str, Any] = {}
    for m in pkg["members"]:
        if m["role"] == "fact-type-bundle":
            bundle = idx[(m["id"], m["version"])]
            for ft in bundle["fact_types"]:
                fact_types[ft["id"]] = ft
                bundles[ft["id"]] = bundle
    return families, mappings, fact_types, bundles


@contextlib.contextmanager
def _with_v1_package_index() -> Iterator[None]:
    """Supply core v1's package index to test_collect_closure without editing hubs-2."""
    saved = cc._package_index
    cc._package_index = _v1_package_index  # type: ignore[assignment]
    try:
        yield
    finally:
        cc._package_index = saved


@pytest.mark.parametrize(
    ("case", "expected_disposition", "expected_value", "expect_question"),
    [
        ("unanswered", "blocked", None, True),
        ("settled-by-proving-answer", "published_value", 500, False),
        ("explicit-not-claimed", "published_value", 500, False),
        ("explicit-claimed", "computed_zero", 0, False),
    ],
)
def test_sli_dependent_question_display_conditions_on_core_v1(
    case: str,
    expected_disposition: str,
    expected_value: int | None,
    expect_question: bool,
    tmp_path: Path,
) -> None:
    with _with_v1_package_index():
        acts = cast(list[dict[str, Any]], ccr.add_student_loan_interest_1098e(ccr.base_return(), [500.0]))
    withhold: tuple[str, ...] = ()
    if case == "unanswered":
        acts = _strip_facts(acts, (SLI_DEPENDENT_FACT, STD_DEPENDENT_FACT))
        withhold = (SLI_DEPENDENT_FACT, STD_DEPENDENT_FACT)
    elif case == "settled-by-proving-answer":
        # Explicit SLI answer omitted; proving standard-deduction answer is "no"
        # (cannot be claimed as dependent), so line 21 publishes without asking.
        acts = _strip_facts(acts, (SLI_DEPENDENT_FACT,))
        acts = _set_fact(acts, STD_DEPENDENT_FACT, "no", "proving-no")
        withhold = (SLI_DEPENDENT_FACT,)
    elif case == "explicit-not-claimed":
        # Withhold the proving standard-deduction answer so the explicit "yes"
        # answer itself is what resolves Schedule 1 line 21 to $500 (removing it
        # reduces to the blocked "unanswered" case above).
        acts = _strip_facts(acts, (STD_DEPENDENT_FACT,))
        acts = _set_fact(acts, SLI_DEPENDENT_FACT, "yes", "explicit-yes")
        withhold = (STD_DEPENDENT_FACT,)
    elif case == "explicit-claimed":
        acts = _set_fact(acts, SLI_DEPENDENT_FACT, "no", "explicit-no")

    model = _run_sli(acts, case, tmp_path, withhold=withhold)
    section = _line21(model)
    assert section["resolved"]["disposition"] == expected_disposition
    assert section["resolved"].get("value") == expected_value
    line21_reasons = [str(r.get("sentence")) for r in section["resolved"].get("reasons", [])]
    all_reasons = _all_reasons(model)
    if expect_question:
        assert SLI_DEPENDENT_QUESTION in line21_reasons, line21_reasons
    else:
        assert SLI_DEPENDENT_QUESTION not in line21_reasons, line21_reasons
        assert SLI_DEPENDENT_QUESTION not in all_reasons, all_reasons
    assert RETIRED_V86_SLI_QUESTION not in json.dumps(model)
