"""Read the saved report and projection together for whole-return witnesses."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1


def saved_projection(
    acts: list[dict[str, Any]], run_id: str, *, subject_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=core_v1.ROOT, authoritative_acts=acts,
            workspace_revision=len(acts), run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=subject_id, request={"schema": "run-request.v1"}, run_id=run_id,
            governance_pins=[], surface=core_v1.SURFACE, output_name="out.json",
        )
        assert outcome.refusal is None
        assert outcome.presentation_path is not None and outcome.output_path is not None
        model = json.loads(outcome.presentation_path.read_text())
        report = json.loads(outcome.output_path.read_text())
    assert report["stop_reason"] == "saturated"
    return model, report
