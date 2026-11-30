# Schedule 8812 line 2b Track 1

## Build before review

Core v116, published registry v114 and release v114 adopt the P0 design.
The package, release and citizen files were generated against the
fetched `github/main` publication surface. Registry v114 retains the
v113 citizen and package rows and appends citizens (eight as first built,
nine after the review repair) and the v116
package. Release v114 attests the successor registry. The latest core
selector picks v116. The resolver still selects an older release and
registry from a saved adoption pin. Core v116 carries forward the v115
companion and value-domain declaration, covered-flag refusal map, and
sale-companion retirement.

Schedule 8812 line 2b publishes zero when the current direct answer
records that both Form 2555 amounts are absent. As first built, the SSA
or EIC whole-form absence proof could settle the line without that answer;
after the review repair (B2 below) only the EIC whole-form absence answer
can, and the legacy SSA absence assertion no longer proves it. A current
SSA answer that a form is filed routes to the amount question even when EIC
would otherwise prove absence. The question names both amounts and
includes the spouse on a joint return.

Lines 2a and 2c use the current explicit territorial answer or the
one-way SSA territorial proof. Line 2d sums the three resolved
components. Line 3 also requires AGI. The CTC filer and spouse gates,
the ODC gates and the ACTC earned-income gate retain their v115 rules.
Line 2b is the only rule that reads the raw amount answer. Lines 2a
and 2c and the existing current-value proof read the raw territorial
answer, as verified by the dependency walker.

## Replay before review

Six shards compared the saved presentation model and derivation report
on v115 and published v116. The census contained 1,335 act lists and
matched the [P0 census](replay-pins.json), with SHA-256
`8f5ea8a34da976a4090fef4d12892712c17d8adc09d42390936898678f2bbd2f`.
Both cores saved 1,323 lists and had the same 12 pinned migration
errors before derivation. All 215 new controls matched their expected
component findings.

| Histories | Lists | Changed saved pages | Line 2d held / newly resolved | Line 3 held / newly resolved |
| --- | ---: | ---: | ---: | ---: |
| Recorded fixtures | 775 | 0 | 0 / 0 | 0 / 0 |
| Inherited synthetic controls | 345 | 49 | 21 / 6 | 8 / 6 |
| New P0 controls | 215 | 101 | 120 / 10 | 48 / 10 |

Every value published by both cores agreed. The additions to the
derivation record account for changes to the internal saved surface
of 764 successful recorded histories. All 40 controls with consistent
Form 2555 and Schedule 1 answers held line 2d on v116. Schedule 1
already held line 3 on v115 in those controls.

Every per-case comparison delta matched P0, with aggregate SHA-256
`02fbd5f029adc5ec17c4d894e9bae7400f83fb2fe3ee2ad26369f5078134edae`.
Three inherited M1 statement controls had different absolute snapshot
hashes from P0 on both sides of the comparison. Targeted reruns of
those histories produced identical results on scratch and published
v116. Two reruns matched the P0 absolute hashes as well. The combiner
records absolute hash differences alongside the case pins and checks
the full comparison delta for each case.

## Tests before review

The targeted run passed 65 tests, including the schema registry and
envelope tests. The live tests assert the saved findings for lines
2a–2d and 3 on the CTC and ODC paths, save and correct both answers
through the act log, and rerun a predecessor by its adoption pin.
The static dependency check found zero unresolved computation members
and zero stale allowlist entries. Mypy passed for the four changed test
modules.

The fast-lane run alongside replay hit a 3-second test budget. After
the replay finished, the fast lane passed 2,389 tests with eight skipped.

## Repair after review

This unit adopted an interrupted builder's committed B1–S3 repairs and its
in-progress S4 probe, review-link projection, and live-test edits, then
finished the remaining S4 assertions, the seeded replay, and this record.

- **B1.** A saved v115 return adopts the v116 amount vocabulary and package
  in one append batch. Its first v116 run gives line 19 a question reference
  and the exact return-year answer target. The live test records and corrects
  the answer using that target.
- **B2.** The legacy SSA absence assertion leaves the housing deduction
  unaccounted for. The independent EIC whole-form absence answer can still
  settle line 2b, subject to the current SSA filing check. The legacy
  housing-only control holds lines 2b, 2d and 3. The independent whole-form
  absence control publishes all three.
- **S1–S2.** Both direct questions ask about absence for the filer and a joint
  spouse. A `yes` records absence for both. A `no` records presence for at
  least one. When a recorded Form 2555 amount holds the calculation, the page
  explains the limitation and links the current answer for review or correction.
  Missing and retracted answers use the unanswered question with `unanswered`
  and `stale` scopes, respectively. Registry v114 appends nine citizens and
  the rebuilt v116 package. Release v114 attests the rebuilt registry.
- **S3.** Live tests check the assertion pins on the direct answer and on the
  A15 and EIC proofs, the component finding IDs on 2d, and the line 1 and 2d
  finding IDs on 3. They cover unchanged amounts after same-value corrections
  and the loss of dependent publications after retraction.
- **S4.** The recorded-page comparison includes normalized question references
  and their groups. Synthetic route checks assert the exact reason link, fact
  and identity keys, question producer version and answer status. The five
  pinned routes are unanswered and current Form 2555 amounts, a retracted
  amount, and unanswered and current territorial answers, each on line 19.

`packages/derivation/presentation_projection.py` keeps a current Form 2555
amount's answer target as the linked prompt "Review your recorded answer
about Form 2555 amounts." and appends the declared answer-explanation as an
unlinked reason. The unanswered amount question is reserved for missing or
retracted authority. `tests/test_sch8812_line2b_v116_live.py` asserts that
split on a saved joint history, and the replay pins the current-amount route.

The repaired full-surface replay used `PYTHONHASHSEED=0`. It reconstructed
1,335 act lists. Both cores saved 1,323 lists and had the same 12 pinned
migration errors. Census SHA-256
`d45db1a100c258e1bf02f9460258eb240da17c048eb76110e7e9263254fac49a`.
All 215 new controls matched. No recorded saved page moved.

| Histories | Lists | Changed saved pages | Line 2d held / newly resolved | Line 3 held / newly resolved |
| --- | ---: | ---: | ---: | ---: |
| Recorded fixtures | 775 | 0 | 0 / 0 | 0 / 0 |
| Inherited synthetic controls | 345 | 54 | 26 / 6 | 13 / 6 |
| New controls | 215 | 111 | 130 / 10 | 54 / 10 |

The extra held 2d and 3 publications against the before-review replay are
the B2 cases whose legacy SSA absence no longer proves line 2b. Extra page
changes come from the new question wording, the review link, and including
normalized question references in the page comparison. Aggregate comparison
delta SHA-256
`21204befa45996fb02115119d1ab41dc6773b2ab5436c849c8959efd3bd70490`.

Four inherited M1 statement controls have different v115 absolute snapshot
hashes from P0: `m1-stmt-contradict`, `m1-stmt-open-agreed`,
`m1-stmt-open-silent`, and `m1-stmt-silent`. Their saved pages did not
change. The projector appends Form 1098 box observations in current-finding
set order, so `PYTHONHASHSEED=0` and `42` swap box 2 and box 3 in
`mortgageBorrowingExplanation.reports[].boxObservations`. The fact type,
finding ID and value move together at each of the two positions. The replay
keeps seed `0`. Park that display-order dependence on the roadmap at
closeout.

The repaired pins are in [track1-replay-pins.json](track1-replay-pins.json).

## Reproduce

Run from the repository root on a tree with cores v115 and v116,
including the committed P0 and prior replay inputs. The shard argument
`v116` selects the published package, registry and release by their
coordinates and uses the production loader declarations. The combiner
requires disjoint, complete case coverage and verifies each act-list digest,
both published fingerprints, the pinned error set, the controls and the exact
synthetic question routes. The capture uses a fixed hash seed to preserve the
observed Form 1098 box order for comparisons.

```sh
set -e
E=docs/phases/engine-breadth/milestones/sch8812-line2b-evidence
WORK="$(timeout 10 mktemp -d -t attestory-sch8812-track1)"
export TMPDIR="$WORK" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
timeout 420 python3 "$E/probe.py" prepare "$WORK/inputs"
pids=()
for shard in 0 1 2 3 4; do
  timeout 3600 python3 "$E/probe.py" shard v116 \
    "$WORK/inputs/batch-$shard.json" "$WORK/part-$shard.json" --workers 2 &
  pids+=("$!")
done
timeout 1200 python3 "$E/probe.py" shard v116 \
  "$WORK/inputs/schedule1-input.json" "$WORK/part-schedule1.json" --workers 2 &
pids+=("$!")
for pid in "${pids[@]}"; do wait "$pid"; done
timeout 180 python3 "$E/probe.py" combine "$WORK/inputs" \
  "$WORK/track1-replay-pins.json" "$WORK"/part-*.json --published v116
timeout 30 cmp "$E/track1-replay-pins.json" "$WORK/track1-replay-pins.json"
```

```sh
timeout 420 pytest tests/test_schema_registry.py \
  tests/test_sch8812_line2b_v116_package.py tests/test_sch8812_line2b_v116_live.py \
  tests/test_broad_answers_prove_v115_package.py tests/test_noncovered_sales_v78_switch.py \
  tests/test_sale_only_adoption.py tests/test_presentation_question_groups_v3.py \
  tests/test_answer_explanations_v109_live.py tests/test_envelope_hooks.py
timeout 420 pytest -m "not live"
timeout 30 python3 tools/required_versus_read.py static
```
