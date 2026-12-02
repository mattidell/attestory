# Track 1: a requires-blocked row names its unconditional causes

Plan: `docs/phases/engine-breadth/milestones/blocked-cause-named.md`,
Decisions 1–5. Cited artifact: `replay.py` in this directory. Per-list
results stay in the ignored `temp/blocked-cause-named/`.

## What changed

- `packages/derivation/evaluator.py`: `collect_unconditional_causes`, a
  collecting evaluation beside `evaluate` (which is unchanged). It follows
  `census.py`'s `scan` and drops the conditional tier. A cause behind an
  unknown guard, an unknown `choose` or `conditional_dependency_set`
  condition, or a later `all`/`any` arm after an unknown arm is not named.
  It names only `DEPENDENCY_ABSENT` and `SOURCE_SET_UNCLOSED` causes. Other
  categories still block the node, but their names are not questions. It
  reads through its own `AccessLog`. In an `any`, an arm that blocks but
  can only settle to true ends the `any` as settles-true, because the
  engine never reads past it once it is answered. An enclosing `all` keeps
  reading (repair, see below).
- `packages/derivation/runner.py`: in `finalize_unreached`'s requires
  branch, when the switch is on, the rule's `when` causes are appended after
  the recorded list (requires order, then any v76 later-arm names). The
  `value` causes follow when `when` is known true or can only settle to
  true. There are no duplicates. `missing[0]`, the code, the disposition and
  the pins (`[]`) are unchanged. The declaring-`block` branch, `attempt` and
  the subject dispatcher are untouched.
- `packages/tax/loader.py`: `unconditional_causes_named`, on from
  core-calculations v118 and keyed like the v76 later-arm switch. v118 is
  added to the sale-only cores, the covered-flag map and the companion
  declarations, each carrying v117's entry.
- Published (new files only): core v118 republishes v117's members, and
  everything else, unchanged. It was built with `tools/package_successor.py`.
  Registry v116 appends v118. Release v116 moves only the registry digest.
- No record version, projection change or new wording.

## Readers of a blocked row's `missing`

The P0 table (section 6) holds. One more exact reader was found:
`_line9_mixed_blocker_explanation` requires line 9's `missing` to be
exactly the three noncovered long-term subtotals plus the amounts check.
Line 9 on v117/v118 requires the identity check, not the amounts check.
That set therefore never matches on these cores, whether or not causes are
appended. The selection-refusal reader is on `attempt` rows, which do not
grow. The line 25b withholding, `_party_inputs` and Schedule D pairing
readers match single-name rows from `attempt`'s `require_paired`, which do
not grow. The live controls assert that no grown row on those rules had a
single name.

## Controls (`tests/test_blocked_cause_named_live.py`)

The P0 base persona (demo.*), made complete for v117, runs on v117 and on
v118:

1. With closures withheld, line 25a on v117 names only `w2.closure-check`.
   The page asks only the wage closure. v118 appends the box 2 family and
   the wage family, and the page asks both closures.
2. With scope answers withheld, line 25b on v118 keeps v117's list as a
   prefix and appends the no-sale box 4 effective presence. The page adds
   the no-sale box 4 question to every reason v117 showed.

3. With closures withheld, line 25b on v118 names the Form 1099-DIV box
   1a, Form 1099-G box 1 and Form 1099-R closures past the Form 1099-INT
   pairing arm, and the page asks each one (repair control).

All three controls also check that rows keep order, disposition, code and pin
count. They check that `missing` only grows, after its recorded prefix, and
only on requires-branch rows. Every page difference outside the core
version is a reason, question or `missing` difference, not a value or
disposition. With the switch forced off, both controls fail.

Unit tests (`tests/test_blocked_cause_named_collect.py`, fast lane) cover:

- the switch and the publication;
- left-to-right order with no duplicates;
- arms after an only-true `require_closed` staying reached;
- an `any` whose arm can only settle true ending as settles-true, so an
  enclosing `all` names its later closures (state and names asserted);
- arms after an unknown arm, unknown `choose` branches and
  `conditional_dependency_set` members under an unknown condition not
  being named;
- invalid causes not being named.

## Replay of the 775 recorded lists, v117 against v118

| | Count |
| --- | ---: |
| Lists: run / refused / error (same on both cores) | 76 / 688 / 11 |
| Lists with a grown row | 12 |
| Grown rows (names added) | 27 (27) |
| Blocked-line occurrences whose reasons changed | 48 in 8 lists |
| Line occurrences that lost a reason / went silent | 0 / 0 |
| Order, disposition, code, pin, prefix or duplicate violations | 0 |
| v117 snapshot digests identical to the base commit's | 775 of 775 |

The repair leaves these recorded-list counts unchanged.

Grown rows by rule (dropping `tax.us.2025.`):

| Rule | Grown rows |
| --- | ---: |
| `rule.form1040-line25b` | 8 |
| `rule.schedule-d-line3`, `-line10` | 3 each |
| `rule.f1099b-code-b-st-gain`, `-lt-gain` | 2 each |
| `rule.schedule-d-line2`, `-line9` | 2 each |
| `rule.schedule-d-line1a-gain`, `-line1b`, `-line8a-gain`, `-line8b` | 1 each |
| `rule.form1040-line16` (requires-branch row) | 1 |

The changed lines are Form 1040 lines 25b, 25d, 33, 34, 35a and 37, 8
occurrences each. They gain the no-sale box 4 question, as P0 predicted
(48 occurrences, 8 lists). P0 counted 31 unconditional rows. The other 4
are line 16's declaring-`block` rows, which the plan leaves unchanged.

## Synthetic starts (round one), v117 against v118

`replay.py --synthetic` runs round one of the P0 census's 40 demo.*
starts on both cores, after the repair.

| | Count |
| --- | ---: |
| Starts: run / error (same on both cores) | 39 / 1 |
| Starts with a grown row | 31 |
| Grown rows (names added) | 568 (984) |
| Blocked-line occurrences whose reasons changed | 265 in 31 starts |
| Line occurrences that lost a reason / went silent | 0 / 0 |
| Order, disposition, code, pin, prefix or duplicate violations | 0 |

The projection drops every question on a line when any root lacks one.
No line went silent on either corpus. P0's claim that no unconditional
root lacks a question therefore holds for the wider set as well.

## Repair (fresh review, blocking finding 1)

The first build carried over a defect from P0's `scan`. In an `any`, after
an arm that can only settle true, `scan` kept reading later arms. An
unknown later arm then made the whole `any` unknown and hid the enclosing
`all`'s later arms. Line 25b is the main case: with closures withheld, the
Form 1099-INT pairing arm hid the Form 1099-DIV, Form 1099-G and Form
1099-R closures, and lines 25d, 33, 34, 35a and 37 inherited the gap. The
fix ends the `any` as settles-true at that arm. P0's synthetic counts used
the same `scan`, so they under-count names on these lines. Its row and
recorded-list counts are unchanged.

## Suite

- Build commit: mypy clean; fast lane 2419 passed, 8 skipped; full
  `pytest` 8445 passed, 25 skipped.
- Repair commit: mypy clean; fast lane 2420 passed, 8 skipped; full
  `pytest` 8447 passed, 25 skipped, in 38 min 27 s, the same wall time as
  the build commit's run.
- An earlier full run of the same repaired code was stopped after 5.5 hours
  while the machine's load average was near 100. The rerun completed
  normally. No test reached a 900 s `faulthandler_timeout`. The slowest
  tests are earlier cores' recorded-list replays, which the switch leaves
  off.
- Collector cost: on six demo.* withheld starts, v118 makes 2,052 to 3,051
  `_collect` calls over 139 to 178 requires-blocked rules, taking about
  12 ms per run. Run times match v117. A generic node evaluates its subtree
  once after its children settle, so the cost is bounded by expression
  size times depth.
