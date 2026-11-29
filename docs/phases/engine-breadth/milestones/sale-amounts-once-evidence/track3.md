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

Run from the repository root.

```sh
PYTHONPATH=. timeout 250 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track3_identity.py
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
