"""Coordinator runs for the borrowing-recording witness and the duplicate probe.

The calculation module keeps this call out of its own source so the fast-lane
cases are not marked live with it. The witness and the probe are marked live
themselves.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface
from tests import core_v1

_ROOT = Path(__file__).resolve().parents[2]


def run_mortgage_coordinator(
    workspace: Path, acts: Sequence[dict[str, Any]], run_id: str, output_name: str, *,
    workspace_revision: int, scope_user: str = "demo.user.filer-1",
    scope: dict[str, str] | None = None, surface: Any | None = None,
) -> Any:
    """One coordinator run for a mortgage live witness.

    ``workspace`` is the capability directory. The witness names its input path.
    """
    return live_coordinate_run(
        WorkspaceCapability(workspace), repo_root=_ROOT,
        authoritative_acts=list(acts), workspace_revision=workspace_revision,
        run_scope=scope if scope is not None else {"jurisdiction": "us", "year": "2025"},
        scope_user=scope_user,
        request={"schema": "run-request.v1"}, run_id=run_id,
        governance_pins=[], surface=surface if surface is not None else core_v1.SURFACE,
        output_name=output_name,
    )


def run_borrowing_recording(
    tmp: str, acts: Sequence[dict[str, Any]], run_id: str, output_name: str, *,
    workspace_revision: int, capability: str,
) -> Any:
    """One coordinator run over the recorded borrowing acts."""
    return live_coordinate_run(
        WorkspaceCapability(Path(tmp) / capability), repo_root=_ROOT,
        authoritative_acts=list(acts), workspace_revision=workspace_revision,
        run_scope={"jurisdiction": "us", "year": "2025"}, scope_user="demo.user.filer-1",
        request={"schema": "run-request.v1"}, run_id=run_id,
        governance_pins=[], surface=PublicationSurface(core_v1.RELEASE.parent, core_v1.REGISTRY, core_v1.CONTENT),
        output_name=output_name,
    )
