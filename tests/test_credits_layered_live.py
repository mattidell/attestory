"""Live witness for Stage 2B-4f: a credit answer, its confirmation, and posture currency.

The input path is the plain-answer recorder and the posture recorder, through
ActLog, package resolution, the live coordinator and ``workspace_currency``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import Refusal, resolve_production_package
from packages.derivation.projection import workspace_currency
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, SupersessionRequired, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture
from tests import core_v1
from tests.test_credits_layered_slice import DEFAULTED, EIC, FORM_2555, NO_OTHER, P, SCOPE, TP_SSN, complete_acts

pytestmark = pytest.mark.live

USER = "demo.user.filer-1"
AT = "2026-01-01T00:00:00Z"
RUN_SCOPE = {"jurisdiction": "us", "year": "2025"}


def _saved_run(log: ActLog, root: Path, run_id: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    contents = log.read()
    result = live_coordinate_run(
        WorkspaceCapability(root / run_id), repo_root=core_v1.ROOT, authoritative_acts=contents.acts,
        workspace_revision=contents.revision, run_scope=RUN_SCOPE, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
        surface=core_v1.SURFACE, output_name="out.json",
    )
    assert result.refusal is None and result.output_path is not None
    report = json.loads(result.output_path.read_text(encoding="utf-8"))
    return {str(p.finding["symbol"]): p.finding for p in result.publications or ()}, report


def _posture(log: ActLog, default: str) -> None:
    set_posture(log, posture=ORDINARY_DEFAULTS, default=default, overrides={}, submission_id=f"demo.posture.{default}",
                actor=USER, at=AT, expected_revision=log.read().revision)


def test_credit_defaults_recorder_and_confirmation(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    log.append_batch(list(complete_acts({TP_SSN: "yes", NO_OTHER: "yes"})), expected_revision=0)

    _posture(log, "on")
    assumed, _ = _saved_run(log, tmp_path, "demo.credits.assumed")
    assert assumed[P + "ctc.sch8812.line-14"]["value"] == "1475"
    for effective in DEFAULTED.values():
        assert assumed[P + effective]["resolution"]["posture"]["scope"] == SCOPE

    schemas = DerivationSchemas()
    contents = log.read()
    resolved = resolve_production_package(
        contents.acts, run_scope=RUN_SCOPE, scope_user=USER, workspace_revision=contents.revision,
        surface=core_v1.SURFACE, schemas=schemas,
    )
    assert not isinstance(resolved, Refusal), resolved
    adopted = AdoptedPackage(resolved.package, resolved.resolved_members, schemas)

    def record(fact: str, value: str, **confirmation: Any) -> None:
        record_answers_durably(
            log, adopted, answers=[Answer(P + fact, {"tax-year": "2025"}, value)], submission_id=f"demo.save.{fact}",
            actor=USER, at=AT, expected_revision=log.read().revision, **confirmation,
        )

    # An answer that only replaces a default needs no confirmation.
    record(EIC, "yes")
    said, _ = _saved_run(log, tmp_path, "demo.credits.said")
    assert said[P + DEFAULTED[EIC]]["resolution"]["level"] == "shortcut"

    # Filing Form 2555 contradicts it, so the save waits for the person.
    revision = log.read().revision
    with pytest.raises(SupersessionRequired) as refused:
        record(FORM_2555, "no")
    assert log.read().revision == revision
    preview = refused.value.preview
    (superseded,) = preview["supersede"]
    assert superseded["fact_type"]["id"] == P + EIC
    record(FORM_2555, "no", revision=preview["workspace_revision"], supersede=[superseded["finding_id"]])
    current, _ = workspace_currency(log.read().acts, tax_registry())
    assert superseded["finding_id"] not in current.current_finding_ids
    filed, report = _saved_run(log, tmp_path, "demo.credits.filed")
    assert filed[P + DEFAULTED[EIC]]["value"] == "no"
    assert not any(row.get("code") == "LAYER_CONFLICT" for row in report["dispositions"])


def test_turning_the_defaults_off_displaces_an_assumed_credit_answer(tmp_path: Path) -> None:
    log = ActLog(tmp_path / "workspace", tax_registry())
    log.append_batch(list(complete_acts({TP_SSN: "yes", NO_OTHER: "yes"})), expected_revision=0)
    _posture(log, "on")
    run, _ = _saved_run(log, tmp_path, "demo.credits.on")
    finding = run[P + DEFAULTED[EIC]]
    revision = log.read().revision
    log.append({
        "schema": "act.v1", "act_id": "demo.publish.assumed", "kind": "derived-publication", "actor": USER,
        "at": AT, "committed_against": revision, "payload": {"run_id": "demo.credits.on", "finding": finding},
    }, expected_revision=revision)
    assert finding["id"] in workspace_currency(log.read().acts, tax_registry())[1].current_derived_ids
    _posture(log, "off")
    assert finding["id"] not in workspace_currency(log.read().acts, tax_registry())[1].current_derived_ids
