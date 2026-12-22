"""One resolution item, and the two sides of a recorded layered conflict."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from packages.derivation.answer_trace import trace
from packages.kernel.findings import FindingState


def _recorded_value(
    finding_id: str, publications_by_id: Mapping[str, Mapping[str, Any]], state: FindingState,
) -> tuple[bool, Any]:
    pub = publications_by_id.get(finding_id)
    if pub is not None and "value" in pub:
        return True, pub["value"]
    finding = state.findings.get(finding_id)
    if finding is not None and "value" in finding:
        return True, finding["value"]
    return False, None


def resolution_item(
    source: str,
    *,
    descriptions: Mapping[str, str],
    finding_id: str | None = None,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
) -> dict[str, Any]:
    out: dict[str, Any] = {"source": source}
    if source in descriptions:
        out["description"] = descriptions[source]
    if finding_id is not None:
        out["findingId"] = finding_id
        has_val, val = _recorded_value(finding_id, publications_by_id, state)
        if has_val:
            out["value"] = val
    return out


def build_conflict(
    conflict: Mapping[str, Any],
    *,
    descriptions: Mapping[str, str],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    member_types: frozenset[str],
    rules: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    def item(source: str, finding_id: str) -> dict[str, Any]:
        return resolution_item(
            source, descriptions=descriptions, finding_id=finding_id,
            publications_by_id=publications_by_id, state=state,
        )

    def answers(side: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        found = trace(
            [str(row["finding_id"]) for row in side], publications=publications_by_id,
            state=state, member_types=member_types, rules=rules,
        )
        if found.evidence:
            return []
        return [item(str(state.findings[fid]["fact_id"]).partition("|")[0], fid) for fid in found.answers]

    shortcut = conflict["shortcut"]
    out: dict[str, Any] = {
        "shortcut": item(str(shortcut["source"]), str(shortcut["finding_id"])),
        "children": [item(str(c["source"]), str(c["finding_id"])) for c in conflict["children"]],
    }
    supersedes = {
        key: rows for key, rows in (
            ("keepingShortcut", answers(conflict["children"])),
            ("keepingChildren", answers([shortcut])),
        ) if rows
    }
    if supersedes:
        out["supersedes"] = supersedes
    return out
