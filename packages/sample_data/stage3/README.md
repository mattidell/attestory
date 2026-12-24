# Stage 3 walkthrough workspaces

Four synthetic returns for the owner's walkthrough (Stage 3 of
`docs/plans/simplification-and-python-plan.md`). Each filer is single with no
dependents. The person sets nothing about assumptions, so the package assumes
what it can. The log holds only the person's
statements and the answers no standing default may supply. Everything else is
assumed and shows in the page's assumption tree.

| Workspace | Scenario | What the return shows |
| --- | --- | --- |
| `wages-interest-student-loan` | (a) | W-2, Form 1099-INT and Form 1098-E. Reaches a refund. |
| `sales-mortgage` | (b) | W-2, a Form 1099-B with three sales (one needs Form 8949) and a Form 1098 that beats the standard deduction. Reaches an amount owed. |
| `exception-itemized` | (c) | Scenario (a), but the person says they have $17,900 of itemized deductions. That answer replaces the assumed zero and the refund changes. |
| `exception-cosigned-mortgage` | (c) | W-2 and the same mortgage, but someone outside the return also owes the loan. The product does not compute that split, so line 12e and the lines after it wait. |

Generate, check, or render the pages (into an ignored folder):

```sh
python3 tools/generate_stage3_scenarios.py
python3 tools/generate_stage3_scenarios.py --check
python3 tools/generate_stage3_scenarios.py --pages temp/stage3
```

`tools/republish_core.py` refreshes the bundles and adoption inside these logs
when content changes. To see a workspace with a posture off, save one with
`packages.tax.posture_recording.set_posture` on a copy.
