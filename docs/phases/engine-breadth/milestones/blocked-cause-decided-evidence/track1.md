# Track 1 evidence — already-decided blockers

Core v121 carries core v120's members and admission settings forward.
Registry v119 appends its package pin. Demo release v119 points to that
registry. The inherited Form 1099-K box 4 gates include both cores, so
v121 keeps v120's recording, review and display behavior.

On core v121, collection carries a determined result separately from a
blocked evaluation. A decisive conjunction arm can settle the conjunction,
and a determined condition can select a branch. Two branches that agree in every evaluator-visible representation can
settle a result while their reads stay conditional. For other
operators, collection follows the evaluator's operand reads and uses its
operation semantics when the operands are fixed. The runner adds reached
absence and closure causes after the recorded missing names, once each.
The ordinary evaluator and scheduler still determine the disposition,
value and pins.

## Controls

All four live checks use synthetic demo.* starts from the P0 census and
assert the blocked row's ordered missing list and the saved page's
unanswered questions.

| Start | Core v121 result | Core v120 result |
| --- | --- | --- |
| Base, scope withheld | The dependents worksheet line 1 adds taxpayer age and blindness. Form 1040 line 12e asks both questions. | Both additions are absent from the row and line. |
| Foreign tax, empty start with a positive box 7 subtotal | The direct credit row adds the election and 22 scope names. Schedule 3 line 1 links all 23 questions, resolving the effective Schedule 2 scope name to its answer. | The row and line omit those additions. |
| Empty starts with and without the positive box 7 subtotal | Only the positive start receives the election and scope additions. | The positive side fails the contrast. |
| Base, empty start | The dependents worksheet adds both taxpayer causes, and line 12e asks both taxpayer questions while the spouse questions stay absent. | The taxpayer additions are absent from the row and line. |

The expression controls reuse P0's 10 cases and 58 ordinary evaluator
completions. Six cases fail on the legacy collector. Two more checks
exclude invalid and lookup causes. The operand tests exercise unknown
and invalid rounding modes, a missing keyed parameter, an invalid first
numeric operand, and an unanswered left operand with no numeric guarantee.


## Review repairs

| Finding | Repair and expression control |
| --- | --- |
| Distinct lookup keys | Match observable representations before settling a choice. Equal decimals with different scales still select distinct table keys. |
| Numeric conversion | Read the right operand only after the left is known to convert. The mixed number/Boolean choice keeps the right operand conditional, while two numeric alternatives reach it. |
| Declared block | Record its eligible cause and stop that path. A conditionally selected terminal branch also prevents a parent from inferring a settled result past it. |
| Empty maximum | Treat an empty maximum as terminal during collection and retain the missing switch. Ordinary evaluation retains its empty-fold failure. |
| Categorical comparison | An admitted left enum answer passes validation, so the right read is reached. The runner supplies the declared type before an input is bound. Both legacy names keep their order. |

Nine controls enumerate 40 ordinary completions and check that every
collected cause is reached in every completion. They verify the ordered
prefix of applicable legacy names. The legacy numeric walk could list the
right operand even when a Boolean left answer would skip it. The enum
control preserves the full legacy prefix. All five reported defects and
the nested terminal-branch control failed before repair.

Final review found that validation compares the answer's string form
with the enum. The collector now reads past an unanswered enum operand
only when every member is a string. An absent input whose enum has a
non-string member may fail and no longer settles a parent. Three
controls cover the `["yes", None]` and `["yes", 0]` comparisons and
`all(not(all(ref a, False)), ref b)`; each failed before the repair.
Rerunning the replay left every count in this note unchanged. A live
Form 1099-K box 4 binding case now also runs on core v121, and the
`statement_keys` refusal no longer names v120.

The package survey test now checks one core per case and reuses the survey
result within a worker. The slowest of the three cases took 0.38 seconds
in the focused run.

### Schedule 3 line 1 on v120

In the demo foreign-tax start, v120 shows no election or scope cards on
Schedule 3 line 1 in round one. Restoring the demo answers asked on the
page produces 16 targets and nine distinct prompts on that line in round
two. Three prompts repeat across four, three, and three cards. When the
blocking answers are all supplied and the election and scope answers
are deliberately withheld, v120 shows the same 23 targets and 11 prompt
texts as v121 round one, including five identical other-credit cards.

## Recorded replay

The replay reused P0's recorded-list loader, coordinator and comparison
in three disjoint shards with three workers per shard. Each list ran
through the published v120 and v121 stacks. The saved pages also went
through the full-surface snapshot comparator. It aliases generated
finding and act identifiers and expects the core package pin to advance
from v120 to v121. A separate pass compared every publication by symbol,
including findings outside the page graph.

| Check | Count |
| --- | ---: |
| Recorded lists | 775 |
| Saved pages | 76 |
| Matching refusals | 688 |
| Matching earlier errors | 11 |
| Published findings | 20,880 |
| Full-surface records | 1,837,478 |
| Expected core pin version differences | 44,148 |
| Other full-surface or publication differences | 0 |
| Report rows | 27,512 |
| Blocked report rows | 6,823 |
| Blocked line occurrences | 2,343 |
| Added or removed missing names | 0 |
| Lines gaining or losing a question | 0 |

All 76 v120 reports, saved presentation models and rendered HTML pages
matched the bytes captured on the base.

The repaired collector reproduced the 40-start demo census. Across 39
saved pages it appended 53 names to 16 blocked rows and added reasons on
266 blocked line occurrences. Fifteen line occurrences showed a question
new to their page. The 6,981 published findings and displayed values
matched. There were no losses from the first Track 1 census. The
dependents gains remain because the declared filing-status enum proves
that every valid answer reaches the worksheet's applicability check.

## Local checks

| Command | Result |
| --- | --- |
| `python -m mypy` | No issues in 604 source files |
| `pytest -m "not live"` | 2,444 passed, 8 skipped in 17.11 seconds |
| `pytest` | 8,524 passed, 25 skipped |

The fast lane ran by itself.
