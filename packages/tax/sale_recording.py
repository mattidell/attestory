"""Record a sale once on the object-valued fact used by core v110."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from packages.kernel.act_log import ActLog, ActLogError, LogContents
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import package_in_force, project
from packages.kernel.horizons import current_horizon_id

CORE = ("tax.us.2025.package.core-calculations", "v110")
PREFIX = "tax.us.2025."
SALE_FAMILIES = {
    f"{PREFIX}{kind}-{term}-txn": {
        "id": f"{PREFIX}{kind}-{term}",
        "version": "v2" if kind == "f1099b.covered-w" else "v1",
    }
    for kind in ("f1099b.covered", "f1099b.covered-w", "f1099b.noncovered", "f8949.no1099b", "f1099b.code-b")
    for term in ("st", "lt")
}
_AMOUNT_QUESTIONS = {
    fact_type: (
        PREFIX + "input-question." + fact_type.removeprefix(PREFIX).removesuffix("-txn").replace(".", "-")
        + "-sale-amount",
        "box_1g_wash_sale_disallowed_amount" if ".covered-w-" in fact_type else "wash_disallowed",
    )
    for fact_type in SALE_FAMILIES if ".covered-" not in fact_type or ".covered-w-" in fact_type
}


@dataclass(frozen=True)
class SaleFieldTarget:
    fact_id: str
    field: str


def sale_field_target(question_group: Mapping[str, Any]) -> SaleFieldTarget:
    """Resolve a saved question's exact producer and answer identity to a sale field."""
    target = question_group["answerTarget"]
    fact_type = target["factTypeId"]
    producer = _AMOUNT_QUESTIONS.get(fact_type)
    if producer is None or target["factTypeVersion"] != "v1":
        raise ValueError("question does not target a sale amount")
    question_id, field = producer
    if {"id": question_id, "schema": "input-question.v1", "version": "v1"} not in question_group["producers"]:
        raise ValueError("question producer does not authorize this sale field")
    keys = tuple((key["name"], key["value"]) for key in target["identityKeys"])
    fact_id = fact_id_for(fact_type, keys)
    if target["factId"] != fact_id:
        raise ValueError("question target does not match the sale identity")
    return SaleFieldTarget(fact_id, field)


def _current_log(log: ActLog, revision: int) -> LogContents:
    contents = log.read()
    if contents.revision != revision:
        raise ActLogError("sale entry was opened at a different workspace revision")
    if package_in_force(contents.acts) != CORE:
        raise ActLogError("sale entry requires core v110")
    return contents


def _sale_finding(
    fact_id: str, value: Mapping[str, Any], submission_id: str, evidence_ids: Sequence[str],
) -> dict[str, Any]:
    if fact_id.partition("|")[0] not in SALE_FAMILIES:
        raise ValueError("enter amounts on the sale object")
    return {
        "schema": "finding.v2", "id": f"{submission_id}.sale", "fact_id": fact_id,
        "value": dict(value), "basis": "attested", "evidence_ids": list(evidence_ids),
    }


def record_sale(
    log: ActLog, *, fact_type: str, identity: Sequence[tuple[str, str]], value: Mapping[str, Any],
    scope: dict[str, str], submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Record a new or restored sale in one member transition at the current horizon."""
    if fact_type not in SALE_FAMILIES:
        raise ValueError("enter amounts on the sale object")
    contents = _current_log(log, expected_revision)
    state = project(contents.acts, log.registry)
    family = SALE_FAMILIES[fact_type]
    predecessor = current_horizon_id(state.horizon_state, family, scope)
    if predecessor is None:
        raise ActLogError("sale family has no current horizon in this scope")
    finding = _sale_finding(fact_id_for(fact_type, tuple(identity)), value, submission_id, evidence_ids)
    return log.append({
        "schema": "act.v1", "act_id": submission_id, "kind": "member-transition",
        "actor": actor, "at": at, "committed_against": expected_revision,
        "payload": {
            "family": family, "scope": scope, "member": {"action": "assert", "finding": finding},
            "successor": {"id": f"{submission_id}.horizon", "predecessor": predecessor},
        },
    }, expected_revision=expected_revision)


def _current_sale(log: ActLog, contents: LogContents, fact_id: str) -> dict[str, Any]:
    state = project(contents.acts, log.registry)
    current = [
        state.findings[fid] for fid in compute_currency(state).current_finding_ids
        if fid in state.findings and state.findings[fid]["fact_id"] == fact_id
    ]
    if len(current) != 1 or not isinstance(current[0]["value"], dict):
        raise ActLogError("amount correction needs exactly one current sale")
    return current[0]


def _append_correction(
    log: ActLog, *, fact_id: str, value: Mapping[str, Any], submission_id: str,
    actor: str, at: str, expected_revision: int, evidence_ids: Sequence[str],
) -> int:
    replacement = _sale_finding(fact_id, value, submission_id, evidence_ids)
    return log.append({
        "schema": "act.v1", "act_id": submission_id, "kind": "assertion",
        "actor": actor, "at": at, "committed_against": expected_revision,
        "payload": {"finding": replacement},
    }, expected_revision=expected_revision)


def correct_sale(
    log: ActLog, *, fact_id: str, value: Mapping[str, Any],
    submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Replace the current sale object while retaining its identity and history."""
    contents = _current_log(log, expected_revision)
    _current_sale(log, contents, fact_id)
    return _append_correction(
        log, fact_id=fact_id, value=value, submission_id=submission_id,
        actor=actor, at=at, expected_revision=expected_revision, evidence_ids=evidence_ids,
    )


def correct_sale_amount(
    log: ActLog, *, question_group: Mapping[str, Any], amount: int | float,
    submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Answer a linked amount question by superseding the same sale finding."""
    target = sale_field_target(question_group)
    contents = _current_log(log, expected_revision)
    sale = _current_sale(log, contents, target.fact_id)
    return _append_correction(
        log, fact_id=target.fact_id, value={**sale["value"], target.field: amount},
        submission_id=submission_id, actor=actor, at=at,
        expected_revision=expected_revision, evidence_ids=evidence_ids,
    )
