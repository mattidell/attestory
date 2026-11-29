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
distinct lists, there are 18 disagreeing lists (22 columns), 88
missing-companion lists (181 columns), and 66 orphaned-companion lists
(162 columns), 116 lists in all. A noncovered or no-Form-1099-B sale
whose column (g) is zero and has no companion is no class: v109
recorded no adjustment row for it, and v110 itemizes none (below). A
missing companion in the census changes the outcome only where the
legacy calculation used it.

The three shards replayed all 775 lists on each core. The v109 census
matched its pinned 691 saved runs and 84 error keys. v110 saved 764
runs and kept 11 of those errors with the same error signature. Of the
73 removed errors, 66 name an orphaned current companion in the census
and seven name a companion still present at an earlier step in the act
history. The replay found no new error keys.

The [replay pins](track3-replay-pins.json) identify the 125 changed
lists and pin their exact differences. The [change table](track3-changes.md)
shows each one: its named sale columns with sale and companion amounts,
and every changed result with its v109 and v110 disposition, code and
value. The compare step regenerates the table and fails if it differs.
The replay checks that each of the 2,005 published v110 columns matches
the amount and input finding on its exact sale.

Each changed result on a class 1–3 list must depend on one of the
list's named columns: the v110 derived column, or the v109 companion
and its column family. Sale types, sale families and identity checks
are not starting points. Across the 116 classed lists:

| Check | Results | Rule |
| --- | --- | --- |
| `subtotal` | 58 | Moves by the named columns' sale amount less companion amount |
| `line` | 0 | A Schedule D gain line, Code B gain, line 7, 15 or 16 moves by proceeds less basis plus adjustment of those amounts |
| `sum` | 0 | A rule that is the same sum of refs on both cores moves by its inputs' moves |
| `rows` | 3 | An itemization replaces exactly the named companion rows with the sale amounts |
| `unblocked` | 275 | A subtotal or line blocked on v109 publishes only when one of its sales has a missing or disagreeing companion |
| `dependent` | 1,599 | Reachable from a named column only: attachments that newly publish, admission checks, Schedule D line 21, Form 1040 and credit lines, and their page fields |

The page rows use their publishing rule's check. A disagreeing companion
blocks the line on v109 through the retired amounts-agree check. The
compare step also perturbs real rows. A line moved by one more than its
sale amount, a changed result moved to an unrelated rule, and a changed
error message each fail.

### Numeric form and zero rows

v110 keeps v109's numeric form and Form 8949 rows. On v109 a noncovered
or no-Form-1099-B sale recorded column (g) only when it had an
adjustment, so a sale with no adjustment had no row and its subtotal was
the closed family's literal zero. The v110 derived adjustment for those
four sale types publishes the literal 0 when the sale's
`wash_disallowed` is zero, and attachment-rule.v14 (`omit_zero_rows`)
leaves a zero result off Form 8949 Boxes B, C, E and F column (g). The
result still counts toward its subtotal, coverage and pins. The runner
and projector share `itemized_subject_results`. Column (g) is entered
only with an adjustment code, so no zero row is required. Code W and
code B columns, whose v109 companion was always recorded, still itemize
a zero. The replay shows no change that is only a change of form
(`4000` to `4000.0`) and no added zero row; the earlier 124 such lists
no longer change.

### Missing companion where v109 published zero

On these lists the v109 column family was closed without the companion,
so its subtotal published 0; v110 publishes the sale's amount. Each is
the missing-companion class, and the lines that read it were blocked on
v109. 32 subtotals on 29 lists (each Track 0 case and its recorded
return): code B `a_adjustment_row_missing`, `a_basis_row_missing`,
`a_proceeds_row_missing`, `x_d_adjustment_row_missing`,
`x_d_basis_row_missing`, `x_d_proceeds_row_missing`; covered
`a_duplicate_on_direct` (proceeds and basis); noncovered
`carried_probe_e_basis_scalar_missing`,
`carried_probe_e_proceeds_scalar_missing`, `v80_d3_b_basis_missing`,
`v80_d3_b_proceeds_missing`; no Form 1099-B `v80_c_basis_missing`,
`v80_c_proceeds_missing`; and, recorded once each,
`n_covered_basis_row_missing`, `n_w_adjustment_row_missing` and
`p0_d8_covered_rows_missing` (proceeds and basis). The
disagreeing `x_basis_row_is_corrected` pair also moves from a published
0.0 companion to the sale's 3,000.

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
`tests/test_sale_only_adoption.py` covers the product adoption. Tracks 1
and 2: `tests/test_sale_amounts_once_admission.py` (fast lane: the amount
and box 1g flag question links and their refusals; live lane, because it
validates all of v110: `ATTACHMENT_ROW_SOURCE_CONFLICT` and four
`ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH` mismatches) and
`tests/test_sale_amounts_once_controls_live.py` (the projector refusing
deleted, duplicated, reordered and forged-id rows; successor admission
controls; sale entry and correction validating before append;
`RETIRED_SALE_COMPANION`).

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
