# Track 2 stopped at Schedule D member validation

The live replay hit the charter's agreeing-twin stop condition. A
synthetic short-term Box C sale has 1,000 in proceeds, 2,000 in basis
and 1,100 in disallowed wash loss. The v109 amounts-agree result is
`agree`. Both cores record `ADJUSTMENT_EXCEEDS_LOSS` for that same
sale family.

| Synthetic list | Published v109 | Scratch v110 |
| --- | --- | --- |
| Wash adjustment of 20 | Schedule D line 3 publishes −980 | Schedule D line 3 publishes −980 |
| Wash adjustment of 1,100 | Schedule D line 3 blocks `DEPENDENCY_ABSENT` | Schedule D line 3 publishes 100. Form 8949 still blocks |

The v109 column subtotals are validation-graph consumers. The
compiler gives them the Box C member-validation prerequisite, so a
blocked member prevents the subtotals from reaching line 3. The
`rule-artifact.v17` selection subtotals used by the derived rows sit
outside that graph. Their selected path checks closure and exact
subject-result coverage, then totals the results. Every subject can
have a result even when its sale violates a family constraint.
The v13 attachment checks member validation independently, so its
disposition cannot keep the line from receiving the invalid subtotal.

The larger scratch candidate reproduced the same gap for the
short-term noncovered line and the short-term code B contribution
to line 1b. Its direct covered W line still had a compiled validation
prerequisite and blocked on the invalid sale.

Run the focused reproducer from the repository root.

```sh
PYTHONPATH=. timeout 200 python3 docs/phases/engine-breadth/milestones/sale-amounts-once-evidence/track2_blocker.py
```

The probe resolves published v109 using the package, registry and
release bytes at the ratified baseline. It constructs a scratch
successor that switches the three short-term Box C columns and keeps
the wider incumbent graph for this experiment. The successor inputs
omit the three companion member assertions. Both pairs save their
report and presentation model, with an empty error set. The probe
checks the publication acts and the exact line outcomes above.

The production package, registry, release, companion retirement and
entry changes remain pending. Full-surface replay and the Track 2
acceptance controls were not completed. The open requirement is to
preserve the member-validation prerequisite everywhere a derived sale
subtotal feeds a number, including lines that feed the attachment.
