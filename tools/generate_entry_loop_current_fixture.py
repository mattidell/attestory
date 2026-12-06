"""Generate the synthetic W-2 entry seed on the current core, Box 1 left open.

The seed starts from one committed reference-output input: the synthetic
wages-only return ``demo/coverage/wages-50000`` in
``tests/fixtures/reference_outputs/inputs.json.xz``. Those inputs are
version-free; ``tools.reference_outputs.materialize`` makes them runnable on
the tree that is checked out (current bundles, family pins, finding schema and
the adoption of the canonical core and release). Before materializing, this
tool

- renames the W-2 employer and slip to the entry loop's synthetic identities,
- drops the W-2 Box 1 member and the W-2 source closure, so Box 1 is the one
  open question,
- starts the W-2 family at the entry loop's predecessor horizon,
- adds the synthetic W-2 evidence the browser contribution cites, and
- answers the two spouse identification questions the current core asks on
  every return (Schedule 8812 and the credit for other dependents), so that
  once Box 1 is entered no report row is left blocked.

Write one act per line as
``json.dumps(act, sort_keys=True, separators=(",", ":"))`` followed by a
newline. The production entry runtime reads only the generated JSONL fixture;
it never imports this tool. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from packages.derivation.entry_loop import (
    CURRENT_CORE_ENTRY_FIXTURE,
    CURRENT_SEED_PROFILE,
    ENTRY_CORE_PROFILES,
    ENTRY_RUN_SCOPES,
    W2_EVIDENCE_ID,
    W2_PREDECESSOR,
)
from packages.tax.core import CORE
from tools.reference_outputs import load_inputs, materialize


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / CURRENT_CORE_ENTRY_FIXTURE
SOURCE_RETURN = "demo/coverage/wages-50000"
W2_EMPLOYER_IN_SOURCE = "demo.cgd.t2.employer"
W2_SLIP_IN_SOURCE = "demo.cgd.t2.w2"
W2_EMPLOYER_FOR_ENTRY = "demo.presentation-l2.employer"
W2_SLIP_FOR_ENTRY = "demo.presentation-l2.w2"
W2_FAMILY = "tax.us.2025.w2"
W2_CLOSURE = "tax.us.2025.w2.source-closure|"
W2_BOX1 = "tax.us.2025.w2.box1-wages|"
SPOUSE_ANSWERS = (
    ("demo.entry-loop.ctc.spouse-ssn-or-itin", "tax.us.2025.ctc.spouse-ssn-or-itin|tax-year=2025"),
    ("demo.entry-loop.odc.spouse-tin", "tax.us.2025.odc.spouse-tin|tax-year=2025"),
)
W2_EVIDENCE_ACT = {
    "act_id": "demo.presentation-l2.act.022",
    "kind": "evidence-submitted",
    "payload": {
        "evidence": {
            "schema": "evidence.v1",
            "id": W2_EVIDENCE_ID,
            "kind": "demo.statement.w2",
            "label": "W-2 — Synthetic employer, box 1",
            "content": {"value": 90000},
        }
    },
}


def _document(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _replace_w2_identity(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace(W2_EMPLOYER_IN_SOURCE, W2_EMPLOYER_FOR_ENTRY).replace(
            W2_SLIP_IN_SOURCE, W2_SLIP_FOR_ENTRY
        )
    if isinstance(value, list):
        return [_replace_w2_identity(item) for item in value]
    if isinstance(value, dict):
        return {key: _replace_w2_identity(item) for key, item in value.items()}
    return value


def _finding(act: dict[str, Any]) -> dict[str, Any]:
    payload = act["payload"]
    member = payload.get("member")
    finding = member.get("finding") if isinstance(member, dict) else payload.get("finding")
    return finding if isinstance(finding, dict) else {}


def seed_acts() -> list[dict[str, Any]]:
    """Return the deterministic current-core seed, with only W-2 Box 1 open."""

    person = copy.deepcopy(load_inputs()[SOURCE_RETURN])
    kept: list[dict[str, Any]] = []
    removed_box1 = removed_closure = w2_genesis = 0
    for act in _replace_w2_identity(person["acts"]):
        fact_id = str(_finding(act).get("fact_id", ""))
        if act["kind"] == "member-transition" and fact_id.startswith(W2_BOX1):
            removed_box1 += 1
            continue
        if fact_id.startswith(W2_CLOSURE):
            removed_closure += 1
            continue
        if act["kind"] == "horizon-genesis" and act["payload"]["family"]["id"] == W2_FAMILY:
            act["payload"]["horizon_id"] = W2_PREDECESSOR
            w2_genesis += 1
        kept.append(act)
        if (
            act["kind"] == "entity-introduced"
            and act["payload"]["entity"]["id"] == W2_SLIP_FOR_ENTRY
        ):
            kept.append(copy.deepcopy(W2_EVIDENCE_ACT))
    if (removed_box1, removed_closure, w2_genesis) != (1, 1, 1):
        raise RuntimeError(
            "the source return must have one W-2 genesis, Box 1 member and closure"
        )
    if not any(act["kind"] == "evidence-submitted" for act in kept):
        raise RuntimeError("the source return has no W-2 slip entity")
    for finding_id, fact_id in SPOUSE_ANSWERS:
        kept.append({
            "act_id": f"{finding_id}.assert",
            "kind": "assertion",
            "payload": {"finding": {
                "schema": "finding.v1", "id": finding_id, "fact_id": fact_id,
                "value": "yes", "basis": "attested", "evidence_ids": [],
            }},
        })
    person["acts"] = kept
    acts = materialize(person)
    adoption = acts[-1]
    if adoption["kind"] != "package-adoption":
        raise RuntimeError("materialize must end with the core adoption")
    package = adoption["payload"]["package"]
    if (package["id"], package["version"]) != CORE:
        raise RuntimeError("the seed must adopt the canonical core")
    if adoption["payload"]["scope"] != ENTRY_RUN_SCOPES[CURRENT_SEED_PROFILE]:
        raise RuntimeError("the seed adoption scope must match the entry run scope")
    return acts


def render_fixture_files() -> dict[str, bytes]:
    profile = ENTRY_CORE_PROFILES[CORE]
    evaluation = {
        "schema": "demo.entry-loop-evaluation.v1",
        "document": "Synthetic Form W-2 from Demo Workshop",
        "entries": {"initial": {"box1": 90000}, "correction": {"box1": 91000}},
        "expected_impact_lines": [
            field.line for field in profile.fields if field.group == "expected-impact"
        ],
        "untouched_comparison_lines": [
            field.line
            for field in profile.fields
            if field.group == "untouched-comparison"
        ],
    }
    seed_bytes = b"".join(
        json.dumps(act, sort_keys=True, separators=(",", ":")).encode("utf-8")
        + b"\n"
        for act in seed_acts()
    )
    return {
        "workspace/acts.jsonl": seed_bytes,
        "evaluation-w2.json": _document(evaluation),
    }


def main() -> None:
    files = render_fixture_files()
    for relative, contents in files.items():
        target = OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
    print(f"current-core entry fixture: {files['workspace/acts.jsonl'].count(b'\n')} acts")


if __name__ == "__main__":
    main()
