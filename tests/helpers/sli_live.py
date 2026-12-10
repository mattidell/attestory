"""Shared student-loan live witness and saved-presentation reader."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import run
from tests import core_v1
from tests.helpers.live_run_probes import capturing_contexts
from tests.helpers.rule_slice import canonical_rows, surface
from tests.helpers.sli_recording import SCOPE, USER
from tests.helpers.sli_worksheet import Outcome


def run_live(acts: tuple[dict[str, Any], ...], run_id: str) -> Outcome:
    """The production path: release resolution, live_coordinate_run, its presentation.

    The coordinator's own marshalled context is captured and also run on the
    reference runner; both runners must agree. The line 21 presentation is
    the one the coordinator wrote.
    """
    with capturing_contexts() as captured, \
            tempfile.TemporaryDirectory(prefix="sli-track5-live-") as work:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(work) / "workspace"), repo_root=core_v1.ROOT, authoritative_acts=acts,
            workspace_revision=len(acts), run_scope=SCOPE, scope_user=USER,
            request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
            surface=core_v1.SURFACE, output_name="track5.json",
        )
        if outcome.refusal is not None or outcome.presentation_path is None:
            raise AssertionError(f"current core refused: {outcome.refusal!r}")
        model = json.loads(outcome.presentation_path.read_text("utf-8"))
    [context] = captured
    schemas = DerivationSchemas()
    forward, reference = run(context, schemas), run_reference(context, schemas)
    if surface(forward) != surface(reference):
        raise AssertionError("forward and reference runners disagree")
    assert outcome.publications is not None
    if canonical_rows(p.finding for p in outcome.publications) != canonical_rows(p.finding for p in forward.publications):
        raise AssertionError("the coordinator's publications differ from the forward runner's")
    return Outcome(forward, reference, model)
