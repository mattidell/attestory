"""Record an answer only once the person confirms what it would supersede.

A recorder stages its acts as usual, then asks this guard for the retractions
to commit with them. Both go in one ``append_batch``, so a supersession is
committed whole or not at all.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from packages.derivation.supersession import AdoptedPackage, preview_supersession, retraction_act
from packages.kernel import json_schema
from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import apply_act, companion_registry_in_force, project

SupersessionStep = Callable[[Sequence[dict[str, Any]], Sequence[dict[str, Any]]], list[dict[str, Any]]]


class SupersessionRequired(Exception):
    """The answers contradict the record and the confirmation does not match."""

    def __init__(self, preview: dict[str, Any]) -> None:
        super().__init__("recording this would supersede answers on record; confirm the preview")
        self.preview = preview


class _Trial(Exception):
    """Stops a trial save before its commit, carrying what it would supersede."""

    def __init__(self, preview: dict[str, Any]) -> None:
        super().__init__("trial save")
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


def previews_by_answer(
    adopted: AdoptedPackage, answers: Iterable[Any], save: Callable[[Any, SupersessionStep], object],
) -> dict[Any, dict[str, Any]]:
    """What saving each offered answer would supersede, before the person answers.

    ``save`` runs a recorder with the answer and the step it is given. The step
    stops the recorder where it would commit, so nothing is written. An answer
    that contradicts nothing on record is left out.
    """

    def trial(record: Sequence[dict[str, Any]], staged: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        raise _Trial(preview_supersession(record, adopted, staged))

    previews: dict[Any, dict[str, Any]] = {}
    for answer in answers:
        try:
            save(answer, trial)
        except _Trial as stopped:
            if stopped.preview["supersede"] or stopped.preview["not_retractable"]:
                previews[answer] = stopped.preview
        else:
            raise RuntimeError("the recorder did not run the supersession step")
    return previews


def question_previews(
    log: ActLog, adopted: AdoptedPackage, *, fact_type: str, keys: Mapping[str, str], actor: str, at: str,
) -> dict[Any, dict[str, Any]]:
    """``previews_by_answer`` for a question whose answers its fact type lists.

    An amount or a date has no list, so only its save can say what it
    replaces, and asking here is refused.
    """
    declared = [
        row for member in adopted.members
        for row in (member, *member.get("fact_types", ())) if row.get("id") == fact_type and "value_schema" in row
    ]
    if not declared:
        raise ValueError(f"the adopted package declares no fact type {fact_type!r}")
    schema = declared[-1]["value_schema"]
    listed = schema.get("enum") or [row["const"] for row in schema.get("oneOf", ()) if "const" in row] or [True, False]
    validator = json_schema.Validator(schema)
    offered = [value for value in listed if validator.is_valid(value)]
    if not offered:
        raise ValueError(f"{fact_type!r} does not list its answers")
    revision = log.read().revision

    def save(value: Any, step: SupersessionStep) -> object:
        return _record_answers(
            log, adopted, [Answer(fact_type, keys, value)], submission_id=f"supersession.trial.{uuid4().hex}",
            actor=actor, at=at, expected_revision=revision, step=step)

    return previews_by_answer(adopted, offered, save)


def record_answers_durably(
    log: ActLog, adopted: AdoptedPackage, *, answers: Sequence[Answer], submission_id: str,
    actor: str, at: str, expected_revision: int,
    revision: int | None = None, supersede: Sequence[str] | None = None,
) -> int:
    """Record plain input-question answers, and any confirmed supersession, in one save.

    A fact type the workspace has not adopted comes with the adopted package's
    bundle that declares it.
    """
    return _record_answers(
        log, adopted, answers, submission_id=submission_id, actor=actor, at=at, expected_revision=expected_revision,
        step=supersession_step(
            adopted, submission_id=submission_id, actor=actor, at=at, revision=revision, supersede=supersede))


def _record_answers(
    log: ActLog, adopted: AdoptedPackage, answers: Sequence[Answer], *, submission_id: str,
    actor: str, at: str, expected_revision: int, step: SupersessionStep,
) -> int:
    if not answers:
        raise ValueError("no answers to record")
    published = {member["publishes"] for member in adopted.members if "publishes" in member}
    for answer in answers:
        if answer.fact_type in published:
            raise ValueError(f"{answer.fact_type!r} is worked out by a rule, so it cannot be recorded as an answer")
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
    staged.extend(step(contents.acts, staged))
    return log.append_batch(staged, expected_revision=expected_revision)
