"""The Stage 2A oracle: committed inputs, run on this tree, match the records.

`tests/fixtures/reference_outputs/` holds every recorded act list and demo
start as version-free person acts, and the invariant record each produced on
core v125 (see the README there). `materialize` adds the current tree's
bundles, family versions and package adoption at run time. A difference fails unless
`allowed_differences.json` names it with a reason.

Two tests, both in the live lane (they drive the real coordinator):

* one list from each source, always run with the full suite (~1 minute);
* every list, only with REFERENCE_OUTPUTS=1, because the whole corpus costs
  about 20 CPU-minutes, several minutes even across all cores, which the
  merge gate should not pay on every PR. Run it before merging any change
  that claims no tax-behavior change (Stage 2A-2 must).
"""

from __future__ import annotations

import json
import os

import pytest

from tools import reference_outputs as ro

pytestmark = pytest.mark.live

# One list from each recorded set and each demo source.
SAMPLE_PREFIXES = (
    "recorded/v83/track0/", "recorded/v83/returns/", "recorded/v83/zero/", "recorded/v84/", "recorded/v85/",
    "recorded/v82/", "recorded/v81/", "demo/citation-labels-plain/", "demo/box7-loss-reason/",
    "demo/line10-both-questions/", "demo/blocked-cause-named/", "demo/coverage/", "demo/eic/",
    "demo/sch8812-line2b/", "demo/ctc/", "demo/dtb/", "demo/posture/",
)


def _sample() -> list[str]:
    keys = sorted(ro.load_records())
    chosen = []
    for prefix in SAMPLE_PREFIXES:
        match = [key for key in keys if key.startswith(prefix)]
        assert match, f"no reference list under {prefix}"
        chosen.append(match[len(match) // 2])
    return chosen


def test_reference_inputs_and_records_agree() -> None:
    inputs, records = ro.load_inputs(), ro.load_records()
    assert inputs.keys() == records.keys()
    excluded = json.loads(ro.EXCLUDED.read_text(encoding="utf-8"))["excluded"]
    assert not excluded.keys() & records.keys()


def test_reference_outputs_sample() -> None:
    diffs, count = ro.compare(_sample(), workers=1)
    unexpected, _ = ro.classify(diffs, ro.load_allowed())
    assert count == len(SAMPLE_PREFIXES)
    assert not unexpected, ro.format_report(unexpected, [])


@pytest.mark.skipif(os.environ.get("REFERENCE_OUTPUTS") != "1", reason="set REFERENCE_OUTPUTS=1 to run every list")
def test_reference_outputs_full() -> None:
    diffs, count = ro.compare()
    unexpected, unused = ro.classify(diffs, ro.load_allowed())
    assert count == len(ro.load_records())
    assert not unexpected and not unused, ro.format_report(unexpected, unused)
