"""Act builders the reader surface and the return tests share.

``tests.helpers`` imports these from here. A helper does not import a test
module to record a statement, close a family, or finish a return.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from packages.kernel.facts import fact_id_for

USER = "demo.user.filer-1"
YEAR = "2025"
SCOPE_KEY = {"tax-year": YEAR, "subject": "demo.primary"}


def _act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.ug.act.{index:03d}",
        "kind": kind,
        "actor": USER,
        "at": f"2026-08-05T12:{index // 60:02d}:{index % 60:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _attested(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }


def _add(acts: list[dict[str, object]], kind: str, payload: dict[str, object]) -> None:
    acts.append(_act(len(acts), kind, payload))


def _introduce(acts: list[dict[str, object]], entity_id: str, kind: str) -> None:
    _add(acts, "entity-introduced", {
        "entity": {"schema": "entity.v1", "id": entity_id, "kind": kind, "label": "Synthetic"},
    })


def _assert(
    acts: list[dict[str, object]], finding_id: str, fact_type: str,
    keys: tuple[tuple[str, str], ...], value: object,
) -> None:
    fact_id = fact_id_for(fact_type, keys + (("tax-year", YEAR),))
    _add(acts, "assertion", {"finding": _attested(finding_id, fact_id, value)})


def _head(acts: list[dict[str, object]], family_id: str) -> str:
    """The family's current horizon in the base: its genesis (no transition yet)."""
    for row in acts:
        payload = cast(dict[str, Any], row["payload"])
        if row["kind"] == "horizon-genesis" and payload["family"]["id"] == family_id:
            return str(payload["horizon_id"])
    raise AssertionError(f"no horizon genesis for {family_id}")


def _transition(
    acts: list[dict[str, object]],
    family: tuple[str, str],
    predecessor: str,
    successor: str,
    finding_id: str,
    fact_type: str,
    keys: tuple[tuple[str, str], ...],
    value: object,
) -> str:
    fact_id = fact_id_for(fact_type, keys + (("tax-year", YEAR),))
    _add(
        acts,
        "member-transition",
        {
            "family": {"id": family[0], "version": family[1]},
            "scope": dict(SCOPE_KEY),
            "member": {"action": "assert", "finding": _attested(finding_id, fact_id, value)},
            "successor": {"id": successor, "predecessor": predecessor},
        },
    )
    return successor


def _close(acts: list[dict[str, object]], closure_fact: str, horizon: str, finding_id: str) -> None:
    _add(acts, "assertion", {"finding": _attested(
        finding_id, f"{closure_fact}|family-horizon={horizon},tax-year={YEAR}", True,
    )})


def _finish(
    acts: list[dict[str, object]],
    *,
    package_path: Path | None = None,
    package_version: str | None = None,
    release_path: Path | None = None,
    release_version: str | None = None,
    note: str,
    withhold: tuple[str, ...] = (),
) -> list[dict[str, object]]:
    """``acts`` made runnable on the current core, with its adoption appended.

    The package and release arguments are accepted for importers and ignored.
    The adoption is the current core. A non-empty ``acts`` written for a
    removed core is upgraded first. ``withhold`` names return-level answers
    the scenario leaves out on purpose.
    """
    del package_path, package_version, release_path, release_version
    from tests.helpers.current_core_upgrade import finish

    return cast(list[dict[str, object]], finish(acts, note=note, withhold=withhold, actor=USER))
