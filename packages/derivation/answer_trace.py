"""Follow a conflict side's pins down to the answers and evidence it stands on.

Shared by the supersession preview and the assumption projector, so both name
the same answers. A retractable answer is an asserted, non-numeric, unlocked
finding that is not a source-family member; anything else is evidence to change
at its source. A layered result is followed only through what decided it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from packages.derivation.rule_ast import Layered, parsed_rule
from packages.derivation.runner_parts.layered import _category, _combine
from packages.derivation.source_authority import SOURCE_COMPLETENESS_POSTURE
from packages.kernel.findings import FindingState

_POSTURES = ("tax.us.2025.posture.ordinary-defaults", SOURCE_COMPLETENESS_POSTURE)
_FILING_STATUS = "tax.us.2025.filing-status"


@dataclass(frozen=True)
class Trace:
    answers: tuple[str, ...]
    evidence: tuple[tuple[str, str, str], ...]  # (kind, source, finding_id)
    reached: frozenset[str]  # every asserted finding met on the way, row subjects included


def member_fact_types(resolved_members: Sequence[Mapping[str, Any]]) -> frozenset[str]:
    return frozenset(
        str(member["member_predicate"]["fact_type"])
        for member in resolved_members
        if str(member.get("schema", "")).startswith("source-family.")
        and isinstance(member.get("member_predicate"), Mapping)
    )


def _numeric(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, str):
        try:
            return Decimal(value).is_finite()
        except InvalidOperation:
            return False
    return isinstance(value, (int, float, Decimal))


def _deciding(
    layer: Layered, resolution: Mapping[str, Any], publications: Mapping[str, Mapping[str, Any]],
    state: FindingState,
) -> list[str]:
    """The findings a published layered value rests on, by the runner's own combiner."""
    items = {str(i["source"]): str(i["finding_id"]) for i in resolution["items"] if "finding_id" in i}
    if resolution["level"] == "shortcut":
        return [items[layer.node.id]]
    values: dict[str, Any] = {}
    groups: dict[str, list[str]] = {"qualifies": [], "fails": [], "unresolved": []}
    for child in layer.children:
        finding_id = items.get(child.source)
        if finding_id is None:
            continue
        found = publications.get(finding_id) or state.findings[finding_id]
        values[child.source] = found["value"]
        groups[_category(child, found["value"])].append(child.source)
    return [items[name] for name in _combine(layer, values, groups)[1]]


def trace(
    finding_ids: Sequence[str],
    *,
    publications: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    member_types: frozenset[str],
    rules: Mapping[str, Mapping[str, Any]],
) -> Trace:
    answers: set[str] = set()
    evidence: dict[str, tuple[str, str]] = {}
    reached: set[str] = set()
    memo: dict[str, bool] = {}

    def assert_leaf(finding_id: str) -> bool:
        record = state.findings[finding_id]
        fact_type = str(record["fact_id"]).partition("|")[0]
        if fact_type in _POSTURES:
            return False
        declared = state.fact_state.fact_types.get(fact_type)
        if _numeric(record["value"]):
            evidence[finding_id] = ("statement_amount", fact_type)
        elif fact_type in member_types:
            evidence[finding_id] = ("roster_member", fact_type)
        elif declared is not None and declared.supersession_policy == "locked":
            evidence[finding_id] = ("retraction_refused", fact_type)
        else:
            answers.add(finding_id)
        return True

    def follow(publication: Mapping[str, Any]) -> bool:
        resolution = publication.get("resolution")
        if isinstance(resolution, Mapping) and "node" in resolution:
            for pin in publication["pins"]:
                rule = rules.get(pin["id"])
                if rule is not None and "layered" in rule:
                    layer = parsed_rule(cast("dict[str, Any]", rule)).layered
                    assert layer is not None
                    return any([walk(fid) for fid in _deciding(layer, resolution, publications, state)])
        subject = str(publication.get("symbol", "")).partition("|")[2]
        # This result's own row, and the rows its inputs' results are about.
        about = {subject, *(
            str(publications[pin["id"]].get("symbol", "")).partition("|")[2]
            for pin in publication.get("pins") or () if pin["id"] in publications
        )} - {""}
        found, subjects = False, []
        for pin in publication.get("pins") or ():
            if pin.get("role") != "input":
                continue
            record = state.findings.get(pin["id"])
            if record is not None and record["fact_id"] in about:
                subjects.append(str(pin["id"]))
            else:
                found = walk(str(pin["id"])) or found
        reached.update(subjects)
        # A row's subject says who it is about. It decides only when nothing else does.
        return found or any([walk(fid) for fid in subjects])

    def walk(finding_id: str) -> bool:
        """True when an asserted leaf lies under ``finding_id``."""
        if finding_id in memo:
            return memo[finding_id]
        memo[finding_id] = False
        publication = publications.get(finding_id)
        if publication is None:
            if finding_id not in state.findings:
                return False
            reached.add(finding_id)
            memo[finding_id] = assert_leaf(finding_id)
        else:
            resolved_input = publication.get("resolved_input")
            if not (isinstance(resolved_input, Mapping) and resolved_input.get("origin") == "declared_default"):
                memo[finding_id] = follow(publication)
        return memo[finding_id]

    for finding_id in finding_ids:
        walk(finding_id)

    # The filing status says which questions apply. It decides only when nothing else does.
    status = {fid for fid in answers if str(state.findings[fid]["fact_id"]).partition("|")[0] == _FILING_STATUS}
    if evidence or answers - status:
        answers -= status

    amounts = [fid for fid, (kind, _) in evidence.items() if kind != "retraction_refused"]
    if len(amounts) > 1:
        evidence.update({fid: ("aggregate", evidence[fid][1]) for fid in amounts})
    if not answers and not evidence:
        # Nothing asserted underneath: the derived finding itself is the evidence.
        for finding_id in finding_ids:
            publication = publications.get(finding_id)
            if publication is not None:
                evidence[finding_id] = ("derived", str(publication["symbol"]))
    return Trace(
        answers=tuple(sorted(answers)),
        evidence=tuple(sorted((kind, source, fid) for fid, (kind, source) in evidence.items())),
        reached=frozenset(reached),
    )
