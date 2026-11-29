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
