"""Count 1099-K recordings in the Form 8949 replay corpus on core v119."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
import json
from os import devnull
from pathlib import Path
import sys
from typing import Any

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO))

from tests.helpers.current_core_returns import state_taxpayer_facts  # noqa: E402
from tests.test_form_1099_k_income import Q5, _splice_many  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402
from tools.sale_amounts_migration import act_finding, migrate_recorded_acts  # noqa: E402

CORE = "v119"
BOX1A = "tax.us.2025.f1099k.box1a-gross-amount"
BOX4 = "tax.us.2025.f1099k.box4-federal-withholding"


def presence(acts: rr.Acts) -> tuple[bool, bool]:
    """Count a list once per category, including assertions in its history."""
    has_statement = has_withholding = False
    for act in acts:
        finding = act_finding(act)
        fact_type = finding.get("fact_id", "").partition("|")[0]
        has_statement |= fact_type in (BOX1A, BOX4)
        if fact_type == BOX4:
            value = finding["value"]
            has_withholding |= value is not None and Decimal(str(value)) != 0
    return has_statement, has_withholding


class Recorded:
    def __call__(self, _key: str, acts: rr.Acts, cores: tuple[rr.ReplayCore]) -> tuple[bool, bool, str]:
        try:
            has_statement, has_withholding = presence(acts)
            try:
                migrated = migrate_recorded_acts(acts)
            except Exception:
                return has_statement, has_withholding, "migration error"
            if presence(migrated) != (has_statement, has_withholding):
                raise ValueError("Sale migration changed Form 1099-K presence")
            core, = cores
            saved = rr.saved_output(core, migrated, "demo.f1099k-box4.recorded-replay")
            return has_statement, has_withholding, saved["outcome"]
        except Exception as exc:
            raise RuntimeError(f"Recorded census failed ({type(exc).__name__})") from None


def aggregate(rows: list[tuple[bool, bool, str]]) -> dict[str, Any]:
    return {
        "total": len(rows),
        "with_1099k": sum(row[0] for row in rows),
        "with_nonzero_box4": sum(row[1] for row in rows),
        "outcomes": dict(Counter(row[2] for row in rows)),
    }


def recorded(shards: int, workers: int) -> dict[str, Any]:
    cores = (rr.resolve_core(CORE),)
    with open(devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
        try:
            lists = [(str(index), acts) for index, (_, acts) in enumerate(rr.recorded_lists())]
        except Exception:
            raise RuntimeError("Could not load the recorded replay corpus") from None
        per_shard, remainder = divmod(workers, shards)
        with ThreadPoolExecutor(max_workers=shards) as pool:
            futures = [
                pool.submit(rr.replay, lists[shard::shards], cores, Recorded(),
                            workers=per_shard + int(shard < remainder))
                for shard in range(shards)
            ]
            rows = [row for future in futures for row in future.result().values()]
    return aggregate(rows)


def synthetic() -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the 1099-K income controls on the current published surface."""
    harness = rr._get_harness()
    base = harness.answer(harness.opened(), **harness.honest(set()))
    base = harness.say(base, "tax.us.2025.f1099b.no-sale-box4-present", "no", "f1099k-box4.no-b")
    base = state_taxpayer_facts(base, core="v88")
    controls = (
        ("none", [], True),
        ("none-open", [], False),
        ("zero", [(0.0, None)], True),
        ("positive", [(150.0, None)], True),
        ("missing-circumstance", [(0.0, Q5)], True),
        ("open", [(0.0, None)], False),
        ("two-zero", [(0.0, None), (0.0, None)], True),
        ("zero-then-positive", [(0.0, None), (150.0, None)], True),
        ("positive-then-zero", [(150.0, None), (0.0, None)], True),
    )
    cases = [
        (label, _splice_many(base, statements=statements, closed=closed))
        for label, statements, closed in controls
    ]
    # The normal writer emits both boxes. Probe the projection boundary with
    # an independently asserted Box 4 and the base's closed-empty Box 1a.
    box4_only = [
        act for act in _splice_many([], statements=[(150.0, None)], closed=True)
        if act["kind"] == "entity-introduced"
        or act_finding(act).get("fact_id", "").partition("|")[0] == BOX4
    ]
    cases.append(("box4-only", [*cases[0][1], *box4_only]))
    rules = {
        "f1099k-statement-loss-reason", "f1099k-unresolved", "schedule1-line10",
        "form1040-line25b", "form1040-line33", "form1040-line35a", "form1040-line37",
    }
    fields = {"line-f1099k-unresolved", "line-sch1-10", "line-25b", "line-33", "line-35a", "line-37"}
    rows = []
    readings = {}
    for label, acts in cases:
        case_id = f"demo.f1099k-box4.{label}"
        migrated = migrate_recorded_acts(acts)
        saved = rr.saved_output(CORE, migrated, case_id, capture_publications=True)
        if saved["outcome"] != "success":
            raise RuntimeError(f"Synthetic coordinator run failed for {case_id}")
        rows.append((*presence(migrated), saved["outcome"]))
        readings[case_id] = {
            "rules": [
                {
                    **{key: row[key] for key in ("artifact_id", "disposition", "code", "missing") if key in row},
                    **({"value": saved["findings"][row["finding_id"]]["value"]} if "finding_id" in row else {}),
                }
                for row in saved["report"]["dispositions"]
                if row["artifact_id"].rsplit(".", 1)[-1] in rules
            ],
            "fields": {
                section["id"]: {
                    key: section["resolved"][key]
                    for key in ("disposition", "activeCodes", "reasons", "questionRefs", "value")
                    if key in section["resolved"]
                }
                for section in saved["model"]["sections"]
                if section["id"] in fields
            },
        }
    return aggregate(rows), readings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--workers", type=int, default=8)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--synthetic-only", action="store_true")
    modes.add_argument("--recorded-only", action="store_true")
    parser.add_argument("--demo-readings", action="store_true", help="Include the synthetic run evidence")
    args = parser.parse_args()
    if not 2 <= args.shards <= args.workers:
        parser.error("--shards must be at least 2 and no greater than --workers")
    summary: dict[str, Any] = {"core": CORE}
    if not args.recorded_only:
        summary["synthetic"], readings = synthetic()
        if args.demo_readings:
            summary["demo_readings"] = readings
    if not args.synthetic_only:
        summary["recorded"] = recorded(args.shards, args.workers)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
