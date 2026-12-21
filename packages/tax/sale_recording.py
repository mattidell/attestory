"""Record a sale once on the object-valued fact used by the sale-only cores (v110 and later)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from packages.kernel.act_log import ActLog, ActLogError, LogContents
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState, apply_act, companion_registry_in_force, package_in_force, project
from packages.kernel.horizons import current_horizon_id
from packages.tax import core
from packages.tax.loader import SALE_ONLY_CORES, _pinned_family

CORE = core.CORE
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
BOX_1G_FLAG = "box_1g_wash_sale_adjustment"
_FLAG_QUESTIONS = {
    PREFIX + f"f1099b.covered-w-{term}-txn": PREFIX + f"input-question.f1099b-covered-w-{term}-box-1g-flag"
    for term in ("st", "lt")
}


def sale_flag_question(fact_type: str) -> str | None:
    return _FLAG_QUESTIONS.get(fact_type)


def is_sale_flag_producer(fact_type: str, producer: Mapping[str, Any]) -> bool:
    question = sale_flag_question(fact_type)
    return question is not None and producer == {"id": question, "schema": "input-question.v1", "version": "v1"}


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
    producers = question_group["producers"]
    if len(producers) != 1:
        raise ValueError("question must have one sale field producer")
    if is_sale_flag_producer(fact_type, producers[0]):
        field = BOX_1G_FLAG
    elif producers[0] != {"id": question_id, "schema": "input-question.v1", "version": "v1"}:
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
    if package_in_force(contents.acts) not in SALE_ONLY_CORES:
        raise ActLogError("sale entry requires a sale-only core (v110 or later)")
    return contents


def _sale_finding(
    fact_id: str, value: Mapping[str, Any], submission_id: str, evidence_ids: Sequence[str],
) -> dict[str, Any]:
    if fact_id.partition("|")[0] not in SALE_FAMILIES:
        raise ValueError("enter amounts on the sale object")
    return {
        "schema": "finding.v1", "id": f"{submission_id}.sale", "fact_id": fact_id,
        "value": dict(value), "basis": "attested", "evidence_ids": list(evidence_ids),
    }


def _validate_sale(
    state: FindingState, registry: Any, *, fact_id: str, value: Mapping[str, Any], action: str,
) -> None:
    """Refuse a sale its family's declared member constraints or identity exclusivity forbid.

    Recording and correcting both call this, so neither accepts what the other refuses.
    """
    from packages.derivation.declarative_validation import Evaluator, identity_tuple

    family = SALE_FAMILIES[fact_id.partition("|")[0]]
    declaration = _pinned_family({}, family["id"], family["version"], registry)
    if declaration is None:
        raise ActLogError("sale family declaration is absent")
    violations = Evaluator().evaluate_member(declaration.get("member_constraints", []), value)
    if violations:
        raise ActLogError(f"{action} violates " + ", ".join(sorted({item.block_code for item in violations})))
    for rule in declaration.get("identity_exclusivity", []):
        other = rule["incompatible_family"]
        counterpart = _pinned_family({}, other["id"], other["version"], registry)
        if counterpart is None:
            raise ActLogError("incompatible sale family declaration is absent")
        counterpart_type = counterpart["member_predicate"]["fact_type"]
        components = rule["components"]
        identity = identity_tuple(fact_id=fact_id, member_value=value, components=components)
        current_ids = compute_currency(state).current_finding_ids
        for fid in current_ids:
            finding = state.findings.get(fid)
            if (finding and finding["fact_id"].partition("|")[0] == counterpart_type
                    and identity_tuple(fact_id=finding["fact_id"], member_value=finding["value"],
                                       components=components) == identity):
                raise ActLogError(f"{action} violates IDENTITY_EXCLUSIVITY_COLLISION")


def record_sale(
    log: ActLog, *, fact_type: str, identity: Sequence[tuple[str, str]], value: Mapping[str, Any],
    scope: dict[str, str], submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Record a new or restored sale in one member transition at the current horizon.

    Refuses what ``correct_sale`` refuses: the family's member constraints and identity exclusivity.
    """
    if fact_type not in SALE_FAMILIES:
        raise ValueError("enter amounts on the sale object")
    contents = _current_log(log, expected_revision)
    state = project(contents.acts, log.registry)
    family = SALE_FAMILIES[fact_type]
    predecessor = current_horizon_id(state.horizon_state, family, scope)
    if predecessor is None:
        raise ActLogError("sale family has no current horizon in this scope")
    fact_id = fact_id_for(fact_type, tuple(identity))
    finding = _sale_finding(fact_id, value, submission_id, evidence_ids)
    act = {
        "schema": "act.v1", "act_id": submission_id, "kind": "member-transition",
        "actor": actor, "at": at, "committed_against": expected_revision,
        "payload": {
            "family": family, "scope": scope, "member": {"action": "assert", "finding": finding},
            "successor": {"id": f"{submission_id}.horizon", "predecessor": predecessor},
        },
    }
    # Schema validation first, then the declared checks, in the order correction uses.
    registry = companion_registry_in_force(contents.acts, log.registry)
    apply_act(state, act, registry)
    _validate_sale(state, registry, fact_id=fact_id, value=value, action="sale entry")
    return log.append(act, expected_revision=expected_revision)


def _current_sale(log: ActLog, contents: LogContents, fact_id: str) -> tuple[FindingState, dict[str, Any]]:
    state = project(contents.acts, log.registry)
    current = [
        state.findings[fid] for fid in compute_currency(state).current_finding_ids
        if fid in state.findings and state.findings[fid]["fact_id"] == fact_id
    ]
    if len(current) != 1 or not isinstance(current[0]["value"], dict):
        raise ActLogError("amount correction needs exactly one current sale")
    return state, current[0].to_json()


def _append_correction(
    log: ActLog, contents: LogContents, state: FindingState, *, fact_id: str, value: Mapping[str, Any], submission_id: str,
    actor: str, at: str, expected_revision: int, evidence_ids: Sequence[str],
) -> int:
    replacement = _sale_finding(fact_id, value, submission_id, evidence_ids)
    act = {
        "schema": "act.v1", "act_id": submission_id, "kind": "assertion",
        "actor": actor, "at": at, "committed_against": expected_revision,
        "payload": {"finding": replacement},
    }
    registry = companion_registry_in_force(contents.acts, log.registry)
    apply_act(state, act, registry)
    _validate_sale(state, registry, fact_id=fact_id, value=value, action="sale correction")
    return log.append(act, expected_revision=expected_revision)


def correct_sale(
    log: ActLog, *, fact_id: str, value: Mapping[str, Any],
    submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Replace the current sale object while retaining its identity and history."""
    contents = _current_log(log, expected_revision)
    state, _sale = _current_sale(log, contents, fact_id)
    return _append_correction(
        log, contents, state, fact_id=fact_id, value=value, submission_id=submission_id,
        actor=actor, at=at, expected_revision=expected_revision, evidence_ids=evidence_ids,
    )


def correct_sale_amount(
    log: ActLog, *, question_group: Mapping[str, Any], amount: int | float,
    submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Answer a linked amount question by superseding the same sale finding."""
    target = sale_field_target(question_group)
    if target.field == BOX_1G_FLAG:
        raise ValueError("this sale question requires a yes or no answer")
    return correct_sale_field(
        log, question_group=question_group, value=amount, submission_id=submission_id,
        actor=actor, at=at, expected_revision=expected_revision, evidence_ids=evidence_ids,
    )


def correct_sale_field(
    log: ActLog, *, question_group: Mapping[str, Any], value: str | int | float,
    submission_id: str, actor: str, at: str, expected_revision: int,
    evidence_ids: Sequence[str] = (),
) -> int:
    """Supersede the sale after validating the field answer in the whole object."""
    target = sale_field_target(question_group)
    contents = _current_log(log, expected_revision)
    state, sale = _current_sale(log, contents, target.fact_id)
    return _append_correction(
        log, contents, state, fact_id=target.fact_id, value={**sale["value"], target.field: value},
        submission_id=submission_id, actor=actor, at=at,
        expected_revision=expected_revision, evidence_ids=evidence_ids,
    )
