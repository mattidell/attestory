# Form 1098 box order, Track 1

The projector puts Form 1098 box observations in numeric box order. The
inventory traces set iteration and dictionaries populated from sets through
the assembly of lists in `packages/derivation/presentation_projection.py`.

## Inventory

| List or projection path | Ordering and disposition |
| --- | --- |
| `mortgageBorrowingExplanation.reports[].boxObservations` | Fixed. The current-finding walk appends observations. Sort by box number, then finding ID. Box 1 remains the separate reported-interest observation. |
| `reports[].relationships` | Fixed. The current-finding walk appends the report's links. Sort by borrowing ID, then fact type and finding ID. |
| `reports[].effectiveAnswers` | Fixed. The relationship dictionary inherits current-finding order, then the projector appends the effective results for each link. Sort by borrowing ID and answer fact type, then finding ID. |
| `orphanRelationships` | Fixed. The current-finding walk appends these links. Sort by exact report identity (payer, statement, tax year), then borrowing ID, fact type and finding ID. |
| `reports[].localAnswers` and `reports[].answerConflicts` | Local answers already sorted by question fact type. Added finding ID as a tie-breaker. Conflicts follow the order of their local questions. The conflict selection issue below is parked. |
| `reports`, `groups`, `groups[].reportKeys` | Already sorted by exact report identity, borrowing ID, and exact report identity within borrowing, respectively. |
| `reports[].paymentComparisons` and their `supportFindingIds` | The applicability reader already walks comparisons by finding ID. The projector sorts the distinct supporting IDs. |
| `groups[].consumedFindingIds` | Already sorted by finding ID. The selection issue below is parked. |
| Reason and effective-answer pins, line 8a findings and dispositions, and the calculation chain | Preserve the saved finding's pins, the ordered publication stream and disposition ledger, and the resolved package member sequence. Nested lists from those records retain their source order. |
| Section reasons, question references and groups, disposition children | Set-derived reasons sort by sentence, with labelled reasons sorted by their label and identity or by the existing member ordinal rule. Question groups sort by ID and references sort scopes and indices. Disposition children sort by dependency symbol. Statement pairing, sale attribution, and answer explanation sets feed those ordered outputs. |
| Field and attachment citation sites and provenance | Leaf sets sort by pin ID and version before index assignment. Attachment parts, adjustment rows and provenance groups follow the adopted declaration and saved itemization order. Subject sets are used for validation and lookup. |
| `line21Explanation` | Statement rows sort by identity, loan labels sort alphabetically, and set-derived answers, history and recorded-but-unused items sort by finding ID. Reason indices sort numerically. Pins and basis declarations supply the remaining list order. |
| `mortgageInterestExplanation`, `calculationView`, `f1099kStatementExplanation`, `unsupportedSourceFindings` | Mortgage interest support sorts by fact type and finding ID. The calculation view reads the fact lattice and ordered run records, using currency for membership. Form 1099-K statement identities are sorted, and its nested lists retain their recorded or declared sequence. Unsupported sources sort by fact type and fact ID. |

No additional output list outside the borrowing block was found to use
hash order for its elements.

Two existing paths select membership through a dictionary overwrite.
A live demo control that records a single report against two borrowings
with different answers showed that reversing the finding walk changes
which borrowing supplies that report's `answerConflicts`. On the live
two-report demo with both payment comparisons recorded, reversing the
walk changes which report-specific comparison occupies the borrowing's
`recordedApplicableClaims` slot for that fact type. It also changes
which ID appears in `consumedFindingIds`. The saved model already sorts
object keys, and each list has an order for the members it receives.
Choosing which conflict or claim to show would change the members, so
both selection paths stay outside this order-only change.

## Evidence

All 12 saved models matched after list normalization, and all 12
derivation reports matched exactly. The sample covers nine synthetic
mortgage configurations and three committed demo return histories
replayed at their saved adoption pins. Only box observations (14 report
lists) and effective answers (13 report lists) moved in the raw
comparison. All three recorded histories and the closed-empty mortgage
case matched before normalization as well.

The live regression runs the real coordinator on a synthetic connected
case without payment comparisons. It projects the borrowing block twice
with ascending and descending iteration of the same current-finding IDs.
The test fails against the charter base and the separate two-payment test
pins box 2 ahead of box 3 on both reports.

Both touched-module and envelope checks passed locally (79 tests).
Repo-wide mypy passed across 587 source files. The target commands were
`python -m pytest tests/test_mortgage_borrowing_calculation.py tests/test_envelope_hooks.py`
and `python -m mypy`. The charter calls for
`python3 tools/envelope_scan.py --range github/main..HEAD` on the
committed unit. CI remains the merge gate.

## Reproduce the replay

Run from the repository root on the Track 1 tree. The base is the
milestone's plan commit, found by its subject, which precedes the build. The base projector is
loaded at the same module entry point, so both captures run the same
coordinator, fixtures, and published content. Normalize lists recursively
with a canonical JSON sort that preserves duplicates. Compare the full
derivation report and all model fields.

```bash
set -e
WORK="$(timeout 10 mktemp -d)"
export TMPDIR="$WORK" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
BASE="$(timeout 10 git log --format=%H -1 --grep='^plan(f1098-box-order)')"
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
    name = f"demo.f1098-box-order.recorded-{i}"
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
from collections import Counter
import json
import sys
from pathlib import Path

def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

def normalized(value):
    if isinstance(value, dict):
        return {key: normalized(item) for key, item in value.items()}
    if isinstance(value, list):
        return sorted(map(normalized, value), key=encoded)
    return value

def reordered(before, after, path):
    if before == after:
        return
    if isinstance(before, dict):
        for key, value in before.items():
            yield from reordered(value, after[key], f"{path}.{key}")
    elif isinstance(before, list):
        identity = lambda value: encoded(normalized(value))
        if list(map(identity, before)) != list(map(identity, after)):
            yield path
            before, after = sorted(before, key=identity), sorted(after, key=identity)
        for left, right in zip(before, after, strict=True):
            yield from reordered(left, right, f"{path}[]")

work = Path(sys.argv[1])
before, after = [json.loads((work / f"{stage}.json").read_text()) for stage in ("before", "after")]
assert before.keys() == after.keys()
changed = Counter()
for case, (report, model) in before.items():
    new_report, new_model = after[case]
    assert encoded(report) == encoded(new_report), case
    assert encoded(normalized(model)) == encoded(normalized(new_model)), case
    paths = Counter(reordered(model, new_model, "$"))
    if paths:
        print(case, dict(paths))
        changed.update(paths)
print(len(before), "matching normalized models and identical reports", dict(changed))
PY_COMPARE
timeout 300 python3 "$WORK/capture.py" before "$WORK"
timeout 300 python3 "$WORK/capture.py" after "$WORK"
timeout 30 python3 "$WORK/compare.py" "$WORK"
```
