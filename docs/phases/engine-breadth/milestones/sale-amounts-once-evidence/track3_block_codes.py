"""Check the attachment diagnostic when recorded closure meets a covered-basis refusal."""

from __future__ import annotations

import argparse
from unittest.mock import patch

from collection_probe import run
from packages.derivation.evaluator import BLOCK_CLOSURE
from packages.derivation.runner import _Run
from tools import recorded_replay as rr
from track1_probe import row_for
from track2_sales import Case, PREFIX, SCHEDULE_D, TERMS, make_acts, numeric_line, sale_only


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


def check_absence(legacy, successor, acts, term):
    family = f"{PREFIX}f1099b.covered-{term}"
    case = f"demo.track3.absent-covered-{term}"
    before = run(legacy, acts, case)
    after = run(successor, sale_only(acts), case)
    for column in ("basis", "proceeds"):
        rule = f"{PREFIX}rule.f1099b-covered-{term}-{column}-subtotal"
        assert numeric_line(before, rule) == ("published", None, 0)
        assert numeric_line(after, rule) == ("blocked", "SOURCE_SET_UNCLOSED", None)
        row = row_for(before, rule)
        assert any(
            pin["id"] == f"{PREFIX}closure-mapping.f1099b-covered-{term}-{column}"
            for pin in row["pins"]
        )
        assert row_for(after, rule)["missing"] == [family]
    old_block, new_block = attachment_block(before), attachment_block(after)
    assert old_block[:2] == new_block[:2] == ("blocked", "DEPENDENCY_ABSENT")
    assert set(old_block[2]) <= set(new_block[2])
    line = f"{PREFIX}schedule-d.line-{'1a' if term == 'st' else '8a'}"
    reasons = [
        next(section["resolved"]["reasons"] for section in result["model"]["sections"]
             if section["field"]["id"] == line)
        for result in (before, after)
    ]
    assert reasons[0] and reasons[0] == reasons[1]


def recorded_cases() -> None:
    legacy, successor = (rr.resolve_core(version) for version in ("v109", "v110"))
    inputs = dict(rr.recorded_lists())
    for name, missing in RECORDED.items():
        acts = inputs[f"v83/returns/v80/{name}/recorded"]
        expected = ("blocked", "DEPENDENCY_ABSENT", [f"tax.us.2025.{symbol}" for symbol in missing])
        assert attachment_block(run(legacy, acts, f"demo.track3.{name}")) == expected
        assert attachment_block(run(successor, sale_only(acts), f"demo.track3.{name}")) == expected
    for term in TERMS:
        check_absence(legacy, successor, inputs[f"v84/matrix/m_absence_covered-{term}"], term)
    print(f"{len(RECORDED) + len(TERMS)} recorded lists retain the v109 attachment block.")


_ATTEMPT_ATTACHMENT = _Run.attempt_attachment


def coverage_before_threshold(state, rule):
    """Control: report derived-row coverage before the threshold prerequisites."""
    if rule["id"] == SCHEDULE_D:
        for rows in state._derived_attachment_rows(rule):
            family = rows["source_family"]["id"]
            if family not in state.admissions:
                state._attachment_block(rule["id"], BLOCK_CLOSURE, [family], [state.ctx.adoption_pin])
                return "blocked"
    return _ATTEMPT_ATTACHMENT(state, rule)


def synthetic_cases() -> None:
    legacy, successor = (rr.resolve_core(version) for version in ("v109", "v110"))
    harness = rr._get_harness()
    for term, line in zip(TERMS, ("1a", "8a"), strict=True):
        case = Case(f"demo.track3.covered-{term}-basis-refused", "covered", term, "BASIS_NOT_REPORTED_ON_COVERED")
        acts = make_acts(case)
        migrated = sale_only(acts)
        blocked = attachment_block(run(legacy, acts, case.name))
        assert blocked[:2] == ("blocked", "DEPENDENCY_ABSENT")
        assert f"tax.us.2025.schedule-d.line-{line}-gain" in blocked[2]
        assert attachment_block(run(successor, migrated, case.name)) == blocked
        with patch.object(_Run, "attempt_attachment", coverage_before_threshold):
            mutant = attachment_block(run(successor, migrated, case.name))
        assert mutant == ("blocked", "SOURCE_SET_UNCLOSED", [f"tax.us.2025.f1099b.covered-{term}"])
        empty = harness.answer(harness.opened(), **harness.honest(set()))
        absent = harness.strip(empty, f"{PREFIX}f1099b.covered-{term}.source-closure")
        check_absence(legacy, successor, absent, term)
    print("Both holding terms retain the v109 attachment block. The control changes both codes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recorded", action="store_true")
    args = parser.parse_args()
    if args.recorded:
        recorded_cases()
    else:
        synthetic_cases()
