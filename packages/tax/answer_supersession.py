"""Record an answer only once the person confirms what it would supersede.

A recorder stages its acts as usual, then asks this guard for the retractions
to commit with them. Both go in one ``append_batch``, so a supersession is
committed whole or not at all.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from packages.derivation.supersession import AdoptedPackage, preview_supersession, retraction_act
from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import apply_act, companion_registry_in_force, project

SupersessionStep = Callable[[Sequence[dict[str, Any]], Sequence[dict[str, Any]]], list[dict[str, Any]]]


class SupersessionRequired(Exception):
    """The answers contradict the record and the confirmation does not match."""

    def __init__(self, preview: dict[str, Any]) -> None:
        super().__init__("recording this would supersede answers on record; confirm the preview")
        self.preview = preview


@dataclass(frozen=True)
class Answer:
    fact_type: str
    keys: Mapping[str, str]
    value: Any


def supersession_step(
    adopted: AdoptedPackage, *, submission_id: str, actor: str, at: str,
    revision: int | None = None, supersede: Sequence[str] | None = None,
) -> SupersessionStep:
    """The step a recorder runs before its commit.

    A submission that conflicts with the record is accepted only when
    ``revision`` and ``supersede`` equal the preview's revision and finding ids.
    """

    def step(record: Sequence[dict[str, Any]], staged: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        preview = preview_supersession(record, adopted, staged)
        expected = [row["finding_id"] for row in preview["supersede"]]
        unconfirmed = revision is None and supersede is None
        matches = revision == preview["workspace_revision"] and sorted(supersede or ()) == expected
        if preview["not_retractable"] or not (matches or (unconfirmed and not expected)):
            raise SupersessionRequired(preview)
        first = len(record) + len(staged)
        return [
            retraction_act(
                first + offset, finding_id, act_id=f"{submission_id}.supersede.{offset}", actor=actor, at=at,
            )
            for offset, finding_id in enumerate(expected)
        ]

    return step


def record_answers_durably(
    log: ActLog, adopted: AdoptedPackage, *, answers: Sequence[Answer], submission_id: str,
    actor: str, at: str, expected_revision: int,
    revision: int | None = None, supersede: Sequence[str] | None = None,
) -> int:
    """Record plain input-question answers, and any confirmed supersession, in one save.

    A fact type the workspace has not adopted comes with the adopted package's
    bundle that declares it.
    """
    if not answers:
        raise ValueError("no answers to record")
    contents = log.read()
    if contents.revision != expected_revision:
        raise ActLogError("stale revision for answers")
    registry = companion_registry_in_force(contents.acts, log.registry)
    state = project(contents.acts, registry)
    staged: list[dict[str, Any]] = []

    def stage(kind: str, act_id: str, payload: dict[str, Any]) -> None:
        nonlocal state
        act = {
            "schema": "act.v1", "act_id": act_id, "kind": kind, "actor": actor, "at": at,
            "committed_against": expected_revision + len(staged), "payload": payload,
        }
        state = apply_act(state, act, registry)
        staged.append(act)

    for index, answer in enumerate(answers):
        if answer.fact_type not in state.fact_state.fact_types:
            bundle = next((
                member for member in adopted.members
                if any(row.get("id") == answer.fact_type for row in member.get("fact_types", ()))
            ), None)
            if bundle is None:
                raise ValueError(f"the adopted package declares no fact type {answer.fact_type!r}")
            stage("bundle-adoption", f"{submission_id}.bundle.{index}", {"bundle": bundle})
        declaration = state.fact_state.fact_types[answer.fact_type]
        stage("assertion", f"{submission_id}.answer.{index}", {"finding": {
            "schema": "finding.v1", "id": f"{submission_id}.finding.{index}",
            "fact_id": fact_id_for(answer.fact_type, tuple(sorted(answer.keys.items()))),
            "value": answer.value, "basis": "elective" if declaration.nature == "elective" else "attested",
            "evidence_ids": [],
        }})
    step = supersession_step(
        adopted, submission_id=submission_id, actor=actor, at=at, revision=revision, supersede=supersede,
    )
    staged.extend(step(contents.acts, staged))
    return log.append_batch(staged, expected_revision=expected_revision)
