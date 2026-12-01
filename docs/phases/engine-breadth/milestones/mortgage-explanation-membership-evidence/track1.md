# Mortgage explanation membership, Track 1

The projector shows every current answer conflict of a report, named to its
borrowing, and every current report-specific payment comparison of a
borrowing. `consumedFindingIds` is the set of those recorded claims that the
line-8a pin closure actually consumed.

## Readers

| Field | Readers |
| --- | --- |
| `reports[].answerConflicts` | Page `packages/presentation/pages/citation-walk.v1.html` (and the matching functions in `tools/presentation_harness/examples/pages/citation-walk.v1.html`) lists each conflict's question, scopes, values, and correction guidance. `_validate_mortgage_borrowing_explanation` requires `question`, `local`, `shared`, and `correctionGuidance`, and now allows `borrowing` and `borrowingLabel`. `tests/test_mortgage_borrowing_calculation.py` asserts scopes, values, and finding ids. `tools/presentation_harness/check_mortgage_renderer.mjs` feeds a synthetic conflict through the product page. Published `presentation-model.v2` / `v3` declare `mortgageBorrowingExplanation` as an empty object, so they do not constrain these rows. |
| `groups[].recordedApplicableClaims` | The same pages render `Object.entries(...)` with title, value, and whether `findingId` is in `consumedFindingIds`. Validation requires a dict of claims with `findingId`, `value`, `keys`, and (non-legacy) `title`. Tests look up borrowing-wide claims by fact type. `tools/recorded_replay.py` treats this dict as the one whose key order the page shows (`recordedApplicableClaims@keys`). |
| `groups[].consumedFindingIds` | The pages build a `Set` and mark each claim "used in this result" or "not shown as used". Validation requires a list of finding ids. The projector already sorts the list by finding id. |

No published schema file names these fields. A new schema version is not
required: the page already prints `shared.scope`, and claim dict keys are
unconstrained strings.

## What each overwrite dropped

The current-finding walk is a set. Two dictionary assignments took the last
visited row:

1. A report's `answerConflicts` was replaced for every relationship of that
   report. A live control that links one Form 1098 to two borrowings, with a
   local/shared original-loan disagreement on only the first borrowing, kept
   that conflict on an ascending walk and dropped it on a descending walk.
2. `support[borrowing][fact_type]` held one recorded claim per fact type. Two
   current payment comparisons for one borrowing share a fact type, so the
   later walk occupied the slot. The same two-report control kept one
   comparison in each walk, from a different report, and
   `consumedFindingIds` followed that leftover finding.

## Membership rule

The plan's recommendation holds. Evidence required one refinement of the
comparison key.

- Every current conflict of a report is kept. Each row names `borrowing` and
  `borrowingLabel`, and `shared.scope` includes that label so the existing
  page attributes the disagreement. Rows sort by local fact type, borrowing,
  and finding ids, so walk order cannot hide or reshuffle them.
- Borrowing-wide claims stay keyed by fact type, which is the lookup the
  tests and borrowing-only facts already use. Any claim with identity keys
  besides `borrowing` and `tax-year` is keyed by fact type plus those extra
  keys, packed in name order. That is the report-and-borrowing key the plan
  asked for, and it also keeps payment-comparison support markers with a
  `support-kind` from colliding. Two current findings that hash to one slot
  fail closed.
- `consumedFindingIds` is the finding ids of those recorded claims that
  appear in the line-8a pin closure, sorted by id.

The page template is unchanged. The scope sentence is the attribution the
reader already prints.

## Live controls

Both controls use the real coordinator and project the borrowing block twice
with ascending and descending iteration of the same current-finding ids.

On the plan commit's projector, the one-report two-borrowing original-loan
control kept the conflict in one walk and dropped it in the other. The
two-report payment-comparison control kept one comparison in each walk, from
opposite reports, and `consumedFindingIds` differed by that leftover
finding. On this tree both walks keep the named conflict, both comparison
slots, and the same consumed ids.

## Evidence

All 12 derivation reports matched exactly. After stripping
`answerConflicts`, `recordedApplicableClaims`, and `consumedFindingIds`, all
12 presentation models matched. Those three fields moved only on the
synthetic cases that already had a conflict or a report-specific comparison
(`conflict`, `connected`, `copy`, `orphan`, `separate-payments`,
`unlinked`). `separate-payments` is the fully supported two-report case, so
`consumedFindingIds` gained the second comparison. The two-borrowing split,
the singleton, the closed-empty family, and the three recorded demo
histories were unchanged.

The live module `tests/test_mortgage_borrowing_calculation.py` passed (69
tests). Repo-wide mypy passed across 587 source files. Envelope scan of
`github/main..HEAD` was clean. Target commands:

```bash
python -m pytest tests/test_mortgage_borrowing_calculation.py
python -m mypy
python3 tools/envelope_scan.py --range github/main..HEAD
```

CI remains the merge gate.

## Reproduce the replay

Run from the repository root on the Track 1 tree. The base is the
milestone's plan commit, found by its subject. The base projector is loaded
at the same module entry point. Compare derivation reports byte-for-byte.
Strip the three membership fields and compare the rest of each presentation
model.

```bash
set -e
WORK="$(timeout 10 mktemp -d)"
export TMPDIR="$WORK" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
BASE="$(timeout 10 git log --format=%H -1 --grep='^plan(mortgage-explanation-membership)')"
timeout 10 git show "$BASE:packages/derivation/presentation_projection.py" > "$WORK/base.py"
cat > "$WORK/capture.py" <<'PY_CAPTURE'
import json
import sys
from pathlib import Path
from packages.derivation import presentation_projection as projection

mode, directory = sys.argv[1:]
work = Path(directory)
if mode == "before":
    exec(compile((work / "base.py").read_bytes(), projection.__file__, "exec"), vars(projection))

from tests.test_mortgage_borrowing_calculation import _run_connected_case, _run_empty_f1098_family

cases = {
    "connected": {},
    "separate-payments": {"fully_supported_local": True, "through_reviews": True,
                          "include_line12e_base_answers": True},
    "copy": {"payment_comparison": "copy-or-correction"},
    "conflict": {"fully_supported_local": True,
                 "shared_overrides": {"this-is-the-original-loan": "no"}},
    "unlinked": {"unlinked_third_report": True},
    "two-borrowings": {"second_active_borrowing": True},
    "orphan": {"remove_first_report": True},
    "singleton": {"unconnected_singleton": True, "fully_supported_local": True},
}
models = {name: _run_connected_case(**options)[:2] for name, options in cases.items()}
models["closed-empty"] = _run_empty_f1098_family()[:2]
from packages.derivation.entry_loop import _resolve_adopted_core_surface
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas

root = Path.cwd()
sample = root / "packages/sample_data"
recordings = (
    "entry_loop_t1/workspace/acts.jsonl",
    "entry_loop_v70/workspace/acts.jsonl",
    "entry_loop_v70/complete-core-return.jsonl",
)
for i, fixture in enumerate(recordings):
    name = f"demo.mortgage-explanation-membership.recorded-{i}"
    acts = [json.loads(line) for line in (sample / fixture).read_text().splitlines()]
    assert all(act["actor"].startswith("demo.") for act in acts), name
    adoption, = [act["payload"] for act in acts if act["kind"] == "package-adoption"]
    scope = adoption["scope"]
    surface = _resolve_adopted_core_surface(
        acts, run_scope=scope, workspace_revision=len(acts), repo_root=root,
        schemas=DerivationSchemas(),
    )
    outcome = live_coordinate_run(
        WorkspaceCapability(work / mode / name), repo_root=root, authoritative_acts=acts,
        workspace_revision=len(acts), run_scope=scope, scope_user=acts[0]["actor"],
        request={"schema": "run-request.v1"}, run_id=name, governance_pins=[],
        surface=surface, output_name="out.json",
    )
    assert outcome.refusal is None and outcome.output_path and outcome.presentation_path, name
    models[name] = [json.loads(path.read_text()) for path in (outcome.output_path, outcome.presentation_path)]
(work / f"{mode}.json").write_text(json.dumps(models, sort_keys=True), encoding="utf-8")
PY_CAPTURE
cat > "$WORK/compare.py" <<'PY_COMPARE'
import json
import sys
from pathlib import Path

def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

def strip_membership(model):
    model = json.loads(json.dumps(model))
    explanation = model.get("mortgageBorrowingExplanation")
    if not isinstance(explanation, dict):
        return model
    for report in explanation.get("reports") or []:
        report.pop("answerConflicts", None)
    for group in explanation.get("groups") or []:
        group.pop("recordedApplicableClaims", None)
        group.pop("consumedFindingIds", None)
    return model

def membership(model):
    explanation = model.get("mortgageBorrowingExplanation") or {}
    return {
        "answerConflicts": [report.get("answerConflicts") for report in explanation.get("reports") or []],
        "recordedApplicableClaims": [group.get("recordedApplicableClaims") for group in explanation.get("groups") or []],
        "consumedFindingIds": [group.get("consumedFindingIds") for group in explanation.get("groups") or []],
    }

work = Path(sys.argv[1])
before, after = [json.loads((work / f"{stage}.json").read_text()) for stage in ("before", "after")]
assert before.keys() == after.keys()
moved = []
for case, (report, model) in before.items():
    new_report, new_model = after[case]
    assert encoded(report) == encoded(new_report), case
    assert encoded(strip_membership(model)) == encoded(strip_membership(new_model)), case
    if encoded(membership(model)) != encoded(membership(new_model)):
        moved.append(case)
print(len(before), "matching reports; stripped models equal")
print("membership fields moved on", moved)
PY_COMPARE
timeout 300 python3 "$WORK/capture.py" before "$WORK"
timeout 300 python3 "$WORK/capture.py" after "$WORK"
timeout 30 python3 "$WORK/compare.py" "$WORK"
```
