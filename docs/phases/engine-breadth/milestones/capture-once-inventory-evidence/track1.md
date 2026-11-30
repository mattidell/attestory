# Track 1 — residual Form 1099-B box 4 presence

Core v114 publishes the P0 candidate with registry v112, release v112,
line 25b v10, and v1 of both the positive-total proof and effective-presence
rules. The new core carries v113’s companion admission, covered-sale flag
and retired-sale declarations. The latest-core selector discovers v114,
and v113 and earlier cores remain available by pin. The registry preserves
every predecessor entry and adds only the three rules and new core. The
release attests the successor registry bytes.

A current positive residual total supplies presence for the same bucket.
An explicit current answer takes precedence. Zero or a missing total
still asks the existing presence question. The answer and amount facts,
question ids, and line 25b arithmetic carry forward. Adoption requires no
residual box 4 act rewrite. The replay applies the established sale
migration to both sides, as in P0. [P0 evidence](p0.md)

The live controls reproduce the P0 question, explicit-answer, correction,
and provenance pins. A positive amount on a statement alone leaves
residual presence unresolved. A distinct 200 statement amount and 125
residual total sum to 325. A residual total cannot satisfy the demand for
a required statement amount. These three statement cases run separately
from the pinned replay corpus.

## Replay

| Cases | Lists | Saved on each core | Identical errors |
| --- | ---: | ---: | ---: |
| Recorded | 775 | 764 | 11 |
| Synthetic | 146 | 145 | 1 |
| **Total** | **921** | **909** | **12** |

The published-core replay matched the P0 input census, outcome counts,
error set, saved field changes, and full-surface delta digest and counts.
No recorded list moved on the saved page. The only synthetic list with
saved-field changes was `synthetic/box4/amount-only`. Line 25b published
125 and lines 25d, 33, 34, 35a and 37 followed the existing payment rules.
The comparison includes attachments, report rows, and the explanation
graph with the P0 snapshot normalization. The package and release
fingerprints match P0. The published fingerprint records that loader
declarations came from the production loader. [Replay pins](replay-pins.json)

## Checks

The schema registry and touched modules passed, with 67 tests covered
across the initial run and focused reruns after two test expectations
were corrected. The 12 envelope hook tests and staged envelope scan
passed. The fast lane finished with 2,373 passed and eight skipped.

## Review repairs

- The sale-migration rejection test now runs in the live lane because
  its four rejection controls repeatedly fold whole act histories. All
  four assertions still run. Timing checks on the other changed test
  modules found no additional unmarked calls near the fast-lane budget.
- Each replay part records the hash of its ordered input shard and the
  digest of each case's acts. The comparison requires each part to cover
  its shard and matches its case digests to the prepared census. The
  regression changes the same residual box 4 case from 125 to 126 and
  confirms that both a stale resume and a fresh part against the old
  census are refused.
- The published line 25b finding pins both the effective presence
  finding and the exact residual amount for the inferred positive case.
  With explicit No, the line pins only the effective finding from the
  residual bucket. Retracting the positive amount removes both the
  effective and line findings and restores the same question as the
  silent case. The correction-to-zero control still checks the exact
  replacement pin. [Control pins](replay-controls.json)
- The P0 inventory traces the shared premises and distinct conditions
  of the age and direct FTC overlaps. Both join deferred owner question
  3 as shared-capture candidates. The reviewer seat now points to the
  single safety-scan rule in `AGENTS.md`.

The repair fast lane passed with 2,373 tests and eight skips. The focused
migration and provenance run passed all six tests, and the two replay
modules passed all 46 tests. A live one-case replay accepted 125, refused
to resume the changed shard at 126, and refused to combine a fresh 126
part against the 125 census. The table above records the earlier
921-list replay.

## Final review repairs

- Replay parts accumulate batches with the same core fingerprints. Each
  case key is bound to its own act-list digest, and combine verifies those
  digests against the census. The two-batch regression covers the timing
  callers' resume pattern. The 125-to-126 control still checks both resume
  and combine.
- The P0 reproduction now uses the published replay below. The package
  tests match core v114, registry v112 and release v112 to the committed
  fingerprints. The inventory and deferred owner question 3 now include
  the one-way Schedule 1 lines 24a–24z overlap with the SSA worksheet's
  line 24z write-in absence.
- The retraction control appends the coordinator's publications and the
  retraction in order in one in-memory synthetic act history. Currency projection
  shows the prior proof, effective answer and line 25b finding moving
  from current to displaced. A second live run on that history restores
  the existing presence question. The inferred and explicit No controls
  pin both the finding id and version for each residual-bucket input.
- The line 25b v10 note now explains the inferred affirmative and the
  precedence of an explicit answer. Regenerating from v113 updates the
  rule's citizen checksum in registry v112 and the registry checksum in
  release v112. The v114 package regenerates byte for byte because its
  member pins are unchanged. The replay pin updates the release
  fingerprint to attest the corrected note. The targeted amount-only
  replay matched its pinned page change, and the full saved snapshot for
  that case matched the one produced before the note correction.

The replay module passed nine tests. The schema registry, v114 package
and full-surface replay modules passed 57 tests together. Both v114 live
tests and the 12 envelope hook tests passed. The fast lane finished with
2,375 passed and eight skipped. Mypy passed.

## Reproduce

Run from the repository root with Bash. The recipe compares the published
v114 core, registry v112 and release v112 to v113. The package tests check
these versions and both core fingerprints against the replay pins.
Resume a part with the same core fingerprints and unchanged acts for
each previously bound key. Use a fresh part for checkpoints without
per-case digests or when rerunning a key with changed acts.

```sh
set -e
evidence=docs/phases/engine-breadth/milestones/capture-once-inventory-evidence
work=$(mktemp -d)
export PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1
timeout 60 pytest tests/test_capture_once_inventory_v114_package.py
timeout 180 python3 "$evidence/probe.py" prepare "$work/inputs"
timeout 180 python3 "$evidence/probe.py" prepare-sales "$work/inputs"

pids=()
for shard in 0 1 2; do
  timeout 5400 python3 "$evidence/probe.py" shard v114 \
    "$work/inputs/input-$shard.json" "$work/part-$shard.json" --workers 2 &
  pids+=("$!")
  timeout 1800 python3 "$evidence/probe.py" shard v114 \
    "$work/inputs/sale-input-$shard.json" "$work/sale-part-$shard.json" --workers 1 &
  pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid"; done

timeout 60 python3 "$evidence/probe.py" compare "$work/inputs" \
  "$work"/part-*.json "$work"/sale-part-*.json --published v114
timeout 300 pytest tests/test_capture_once_inventory_v114_live.py
```
