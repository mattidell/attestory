"""Member transitions, horizons, handover and claim refusals for findings.

These appliers fold the family-membership acts into ``FindingState``. They are
registered in ``findings._APPLIERS``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from packages.kernel import facts, horizons
from packages.kernel.findings import (
    MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM,
    FindingModelError,
    FindingRecord,
    FindingState,
    _CurrentLatticeHolder,
    _FindingRecords,
    _compute_view,
    _enforce_admission_invariants,
    _validate_finding,
)
from packages.kernel.schema_registry import SchemaRegistry


def _horizon_entity(citizen: dict[str, Any]) -> dict[str, Any]:
    """Project a horizon citizen into the fact lattice as an entity record.

    Closure fact types key on ``kernel.family-horizon`` with an ordinary
    entity key, so the lattice individuates one closure fact per horizon
    and succession displaces it through the existing individuation edge
    (ADR-0017 decision 5). The entity record is a projection of the same
    act, not a second store.
    """
    family = citizen["family"]
    return {
        "schema": facts.ENTITY_SCHEMA,
        "id": citizen["id"],
        "kind": horizons.HORIZON_ENTITY_KIND,
        "label": f"Membership horizon for {family['id']} {family['version']}",
    }


def _introduce_horizon_entity(
    entities: dict[str, facts.EntityLifecycle], citizen: dict[str, Any]
) -> None:
    if citizen["id"] in entities:
        raise FindingModelError(
            f"horizon id collides with an existing entity: {citizen['id']}"
        )
    entities[citizen["id"]] = facts.EntityLifecycle(
        entity=_horizon_entity(citizen), status="current"
    )


def apply_horizon_genesis(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    horizon_state = horizons.apply_genesis(state.horizon_state, payload, registry)
    entities = dict(state.fact_state.entities)
    citizen = horizon_state.horizons[payload["horizon_id"]].horizon
    _introduce_horizon_entity(entities, citizen)
    return state._transition(
        horizon_state=horizon_state,
        fact_state=state.fact_state.with_entities(entities),
    )


def apply_family_handover(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    """Atomic family-version handover: retire predecessor and introduce successor."""
    horizon_state, pred_id, succ_id = horizons.apply_handover(
        state.horizon_state, payload, registry
    )

    pred_entity = state.fact_state.entities.get(pred_id)
    if pred_entity is None or pred_entity.status != "current":
        raise horizons.HorizonModelError("predecessor horizon is not current")

    if succ_id in state.fact_state.entities:
        raise horizons.HorizonModelError("horizon id already recorded")

    entities = dict(state.fact_state.entities)
    successor_citizen = horizon_state.horizons[succ_id].horizon
    _introduce_horizon_entity(entities, successor_citizen)
    entities[pred_id] = facts.EntityLifecycle(
        entity=pred_entity.entity,
        status="superseded",
        successor_id=succ_id,
    )

    return state._transition(
        horizon_state=horizon_state,
        fact_state=state.fact_state.with_entities(entities),
    )


def _withdraw_member_fact(state: FindingState, fact_id: str) -> frozenset[str]:
    if fact_id in state.withdrawn_fact_ids:
        raise FindingModelError(f"member fact already withdrawn: {fact_id}")
    if not any(
        finding["fact_id"] == fact_id for finding in state.findings.values()
    ):
        raise FindingModelError(
            f"member removal names a fact with no recorded finding: {fact_id}"
        )
    return state.withdrawn_fact_ids | {fact_id}


def member_restoration_is_on_removal_lineage(
    state: FindingState, payload: dict[str, Any]
) -> bool:
    """Whether a member-transition's predecessor descends from its removal.

    Horizon predecessor links remain authoritative across a legitimate family
    handover. Historical unrelated-chain transitions are still foldable, but
    this predicate lets ActLog reject writing one and lets the fold retain the
    active withdrawal marker.
    """
    member = payload.get("member", {})
    action = member.get("action")
    if action not in ("assert", "reclassify"):
        return True
    finding = member.get("finding")
    if not isinstance(finding, dict):
        return True  # the normal act validator reports malformed payloads
    fact_id = finding.get("fact_id")
    if fact_id not in state.withdrawn_fact_ids:
        return True
    removal_horizon = state.withdrawal_horizons.get(fact_id)
    if removal_horizon is None:
        return False
    predecessor = payload.get("successor", {}).get("predecessor")
    if predecessor not in state.horizon_state.current_by_chain.values():
        # Let the ordinary horizon transition validator report unknown or
        # stale predecessors; this guard is specifically about a valid
        # predecessor from an unrelated current chain.
        return True
    seen: set[str] = set()
    while isinstance(predecessor, str) and predecessor not in seen:
        if predecessor == removal_horizon:
            return True
        seen.add(predecessor)
        lifecycle = state.horizon_state.horizons.get(predecessor)
        if lifecycle is None:
            return False
        predecessor = lifecycle.horizon.get("predecessor")
    return False


def apply_member_transition(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    return _apply_member_transition(state, payload, registry, None)


def _apply_member_transition(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None,
) -> FindingState:
    """One atomic membership transition: member half plus horizon successor.

    The horizon half is validated first, so every admission negative in
    the recorded corpus (missing genesis, replayed successor, wrong or
    future predecessor) rejects before the member half is examined. Any
    rejection raises out of this pure function, leaving neither member
    state nor horizon state changed (ADR-0017 decision 3).
    """
    horizon_state, predecessor_id = horizons.apply_transition(
        state.horizon_state, payload, registry
    )

    member = payload["member"]
    findings = _FindingRecords(state.findings)
    withdrawn = state.withdrawn_fact_ids
    withdrawal_horizons = dict(state.withdrawal_horizons)
    withdrawal_correspondence = state.withdrawal_correspondence
    touched_fact_ids: list[str] = []
    reclassified_withdrawn: frozenset[str] | None = None
    if member["action"] in ("assert", "reclassify"):
        finding = member["finding"]
        _validate_finding(state, finding, registry, lattice_holder)

        # SC-R2: A member-transition asserting a fact already in the family must be rejected.
        # Same-member value corrections belong on the ordinary assertion path instead.
        fact_id = finding["fact_id"]
        is_member = (
            any(f.fact_id == fact_id for f in state.findings.values())
            and fact_id not in state.withdrawn_fact_ids
        )
        if is_member:
            raise FindingModelError(
                f"transition asserting fact {fact_id} already in the family is rejected: "
                f"same-member correction belongs on the ordinary assertion path"
            )

        if member["action"] == "reclassify":
            # Validate the removed source against pre-transition membership.
            # In particular, restoring A cannot make an already-absent A
            # eligible to be removed again by the same reclassification.
            reclassified_withdrawn = _withdraw_member_fact(state, member["fact_id"])

        findings[finding["id"]] = FindingRecord(finding)
        if reclassified_withdrawn is not None:
            withdrawn = reclassified_withdrawn
        # Restore only on the removal's recorded horizon lineage. The prior
        # finding remains displaced by same-fact correction and cannot revive.
        if member_restoration_is_on_removal_lineage(state, payload):
            withdrawn = withdrawn - {fact_id}
            withdrawal_horizons.pop(fact_id, None)
        touched_fact_ids.append(fact_id)
    if member["action"] in ("remove", "reclassify"):
        if member["action"] == "remove":
            withdrawn = _withdraw_member_fact(state, member["fact_id"])
        withdrawal_horizons[member["fact_id"]] = payload["successor"]["id"]
        touched_fact_ids.append(member["fact_id"])
        corresponds_to_fact_id = member.get("corresponds_to_fact_id")
        if corresponds_to_fact_id is not None:
            withdrawal_correspondence = dict(withdrawal_correspondence)
            withdrawal_correspondence[member["fact_id"]] = corresponds_to_fact_id

    entities = dict(state.fact_state.entities)
    predecessor_lifecycle = entities.get(predecessor_id)
    if predecessor_lifecycle is None:
        raise FindingModelError(
            f"horizon {predecessor_id} has no projected entity record"
        )
    successor_citizen = horizon_state.horizons[payload["successor"]["id"]].horizon
    _introduce_horizon_entity(entities, successor_citizen)
    entities[predecessor_id] = facts.EntityLifecycle(
        entity=predecessor_lifecycle.entity,
        status="superseded",
        successor_id=payload["successor"]["id"],
    )

    new_state = state._transition(
        horizon_state=horizon_state,
        findings=findings,
        withdrawn_fact_ids=withdrawn,
        withdrawal_horizons=withdrawal_horizons,
        withdrawal_correspondence=withdrawal_correspondence,
        fact_state=state.fact_state.with_entities(entities),
    )
    _enforce_admission_invariants(new_state, registry, tuple(touched_fact_ids))
    return new_state


def _present_successor_claims(
    state: FindingState,
    migration: dict[str, Any],
    view: Any = None,
    lattice_holder: _CurrentLatticeHolder | None = None,
) -> tuple[dict[str, Any], ...]:
    """Build presented successor claims from then-current predecessor findings.

    Only the last current finding on each predecessor fact is an input.
    Open predecessor facts produce no claim. The user asserts the
    presented value; this function does not write a successor finding.

    "Then-current" is decided through the authoritative projection, not
    by mirroring one displacement root here and missing the rest: a
    predecessor fact's last recorded finding is a claim only if that
    finding's id is in the passed-in ``CurrencyView``'s
    ``current_finding_ids``. This function's own loop ranges over
    ``facts.facts_of(state.fact_state)`` -- the *current* lattice -- so
    the ``current_finding_ids`` check only ever runs for a fact still in
    that lattice; that single check covers correction (the corrected
    finding is superseded, never the input; the correction itself, if it
    is the last, is current and is the input), member withdrawal, and
    retraction alike, the same closure ``compute_currency`` walks for
    every other current-standing question in this module (ADR-0073
    Decision 5). Entity supersession is different in kind: superseding
    the keyed entity removes the fact itself from the lattice before this
    loop ever reaches it, so no claim is presented for it and no
    ``current_finding_ids`` check is ever consulted for it. A predecessor
    *type* already retired by an earlier migration is excluded the same
    way -- ``facts.apply_migration_adoption`` pops the type from
    ``fact_types`` entirely, so no fact of that type is generated for any
    later call; a migration cannot in any case re-name an already-retired
    predecessor (``facts.apply_migration_adoption`` refuses it), and this
    function itself runs before *its own* migration's predecessor types
    are retired, so the fact is still present in the lattice for the
    check above. ``view`` lets ``apply_migration_adoption`` compute
    one shared view and thread it to both this function and the sibling
    resolution guard, rather than each recomputing or reimplementing the
    projection; omitting it computes one fresh for this exact ``state``.

    A withdrawn or retracted predecessor's own true, last-recorded value
    is still separately checked for zero-ness by
    ``_refuse_unresolved_nonzero_noncurrent_predecessors`` -- neither
    withdrawal nor retraction exempts a nonzero claim from that check on
    its own; it only ever matters for a claim whose value was already
    genuinely zero.
    """
    if view is None:
        view = _compute_view(state)
    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    claims: list[dict[str, Any]] = []
    last_by_fact: dict[str, FindingRecord] = {}
    for finding in state.findings.values():
        last_by_fact[finding.fact_id] = finding
    successor_by_predecessor = {
        pair["predecessor"]: pair["successor"] for pair in migration["pairs"]
    }
    for fact in lattice.values():
        successor_id = successor_by_predecessor.get(fact.fact_type_id)
        if successor_id is None:
            continue
        current_finding = last_by_fact.get(fact.fact_id)
        if current_finding is None:
            continue
        if current_finding["id"] not in view.current_finding_ids:
            # The last recorded finding on this predecessor fact is not
            # current -- withdrawn, retracted, or otherwise displaced --
            # so it is not a then-current claim and is never presented.
            continue
        claims.append(
            {
                "predecessor_finding_id": current_finding["id"],
                "predecessor_fact_id": fact.fact_id,
                "successor_fact_type_id": successor_id,
                "successor_fact_id": facts.fact_id_for(successor_id, fact.keys),
                "proposed_value": current_finding["value"],
                "migration_id": migration["id"],
            }
        )
    return tuple(claims)


def _is_zero_value(value: Any) -> bool:
    """True only for a value that unambiguously means "no live claim".

    A value this function cannot parse as a number is treated as *not*
    zero -- refusing an unresolved-looking claim is the safe default,
    never silently letting an unparseable value through. This is one of
    two independent ways a predecessor claim resolves before migration
    (the other is a predecessor's answer no longer being live at all --
    withdrawal or retraction, checked through the currency projection in
    ``_present_successor_claims`` -- ``_is_zero_value`` never stands in
    for that, since a claim that is truly nonzero must never be asserted
    as zero to unblock migration; see ``_refuse_unresolved_nonzero_claims``).
    """
    if isinstance(value, bool):
        return value is False
    try:
        return Decimal(str(value)) == 0
    except (InvalidOperation, ValueError, TypeError):
        return False


def _refuse_unresolved_nonzero_claims(
    migration: dict[str, Any], claims: tuple[dict[str, Any], ...], registry: SchemaRegistry
) -> None:
    """Enforce an opt-in, registry-declared ``resolved-required`` resolution
    policy for this migration id (ADR-0072 Decision 4). Resolution for a
    nonzero predecessor claim is a genuinely-zero correction, or a
    withdrawal whose claim was already genuinely zero -- never a
    withdrawal alone for a claim that is still nonzero.

    Without this, adoption presents a claim for a then-current predecessor
    finding and immediately retires the predecessor type -- a real, live
    legacy value would be presented (never written) but no longer
    contribute to any computation, discarded with no refusal and no trace.

    A ``resolved-required`` migration id instead refuses adoption outright
    while any predecessor claim remains live and nonzero. ``claims`` (built
    by ``_present_successor_claims``) already omits any predecessor
    finding that is not current under the authoritative projection -- so
    a claim reaching this function was never withdrawn or retracted; a
    withdrawn or retracted predecessor's own nonzero value is separately
    checked by ``_refuse_unresolved_nonzero_noncurrent_predecessors``,
    which this function does not duplicate. The one currently accepted way
    to resolve a live, nonzero legacy claim before adoption is a
    same-identity correction to a genuinely zero value -- the fact type's
    own declared ``supersession.policy: "free"`` (as ADR-0072's
    amount-collision resolution already uses) -- valid only when the
    amount genuinely became zero (e.g. a data-entry correction), never to
    paper over a claim that is still true. A member-transition withdrawal
    or a retraction, with or without a named ``corresponds_to_fact_id``,
    does not resolve a live, nonzero claim: see
    ``_refuse_unresolved_nonzero_noncurrent_predecessors``, which refuses
    that shape unconditionally.

    The policy is declared on ``registry.migration_resolution_policies``
    (a domain loader populates the map, mirroring
    ``companion_presence_pairs`` / ``declaration_signal_contradictions``),
    never hardcoded to a migration or fact-type id in this generic kernel
    mechanism -- a migration id absent from the map keeps today's
    unconditional-adoption behavior.
    """
    if registry.migration_resolution_policies.get(migration["id"]) != "resolved-required":
        return
    unresolved = sorted(
        claim["predecessor_fact_id"]
        for claim in claims
        if not _is_zero_value(claim["proposed_value"])
    )
    if unresolved:
        raise FindingModelError(
            f"migration {migration['id']}: {MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM} -- "
            "adoption refused: unresolved legacy claim(s) would be discarded "
            "by this migration (never carried forward as a computation "
            "input). A nonzero legacy claim blocks migration; the only "
            "currently accepted resolution is a same-identity correction to "
            "a genuinely zero value via the predecessor fact type's own "
            "declared supersession policy. Withdrawing the claim does not "
            "resolve it -- it must already be zero. Never assert zero for a "
            f"claim that is still true: {', '.join(unresolved)}"
        )


def _refuse_unresolved_nonzero_noncurrent_predecessors(
    state: FindingState,
    migration: dict[str, Any],
    registry: SchemaRegistry,
    view: Any = None,
    lattice_holder: _CurrentLatticeHolder | None = None,
) -> None:
    """One coherent rule for a predecessor fact, still present in the
    current lattice, whose last-recorded finding has stopped being
    current under a ``resolved-required`` migration: it blocks adoption
    if and only if its own true, last-recorded value is still nonzero.

    Both this function and ``_present_successor_claims`` range over
    ``facts.facts_of(state.fact_state)`` -- the *current* lattice, not
    the full historical one. Every predecessor fact this predicate can
    reach is therefore still an entry in that lattice; only how its last
    finding stopped being current varies, and the predicate is
    indifferent to that: a live answer, a member-withdrawn answer, and a
    retracted answer are all covered by the same check, because all
    three leave the fact itself in the current lattice with a
    last-recorded finding that is no longer in ``view.current_finding_ids``.

    Entity succession is different in kind and is *not* covered here:
    superseding the keyed entity removes the fact itself from
    ``facts.facts_of`` (the lattice projects from current entities), so
    a fact on a superseded entity never reaches this function's loop at
    all -- it is not withdrawal, not retraction, and this function makes
    no claim about it one way or the other. ADR-0072's open owner-held
    question (``docs/phases/engine-breadth/engine-breadth-roadmap.md``) is precisely whether
    a genuine representation-transfer adjudication act should exist for
    that case; this function does not approximate one.

    ADR-0072 Decision 4 is stated in value, not mechanism: a live or
    withdrawn predecessor whose true last value is nonzero always blocks;
    a genuinely zero predecessor migrates freely; the only accepted
    resolution is a same-identity correction to a genuinely zero value.
    Retraction is a third way a predecessor's answer stops being live
    without leaving the lattice, and it no more resolves a nonzero claim
    than withdrawal does -- so the predicate here is exactly "this
    predecessor fact's last recorded finding is not current, and its
    true last value is nonzero", read through the same ``CurrencyView``
    ``_present_successor_claims`` uses (``view`` lets
    ``apply_migration_adoption`` share one computation across both;
    omitting it computes one fresh for this exact ``state``). A
    *corrected* fact's last finding is the correction itself, which is
    current, so this predicate never fires for ordinary correction -- a
    nonzero corrected value is instead caught by
    ``_refuse_unresolved_nonzero_claims``, the live-claim guard, exactly
    as before this rule existed.

    This subsumes what a withdrawal-only version of this rule checked, and
    a real, current ``corresponds_to_fact_id`` (act-member-transition.v3)
    named by a withdrawal is never checked or consulted, regardless of
    value: the predecessor fact type carries no obligation, payer, or
    report identity anywhere in its own declared identity keys for any
    correspondence to be checked against, so a real, current, but
    domain-wrong correspondence could otherwise let migration admit and
    publish a known-wrong result, and a withdrawn or retracted predecessor
    whose value is already genuinely zero must never be refused merely for
    omitting an irrelevant "replacement" for a computational role that
    never existed. No correspondence is required, checked, or consulted
    for any withdrawal or retraction, regardless of value. The only
    currently accepted way to resolve a live, withdrawn, or retracted
    nonzero legacy claim -- for a fact still in the current lattice -- is
    a same-identity correction to a genuinely zero value (see
    ``_refuse_unresolved_nonzero_claims``).
    """
    if registry.migration_resolution_policies.get(migration["id"]) != "resolved-required":
        return
    if view is None:
        view = _compute_view(state)
    predecessor_types = {pair["predecessor"] for pair in migration["pairs"]}
    lattice = (
        facts.facts_of(state.fact_state)
        if lattice_holder is None
        else lattice_holder.for_state(state.fact_state)
    )
    last_by_fact: dict[str, FindingRecord] = {}
    for finding in state.findings.values():
        last_by_fact[finding.fact_id] = finding
    unresolved = sorted(
        fact.fact_id
        for fact in lattice.values()
        if fact.fact_type_id in predecessor_types
        and fact.fact_id in last_by_fact
        and last_by_fact[fact.fact_id]["id"] not in view.current_finding_ids
        and not _is_zero_value(last_by_fact[fact.fact_id]["value"])
    )
    if unresolved:
        raise FindingModelError(
            f"migration {migration['id']}: {MIGRATION_UNRESOLVED_PREDECESSOR_CLAIM} -- "
            "adoption refused: withdrawn or retracted predecessor fact(s) "
            "still carry a true, nonzero historical value. A nonzero "
            "legacy claim blocks migration whether it is live, withdrawn, "
            "or retracted, and whether or not a withdrawal named a "
            "corresponds_to_fact_id -- no accepted mechanism can check a "
            "claimed representation transfer against anything, since the "
            "predecessor fact type carries no obligation, payer, or report "
            "identity. The only currently accepted resolution is a "
            "same-identity correction to a genuinely zero value via the "
            f"predecessor fact type's own declared supersession policy: "
            f"{', '.join(unresolved)}"
        )


def apply_migration_adoption(
    state: FindingState, payload: dict[str, Any], registry: SchemaRegistry
) -> FindingState:
    return _apply_migration_adoption(state, payload, registry, None)


def _apply_migration_adoption(
    state: FindingState,
    payload: dict[str, Any],
    registry: SchemaRegistry,
    lattice_holder: _CurrentLatticeHolder | None,
) -> FindingState:
    """Adopt a migration artifact: retire named types, present claims."""
    migration = payload["migration"]
    registry.validate_declared(migration)
    view = _compute_view(state)
    claims = _present_successor_claims(state, migration, view, lattice_holder)
    _refuse_unresolved_nonzero_claims(migration, claims, registry)
    _refuse_unresolved_nonzero_noncurrent_predecessors(
        state, migration, registry, view, lattice_holder
    )
    new_fact_state = facts.apply_migration_adoption(
        state.fact_state, payload, registry
    )
    return state._transition(
        fact_state=new_fact_state,
        presented_successor_claims=state.presented_successor_claims + claims,
    )
