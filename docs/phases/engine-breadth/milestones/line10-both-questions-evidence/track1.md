# Track 1 evidence

Core v122 gives every selection rule the v121 cause collector when its
selected declaration is blocked on a missing requirement. Collection uses
the same environment as evaluation, including recorded-column admissions
and declared subject results. It collects mapped closure questions from
the guard and visits the value after the guard actually evaluates true.
The runner classifies the original block first. Each additional cause
appears once, after the classified missing list.

Core v122 inherits v121's members and admissions. Registry v120 appends
the core pin and demo release v120 points to that registry. The existing
Form 1099-K box 4 gates include the successor.

## Controls

| Demo start | v121 | v122 |
| --- | --- | --- |
| No statement, family open, one absence answer withheld | Row and line 10 name only the absence answer | Row appends the 1099-K family and line 10 asks both questions |
| Supported statement, family open, one absence answer withheld | Same absence-only result | Same two questions on the statement path |
| Unresolved statement, family open, one absence answer withheld | Row names the absence answer and line 10 also shows the statement reason | Row appends the 1099-K family and line 10 adds the closure question beside the existing reason |
| Empty start | Line 10 row omits the unemployment and 1099-K families | Row appends unemployment then 1099-K. The line adds the 1099-K closure to the questions it already asks. |
| Empty start, Form 8949 short-term proceeds subtotal without Form 1099-B | Row names member validation | Row appends the family. Schedule D line 3 already asks its closure question on both cores. |

The five row-growth expectations fail on v121. The four line 10 controls
also check the change in unanswered question targets. The sale control
checks the existing question on Schedule D line 3. The demo replay found
the questions new to the page in the student-loan starts, where the
Form 1098-E closure propagates to 27 lines per start.

Schedule D line 3's own guard checks the sale family closure, which is
why the question is already available on v121.

## Review repair

With all ten Part I absence answers supplied and unemployment closure
open, line 10 keeps every v121 closure link and the existing statement
reason. The live control repeats with both families open. The selection
explanation records mapped closure questions. The unresolved 1099-K
marker stays on the ordinary evaluation path. With both families open,
v121 linked one closure, pre-repair v122 linked none, and repaired v122
links both.

The covered wash-sale control uses a short-term sale reporting basis
as unreported. All three subtotal rows and the admission check keep
`DEPENDENCY_ABSENT` and the v121 missing prefix. The covered-basis
rewrite sees the original missing list before explanation names are
appended.

The in-memory selector control completes an input with 0 and 1. The
derived activity can move from a default that waits on closure to a
path that publishes. An input binding that can add a selector source
also leaves the path uncertain. The runner adds causes only when source
presence fixes the selection across input completions. A separate
control checks that the Form 1098-E closure is reached by both the
populated and empty worksheet declarations. Pre-repair v122 failed
both selector controls by appending the default's closure.

The student-loan live start adds one Form 1098-E card linked from
Form 1040 line 11a. The empty return continues to group its existing
Form 1099-K question in one card.

Final-review repair: an answer can record a selector's member source,
so a default declaration appends only the names every non-inert path
also reaches. An inert path has guard `true` and a literal refusal as
its value. The in-memory "recorded" selector control now appends
nothing. A separate control records an answer-recorded member: a
closure reached by the default alone is not appended, while one reached
by both declarations, or beside an inert path, is. The replay below was
rerun after this repair and every count is unchanged.

Guard controls pass on both cores. A confirmed family leaves only the
absence requirement on the row, with or without a statement. For an
unresolved statement, an answered guard of “no” makes the line
inapplicable and “yes” names the unresolved symbol. With the family
open, either answer still blocks on closure. The expression control
enumerates all 1,024 assignments to the ten absence answers with the
family open and again with it closed. The ordinary evaluator reaches
the open family in every assignment and reaches the unresolved symbol
only when the family is closed and all ten answers are “yes.”

## Census

The first Track 1 replay matched the P0 generic hook. The repair used
`census.py --track1` for the demo starts and three disjoint recorded shards
with three workers each. Each saved v122 page ran a second time with
the switch off for the P0 protected-output comparison. The repair also
compared v122 directly with v121 and checked every saved line's linked
question targets, scopes and active codes and every report row's code
and first missing name.

The first Track 1 replay compared hashes of the v121 model and report
bytes from runs with the pre-change and current runners. The unresolved,
unconfirmed v121 demo also matched rendered HTML bytes. The repair
repeated the byte comparison on the demo starts.

| Check | Recorded lists | Prior demo starts | Targeted demo starts |
| --- | ---: | ---: | ---: |
| Lists or starts | 775 | 40 | 24 |
| Saved pages | 76 | 39 | 24 |
| Matching refusals / errors | 688 / 11 | 0 / 1 | 0 / 0 |
| Report rows | 27,512 | 14,466 | 8,736 |
| Lines checked against v121 | 6,536 | 3,354 | 2,064 |
| Blocked line occurrences | 2,343 | 2,144 | 715 |
| Rows gaining names | 48 | 731 | 6 |
| Names appended | 48 | 755 | 6 |
| Blocked lines gaining a sentence | 0 | 702 | 174 |
| Lines whose linked question set grew | 0 | 702 | 174 |
| Lines with a question new to their page | 0 | 81 | 0 |
| New question occurrences counted once per page | 0 | 3 | 0 |
| Protected-output violations | 0 | 0 | 0 |
| Rows checked for the missing prefix | 27,512 | 14,466 | 8,736 |
| Rows whose v121 `missing` is not a v122 prefix | 0 | 0 | 0 |

"Blocked lines gaining a sentence" counts lines that gain a reason
sentence against the switch-off v122 page. "Lines whose linked question
set grew" compares each saved line's question targets and scopes on
v122 with v121; the same lines grew. The prefix check compares each
report row on a saved page, in order: every v121 `missing` list is an
ordered prefix of the v122 list.

The protected comparison covers dispositions, codes, missing order and
first cause, pins, publications and line values. Recorded-page question
state was identical. Nine recorded v122 presentation models serialized
the 48 appended names in their embedded disposition records. Those
records were the only byte-level page difference from enabling the
switch on the recorded corpus. All saved lines retained their v121
question scopes. The counts match the first replay because the repaired
failure starts are separate controls and the rules that grew in the
census still had fixed selection and mapped closure questions.

## Local checks

| Command | Result |
| --- | --- |
| `python -m mypy` | No issues in 605 source files |
| `pytest -m "not live"` | 2,456 passed, 8 skipped |
| `pytest` | 8,559 passed, 25 skipped |

The fast lane ran by itself.
