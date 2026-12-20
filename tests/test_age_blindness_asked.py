"""The current core asks age, blindness, and the separate-return condition.

Core v88 introduced the questions; the current core (v1) carries them. The
authority, matrix and late cases each run once through live_coordinate_run
and the presentation model. Measured reason for the live marker: 39
distinct calls, several seconds each, outside the 3 second fast-lane budget.

Hand values are the chart arithmetic in the age Track 0 module (law.json
anchors), never a number read off a run. A case that leaves a question open
withholds that answer from the finish, which would otherwise copy it from
the base return. The reference outputs never answer these questions yes, so
this module is the coverage of the additional standard deduction.

The distinct act lists are grouped at collection time, so each group is its own
test case and xdist spreads the runs across workers.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

from tests import core_v1, evidence_loader

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/age-blindness-asked-evidence"
P = "tax.us.2025."

# Chart anchors. track0.BASE, PER_BOX and TAX are these values.
BASE = {
    "single": 15750,
    "head_of_household": 23625,
    "married_filing_jointly": 31500,
    "married_filing_separately": 15750,
    "qualifying_surviving_spouse": 31500,
}
PER_BOX = {
    "single": 2000,
    "head_of_household": 2000,
    "married_filing_jointly": 1600,
    "married_filing_separately": 1600,
    "qualifying_surviving_spouse": 1600,
}
TAX = {
    ("single", 34250): 3875,
    ("single", 32250): 3635,
    ("single", 26250): 2915,
    ("single", 24250): 2675,
    ("married_filing_jointly", 18500): 1853,
    ("married_filing_jointly", 10900): 1093,
    ("married_filing_separately", 32650): 3683,
    ("married_filing_separately", 34250): 3875,
    ("qualifying_surviving_spouse", 18500): 1853,
    ("head_of_household", 26375): 2825,
}
TAXPAYER_AGE = (
    "Were you born before January 2, 1961? A person reaches age 65 on the day before "
    "their 65th birthday, so a birthday of January 1, 1961 counts and January 2, 1961 "
    "does not. If this return is for someone who died in 2025 before reaching age 65, "
    "answer no."
)
TAXPAYER_BLIND = (
    "Were you totally blind on December 31, 2025, or do you have a statement certified "
    "by your eye doctor (ophthalmologist or optometrist) that you can't see better than "
    "20/200 in your better eye with glasses or contact lenses, or that your field of "
    "vision is 20 degrees or less? If your eye condition isn't likely to improve beyond "
    "the conditions listed above, you can get a statement certified by your eye doctor "
    "(ophthalmologist or optometrist) to this effect instead."
)
SPOUSE_AGE = (
    "Was your spouse born before January 2, 1961? A person reaches age 65 on the day "
    "before their 65th birthday. If your spouse died in 2025 before reaching age 65, "
    "answer no."
)
SPOUSE_BLIND = (
    "Was your spouse totally blind on December 31, 2025, or does your spouse have a "
    "statement certified by an eye doctor (ophthalmologist or optometrist) that they "
    "can't see better than 20/200 in the better eye with glasses or contact lenses, or "
    "that their field of vision is 20 degrees or less? If your spouse's eye condition "
    "isn't likely to improve beyond the conditions listed above, your spouse can get a "
    "statement certified by an eye doctor (ophthalmologist or optometrist) to this "
    "effect instead."
)
COND_QUESTION = (
    "Is it true that your spouse had no income, isn't filing a return, and can't be claimed "
    "as a dependent on another person's return?"
)
SENTENCES = {
    "taxpayer-over-65": TAXPAYER_AGE,
    "taxpayer-blind": TAXPAYER_BLIND,
    "spouse-over-65": SPOUSE_AGE,
    "spouse-blind": SPOUSE_BLIND,
    "standard-deduction.spouse-separate-condition": COND_QUESTION,
}
def _normalized(node: Any) -> Any:
    """The act list with every synthetic demo.* id replaced by one placeholder."""
    if isinstance(node, dict):
        return {key: _normalized(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_normalized(value) for value in node]
    if isinstance(node, str) and node.startswith("demo."):
        return "demo.*"
    return node


def _digest(acts: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(_normalized(acts), sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _age() -> ModuleType:
    return evidence_loader.load(EVIDENCE / "track0.py", "aba_t1_age_track0")


# The age Track 0 judges read the measured run under this key (the core it
# was written for); here it holds the current core's run.
JUDGED = "v88"


def _current(track: ModuleType) -> Any:
    version = core_v1.PACKAGE_VERSION
    return track.probe().harness().Core(version, version, version)


# Questions later cores added for a chosen filing status. A case that chose
# the status answers that it qualifies; the age questions stay its subject.
STATUS_ANSWERS = {
    "head_of_household": (P + "hoh.tests-met", "yes"),
    "qualifying_surviving_spouse": (P + "qss.tests-met", "yes"),
    "married_filing_separately": (P + "mfs-lived-apart-all-year", "yes"),
}


def _with_status_answers(track: ModuleType, acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    statuses = [
        finding["value"] for act in acts
        if isinstance(finding := (act.get("payload") or {}).get("finding"), dict)
        and str(finding.get("fact_id", "")).startswith(P + "filing-status|")
    ]
    if not statuses or statuses[-1] not in STATUS_ANSWERS:
        return acts
    fact, value = STATUS_ANSWERS[statuses[-1]]
    return cast(list[dict[str, Any]], track.probe().harness().say(acts, fact, value, "aba.status-answer"))


def _withheld(specs: list[dict[str, Any]]) -> tuple[str, ...]:
    """The answers an open case leaves unanswered on purpose."""
    return tuple(sorted({P + slug for spec in specs if spec.get("open") for slug in spec.get("ask") or []}))


def _authority_failures(track: ModuleType, spec: dict[str, Any], result: dict[str, Any]) -> list[str]:
    measured = {JUDGED: result}
    if spec.get("open"):
        failures = list(track.judge_open(measured, spec["ask"], {}))
        missing = set(result.get("missing") or [])
        for symbol in spec.get("missing") or []:
            if symbol not in missing:
                failures.append(f"the current core did not block on {symbol}")
        return failures
    bits = spec["bits"]
    dependent = bool(spec.get("dependent"))
    status = "single" if dependent else spec["status"]
    spouse = bits[2:] if spec.get("record_spouse") or status in (track.MFJ, track.MFS) else (False, False)
    if spec.get("record_spouse"):
        hand = track.hand_amounts(status, bits[0], bits[1], False, False)
    else:
        hand = track.hand_amounts(
            status, bits[0], bits[1], spouse[0], spouse[1],
            dependent=dependent, condition=bool(spec.get("condition", True)))
    ask = spec["expect_ask"] if "expect_ask" in spec else None
    return list(track.judge_answered(measured, hand, ask=ask))


def _matrix_failures(track: ModuleType, spec: dict[str, Any], result: dict[str, Any]) -> list[str]:
    measured = {JUDGED: result}
    if spec.get("open"):
        return list(track.judge_open(measured, spec["ask"], {}))
    bits = spec["bits"]
    dependent = bool(spec.get("dependent"))
    status = spec["status"]
    condition = spec.get("condition")
    condition_yes = True if condition is None else bool(condition)
    if spec.get("record_spouse"):
        hand = track.hand_amounts(status, bits[0], bits[1], False, False)
    else:
        hand = track.hand_amounts(
            "single" if dependent else status, bits[0], bits[1], bits[2], bits[3],
            dependent=dependent, condition=condition_yes)
    return list(track.judge_answered(measured, hand))


def _late_failures(track: ModuleType, step: dict[str, Any], result: dict[str, Any]) -> list[str]:
    measured = {JUDGED: result}
    if step.get("open"):
        return list(track.judge_open(measured, step["ask"], {}))
    return list(track.judge_answered(measured, step["hand"]))


def _shown(spec_or_step: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """Open cases show each asked sentence. An answered case keeps its ask list and shows none of them."""
    if not spec_or_step.get("open"):
        return []
    ask = list(spec_or_step.get("ask") or [])
    questions = list(result.get("questions") or [])
    return [slug for slug in ask if SENTENCES[slug] not in questions]


@pytest.fixture(scope="module")
def age_track0() -> ModuleType:
    return _age()


def test_hand_anchors_are_the_chart(age_track0: ModuleType) -> None:
    """The literals below are the law.json chart, not a coordinate run."""
    assert age_track0.BASE == BASE
    assert age_track0.PER_BOX == PER_BOX
    assert age_track0.TAX == TAX
    assert age_track0.questions() == SENTENCES
    single = age_track0.hand_amounts("single", False, False, False, False)
    assert single["form1040.line-12e"] == 15750
    assert single["form1040.line-15"] == 34250
    assert single["form1040.line-16"] == 3875
    joint = age_track0.hand_amounts("married_filing_jointly", False, False, True, False)
    assert joint["form1040.line-12e"] == 33100
    assert joint["form1040.line-13b"] == 6000
    assert joint["schedule1a.line36b-spouse"] == 6000
    assert joint["form1040.line-16"] == 1093
    separate_no = age_track0.hand_amounts(
        "married_filing_separately", False, False, True, False, condition=False)
    assert separate_no["form1040.line-12e"] == 15750
    assert separate_no["form1040.line-15"] == 34250
    assert separate_no["form1040.line-16"] == 3875
    separate_yes = age_track0.hand_amounts(
        "married_filing_separately", False, False, True, False, condition=True)
    assert separate_yes["form1040.line-12e"] == 17350
    assert separate_yes["form1040.line-16"] == 3683
    qss = age_track0.hand_amounts("qualifying_surviving_spouse", False, False, True, False)
    assert qss["form1040.line-12e"] == 31500
    assert qss["form1040.line-15"] == 18500
    assert qss["form1040.line-16"] == 1853
    dependent = age_track0.hand_amounts("single", True, True, False, False, dependent=True)
    assert dependent["form1040.line-12e"] == 19750
    assert dependent["form1040.line-16"] == 2675


def _groups(track: ModuleType) -> dict[str, dict[str, Any]]:
    """The cases that share one act list, keyed by that list's digest, in spec order."""
    groups: dict[str, dict[str, Any]] = {}

    def _add(kind: str, label: str, spec: dict[str, Any], acts: list[dict[str, Any]]) -> None:
        digest = _digest(acts)
        if digest not in groups:
            groups[digest] = {"acts": acts, "rows": []}
        groups[digest]["rows"].append((kind, label, spec))

    for spec in cast(list[dict[str, Any]], track.authority_specs()):
        _add("authority", str(spec["id"]), spec, cast(list[dict[str, Any]], track.acts_of(spec)))
    for spec in cast(list[dict[str, Any]], track.matrix_specs()):
        _add("matrix", str(spec["id"]), spec, cast(list[dict[str, Any]], track.acts_of(spec)))
    for trace in cast(list[dict[str, Any]], track.late_steps()):
        for step in cast(list[dict[str, Any]], trace["steps"]):
            _add("late", f"{trace['id']}/{step['name']}", step, cast(list[dict[str, Any]], step["acts"]))
    return groups


# An import-time load names its owner: no test hook has run for this module yet.
GROUPS = _groups(evidence_loader.load(EVIDENCE / "track0.py", "aba_t1_age_track0", owner=__name__))


@pytest.fixture(scope="module")
def current_core(age_track0: ModuleType) -> Any:
    return _current(age_track0)


@pytest.mark.parametrize("digest", [pytest.param(d, id=d[:12]) for d in GROUPS])
def test_authority_matrix_and_late_on_the_current_core(
    age_track0: ModuleType, current_core: Any, digest: str
) -> None:
    """Each distinct act list runs once, through live_coordinate_run and the presentation model."""
    track = age_track0
    group = GROUPS[digest]
    started = time.perf_counter()
    failures: list[str] = []
    withhold = _withheld([spec for _, _, spec in group["rows"]])
    acts = _with_status_answers(track, group["acts"])
    result = cast(dict[str, Any], track.execute(current_core, acts, f"demo.aba.t1.{digest[:12]}", withhold))
    if result.get("outcome") == "success" and (
        "questions" not in result or "blocked_fields" not in result
    ):
        failures.append(f"{digest[:12]} did not read the presentation model")
    for kind, label, spec in group["rows"]:
        if kind == "authority":
            bad = _authority_failures(track, spec, result)
        elif kind == "matrix":
            bad = _matrix_failures(track, spec, result)
        else:
            bad = _late_failures(track, spec, result)
        missing = _shown(spec, result) if result.get("outcome") == "success" else []
        if bad or missing:
            failures.append(f"{label}: {bad or missing}")
    wall = time.perf_counter() - started
    print(f"ABA_CASES {digest[:12]} rows={len(group['rows'])} wall_s={wall:.1f} failed={len(failures)}", flush=True)
    assert failures == []
