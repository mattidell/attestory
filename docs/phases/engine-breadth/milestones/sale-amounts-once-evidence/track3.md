# Track 3 — Recorded-return migration

## Sale identity repair before migration

Core v109 used subject-scoped counts in several column-agreement rules
to detect a sale identity in another family. Retiring those rules also
removed the counts from the Code B, noncovered, and no-Form-1099-B
paths. On v110 each of those paths now checks the other families for
the current sale identity. The check publishes zero when clear and
blocks with `DEPENDENCY_INVALID` on a collision. The capital-gain
calculation then retains its v109 dependency block, and the Form 8949
and Schedule D attachments cannot publish. The check reads sale objects
and source closure. It needs no companion amounts.

The live sweep inventories the 18 directed family exclusions and the
16 directed opposite-term counts in v109. Their union yields 29
distinct sale-family pairs. The twins compare Schedule D and Form 1040
outcomes and both attachment dispositions. The same Code B identity
in both terms blocks both Schedule D lines. Removing the guard makes
both amounts publish. Separate cases check distinct Code B identities,
a superseding Box C correction that contributes once, and rejection of
a duplicate member transition in the same family.

Removal controls cover the noncovered and no-Form-1099-B guards. Each
control makes one family's v110 identity-conflict rules publish zero and
reruns every twin with a sale in that family. A twin is the guard's own
when v109 protected it by a subject-scoped count, not by a family
exclusivity that v110 keeps, and when its other family is not Code B.
Exactly those twins must then differ from v109. Five noncovered twins
fail: the two cross-term covered pairs, the two cross-term covered wash-sale
(`W`) pairs, and the noncovered pair in both terms. The no-Form-1099-B
twin in both terms also fails. The other eight noncovered twins stay
blocked by a retained guard.

Run from the repository root.

```sh
PYTHONPATH=. timeout 600 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track3_identity.py
```

## Covered-sale attachment block codes

When the sale says the broker did not report basis, the covered
family is refused. Its recorded closure can still support the recorded
column subtotal. Schedule D needs the gain line and the covered sale
count. The attachment now reports those missing prerequisites as
`DEPENDENCY_ABSENT` before reporting an unadmitted family.

The following recorded lists replay with the same blocked disposition,
code, and missing prerequisites on v109 and v110:

- `v83/returns/v80/carried_covered_both_boundaries_no/recorded`
- `v83/returns/v80/carried_covered_flag_corrected_to_no/recorded`
- `v83/returns/v80/carried_covered_flag_no_path_a/recorded`
- `v83/returns/v80/carried_covered_flag_no_st/recorded`

The missing prerequisites are retained sale counts and Schedule D
lines. The repair needs no companion facts or additional migration
class. Two synthetic twins pin the report row for both holding terms.
The control hides the recorded closure from the attachment and
reproduces `SOURCE_SET_UNCLOSED`.

```sh
proof=docs/phases/engine-breadth/milestones/sale-amounts-once-evidence
PYTHONPATH=. timeout 100 python3 "$proof/track3_block_codes.py"
PYTHONPATH=. timeout 220 python3 "$proof/track3_block_codes.py" --recorded
```

When the covered-sale closure itself is missing, the attachment still
reports missing threshold prerequisites as `DEPENDENCY_ABSENT`. The
sale-only column subtotals require the actual sale closure before
publishing zero. The v109 zeroes were backed by the retired basis
and proceeds families' separate closures. The two cases
`v84/matrix/m_absence_covered-lt` and `v84/matrix/m_absence_covered-st`
pin this distinction. The attachment coverage checks still run before
itemization or tie-out.

## Recorded migration and replay

The migration is the product's own adoption path,
`packages/tax/sale_only_adoption.py`. A workspace that adopts core v110
calls `adopt_sale_only_core`, which appends to its act log in one save:
each vocabulary v110 revises, adopted again at its successor body; a
member transition removing each current companion from its family; a
retraction of each other current finding of a retired fact type (a
companion closure answer or amounts-agree answer); then the v110
package adoption, which supersedes the earlier one. Nothing recorded is
rewritten or dropped, and the sale finding is never touched, so the
sale's amount is what v110 reads, with no note. The retirement set is
read from the v109 and v110 packages, so a return saved under any earlier
core migrates the same way. Adopting an older core appends only the
adoption. The replay tool (`tools/sale_amounts_migration.py`) calls the
same function, then the harness appends the v110 adoption and the SSA
handover as before. The published v109 stack and original act lists
remain readable.

A companion written after adoption is current, and the live run refuses
it with `RETIRED_SALE_COMPANION`. `tests/test_sale_only_adoption.py`
saves a synthetic return holding a disagreeing, a missing and an
orphaned companion under core v78, adopts v110 through its act log, and
checks that the log only grew, that no retired fact is current, and that
its run equals the Track 3 replay of the same list.

The [census](track3-census.json) lists every affected return in classes
1–3. Each entry gives the sale fact type, column, sale amount, and
companion amount. A null amount denotes the absent side. Across 775
distinct lists, there are 18 disagreeing lists (22 columns), 307
missing-companion lists (465 columns), and 66 orphaned-companion lists
(162 columns). Classes overlap across 333 lists. A missing companion in
the census changes the outcome only where the legacy calculation used it.

The three shards replayed all 775 lists on each core. The v109 census
matched its pinned 691 saved runs and 84 error keys. v110 saved 764
runs and kept 11 of those errors with the same error signature. Of the
73 removed errors, 66 name an orphaned current companion in the census
and seven name a companion still present at an earlier step in the act
history. The replay found no new error keys.

The [replay pins](track3-replay-pins.json) identify the 249 changed
lists and pin their exact differences. The [change table](track3-changes.md)
shows each one: its named sale columns with sale and companion amounts,
and every changed result with its v109 and v110 disposition, code and
value. The compare step regenerates the table and fails if it differs.
The replay checks that each of the 2,005 published v110 columns matches
the amount and input finding on its exact sale.

Each changed result on a class 1–3 list must depend on one of the
list's named columns: the v110 derived column, or the v109 companion
and its column family. Sale types, sale families and identity checks
are not starting points. Across the 249 lists:

| Check | Results | Rule |
| --- | --- | --- |
| `subtotal` | 134 | Moves by the named columns' sale amount less companion amount |
| `line` | 164 | A Schedule D gain line, Code B gain, line 7, 15 or 16 moves by proceeds less basis plus adjustment of those amounts |
| `sum` | 255 | A rule that is the same sum of refs on both cores moves by its inputs' moves |
| `rows` | 117 | An itemization replaces exactly the named companion rows with the sale amounts |
| `unblocked` | 275 | A subtotal or line blocked on v109 publishes only when one of its sales has a missing or disagreeing companion |
| `dependent` | 1,762 | Reachable from a named column only: attachments that newly publish, admission checks, Schedule D line 21, Form 1040 and credit lines, and their page fields |

The page rows use their publishing rule's check. A disagreeing companion
blocks the line on v109 through the retired amounts-agree check. The
compare step also perturbs real rows. A line moved by one more than its
sale amount, a changed result moved to an unrelated rule, and a changed
error message each fail. Form 8949 can itemize a recorded zero from the
sale where v109 had no separate adjustment row. The amount remains zero.

An error on both cores must keep its error class and path-masked message.
The 11 retained errors do.

### Dependence moved to the sale

| Recorded keys | Retired dependency | v109 | v110 |
| --- | --- | --- | --- |
| `v84/matrix/m_absence_covered-lt` | Separate long-term covered basis and proceeds companion closures | Both subtotals publish zero | Both subtotals block `SOURCE_SET_UNCLOSED` until the sale family is closed |
| `v84/matrix/m_absence_covered-st` | Separate short-term covered basis and proceeds companion closures | Both subtotals publish zero | Both subtotals block `SOURCE_SET_UNCLOSED` until the sale family is closed |
| `v81/case/t2_stage1`, `t2_stage2`, `t2_stage3`, `t2_stage4` | Short-term covered proceeds companion, still present at the point of sale removal | `FindingModelError` at the historical presence check | Saves a result based on the current sale state |
| `v81/case/t3_stage1`, `t3_stage2`, `t3_stage3` | Short-term covered wash-sale proceeds companion, still present at the point of sale removal | `FindingModelError` at the historical presence check | Saves a result based on the current sale state |

The attachment stays blocked with `DEPENDENCY_ABSENT` in both empty
covered-family cases. Their replay proof checks the precise v109
closure-mapping pins for both companion columns. The blocked lines ask the same sale-family closure questions. The seven
traces had no current orphan at the end of the recorded list. Their v109 errors
name the retired companion that was temporarily orphaned in the history.

### Controls and reproduction

The migration check requires the recorded list to be an unchanged
prefix, no retired fact to be current, every revised vocabulary to be
current at its v110 body, and the current sales to be unchanged. Its
controls skip one companion removal, rewrite a recorded sale, and append
a correction putting the companion's differing amount on the sale. Each
is rejected, and the published-column comparison also detects the
substitution. The
attachment control restores coverage-first ordering and reproduces the
code change.

The skipped-return controls run the real migration over the recorded
lists. Each control leaves out one real return. The first is a list with
a disagreeing companion. The second is a list with no named class. A
third migrates the unclassed list but keeps its v109 vocabularies. A
fourth drops a list from the replay. The replay refuses the first two
before either core runs. The migration check rejects the third, and the
coverage check rejects the fourth.

Regression tests: `tests/test_sale_amounts_once_track3_migration.py`
(fast lane: migration controls, error signature and amount checks) and
`tests/test_sale_amounts_once_track3_live.py` (Code B in both terms
keeps line 7a blocked, one twin and guard removal per guarded family,
and the Schedule D `DEPENDENCY_ABSENT` order on the v13 row path).

Run the migration from the repository root with fresh shard files.

```sh
proof=docs/phases/engine-breadth/milestones/sale-amounts-once-evidence
replay_dir=$(mktemp -d)
PYTHONPATH=. timeout 200 python3 "$proof/track3_replay.py" census "$replay_dir"

for shard in 0 1 2; do
  PYTHONPATH=. timeout 2100 python3 "$proof/track3_replay.py" replay \
    "$replay_dir/input-$shard.json" "$replay_dir/part-$shard.json" --workers 3 &
done
wait

PYTHONPATH=. timeout 60 python3 "$proof/track3_replay.py" compare \
  "$replay_dir/census.json" "$replay_dir/summary.json" "$replay_dir"/part-*.json
PYTHONPATH=. timeout 400 python3 "$proof/track3_replay.py" controls
PYTHONPATH=. timeout 900 python3 -m pytest tests/test_sale_amounts_once_track3_migration.py \
  tests/test_sale_amounts_once_track3_live.py
```

The compare step checks both the pins and the change table. Passing
`--capture-pins "$proof/track3-replay-pins.json"` rewrites both.

The full suite found a scratch package named v110 in the older
sale-question controls. Those controls intentionally replay v109
companions. The five refusals reproduce before the Track 3 migration
changes. The control now allocates an unused scratch package and rule
version, and the entire sale-question live test module passes.
