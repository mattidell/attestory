"""Record a whole return posture as one correctable, year-keyed assertion."""

from __future__ import annotations

from typing import Any, Mapping

from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import apply_act, companion_registry_in_force, project
from packages.tax.loader import _load_bundle

ORDINARY_DEFAULTS = "tax.us.2025.posture.ordinary-defaults"
SOURCE_COMPLETENESS = "tax.us.2025.posture.source-completeness"


def set_posture(
    log: ActLog, *, posture: str, default: str, overrides: Mapping[str, str],
    submission_id: str, actor: str, at: str, expected_revision: int,
) -> int:
    """Replace all settings, adopting the vocabulary on first use in the same save.

    The scope map gives each scope one value. The adopted fact type checks
    the settings and scope vocabulary before any act is committed.
    """
    if posture not in (ORDINARY_DEFAULTS, SOURCE_COMPLETENESS):
        raise ValueError("unknown workspace posture")
    contents = log.read()
    if contents.revision != expected_revision:
        raise ActLogError("stale revision for posture change")
    registry = companion_registry_in_force(contents.acts, log.registry)
    state = project(contents.acts, registry)
    acts: list[dict[str, Any]] = []

    def stage(kind: str, act_id: str, payload: dict[str, Any]) -> None:
        nonlocal state
        act = {
            "schema": "act.v1", "act_id": act_id, "kind": kind, "actor": actor, "at": at,
            "committed_against": expected_revision + len(acts), "payload": payload,
        }
        state = apply_act(state, act, registry)
        acts.append(act)

    if posture not in state.fact_state.fact_types:
        stage("bundle-adoption", f"{submission_id}.bundle", {
            "bundle": _load_bundle("workspace-posture.bundle.json", registry),
        })
    stage("assertion", submission_id, {"finding": {
        "schema": "finding.v1", "id": f"{submission_id}.posture",
        "fact_id": fact_id_for(posture, (("tax-year", "2025"),)),
        "value": {"default": default, "overrides": [
            {"scope": scope, "value": value} for scope, value in sorted(overrides.items())
        ]},
        "basis": "attested", "evidence_ids": [],
    }})
    return log.append_batch(acts, expected_revision=expected_revision)
