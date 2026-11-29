"""Check the attachment diagnostic when recorded closure meets a covered-basis refusal."""

from __future__ import annotations

import argparse
from unittest.mock import patch

from collection_probe import run
from packages.derivation.runner import _Run
from tools import recorded_replay as rr
from track1_probe import row_for
from track2_sales import Case, SCHEDULE_D, TERMS, make_acts, sale_only


RECORDED = {
    "carried_covered_both_boundaries_no": (
        "schedule-d.line-8a-gain", "schedule-d.line-3", "schedule-d.line-10", "f1099b.covered-lt-count",
    ),
    "carried_covered_flag_corrected_to_no": ("schedule-d.line-8a-gain", "f1099b.covered-lt-count"),
    "carried_covered_flag_no_path_a": ("schedule-d.line-8a-gain", "f1099b.covered-lt-count"),
    "carried_covered_flag_no_st": ("schedule-d.line-1a-gain", "f1099b.covered-st-count"),
}


def attachment_block(output):
    row = row_for(output, SCHEDULE_D)
    return row["disposition"], row["code"], row["missing"]


def recorded_cases() -> None:
    legacy, successor = (rr.resolve_core(version) for version in ("v109", "v110"))
    inputs = dict(rr.recorded_lists())
    for name, missing in RECORDED.items():
        acts = inputs[f"v83/returns/v80/{name}/recorded"]
        expected = ("blocked", "DEPENDENCY_ABSENT", [f"tax.us.2025.{symbol}" for symbol in missing])
        assert attachment_block(run(legacy, acts, f"demo.track3.{name}")) == expected
        assert attachment_block(run(successor, sale_only(acts), f"demo.track3.{name}")) == expected
    print(f"{len(RECORDED)} recorded lists retain the v109 attachment block and missing prerequisites.")


def synthetic_cases() -> None:
    legacy, successor = (rr.resolve_core(version) for version in ("v109", "v110"))
    original = _Run.attempt_attachment

    def ignore_recorded_column_closure(state, rule):
        with patch.object(state, "recorded_column_admissions", {}):
            return original(state, rule)

    for term, line in zip(TERMS, ("1a", "8a"), strict=True):
        case = Case(f"demo.track3.covered-{term}-basis-refused", "covered", term, "BASIS_NOT_REPORTED_ON_COVERED")
        acts = make_acts(case)
        migrated = sale_only(acts)
        blocked = attachment_block(run(legacy, acts, case.name))
        assert blocked[:2] == ("blocked", "DEPENDENCY_ABSENT")
        assert f"tax.us.2025.schedule-d.line-{line}-gain" in blocked[2]
        assert attachment_block(run(successor, migrated, case.name)) == blocked
        with patch.object(_Run, "attempt_attachment", ignore_recorded_column_closure):
            mutant = attachment_block(run(successor, migrated, case.name))
        assert mutant == ("blocked", "SOURCE_SET_UNCLOSED", [f"tax.us.2025.f1099b.covered-{term}"])
    print("Both holding terms retain the v109 attachment block and missing prerequisites. The control changes both codes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recorded", action="store_true")
    args = parser.parse_args()
    if args.recorded:
        recorded_cases()
    else:
        synthetic_cases()
