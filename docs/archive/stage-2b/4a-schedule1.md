# 2B-4a · Schedule 1, Parts I and II

The nine Part I scope answers and the thirteen Part II adjustment-scope
answers now resolve on layered rules. Each node keeps its published question.
Readers of a raw answer now read the matching `-effective` symbol. The two
existing wrappers, line 15 and line 24z, keep their published symbols and
become layered `any_proves` rules.

## Standing defaults

Every Schedule 1 scope question in this area is a Tier 2 scope exclusion.
While ordinary defaults are on for scope `schedule1`, an unanswered node
takes `"yes"` (the named item is absent). The 2025 Schedule 1 instructions
treat those lines as empty unless the filer has the named income or
adjustment. A W-2-only return with both postures on therefore reaches line 37
with no Schedule 1 question asked, and the assumption tree shows each
assumed item.

Proof-backed nodes still take that standing default. A zero proof means
either silence or a non-proving answer, so it does not by itself settle the
node; the standing default does, while the posture is on.

## Proofs

- Line 15 still reads `schedule2-partii-scope.no-line21-additional-taxes-current-yes`.
  That proof stays: Schedule 2 still owns it, and 2B-4b or 2B-4g retires it
  when no reader remains.
- Line 24z now reads the line 25 answer as a fact-type child. The
  `no-line25-other-adjustments-current-yes` proof retired; nothing else read it.
- Line 20's `current-yes` proof stays. The Social Security IRA wrapper still
  reads it.

A shortcut `"no"` against a proving child is `LAYER_CONFLICT` (decision 5).
The old wrappers let the shortcut win and skipped the proof.

## §5a item 7

None of the 26 `"no"`-is-material questions listed in
`docs/plans/question-rationale/report.md` belongs to this area. The Schedule 1
questions keep their inverted group wording. Standing defaults absorb the
absence while the posture is on; with the posture off the same questions are
asked.

## Recording

These answers have no topic recorder. The live witness saves one through
`record_answers_durably`, which already goes through `answer_supersession.py`.

## Corpus

`compare --summary` over 936 lists, with the new effective rules and symbols
declared added, the line 25 `current-yes` proof declared retired, and the
raw and effective names declared pinned:

- added: 20 rules, 74880 paths
- retired: 1 rule, 3744 paths
- dependency change: 7 rules, 3760 paths
- value change: 23 paths on `rule.attachment.schedule-1`

The 23 value changes are the Schedule 1 attachment completeness answers
renaming from the raw scope facts to the matching `-effective` symbols.
Every answer value stays the same, and no page line changed. That rename is
the reader retarget, not a tax-value change. `refresh` rewrote
`tests/fixtures/reference_outputs/records.json.xz`.

## Left for later lanes

`schedule1-part1-scope.no-sch1-other-income` stays in the vocabulary and is
unread; line 10 reads the W-2G successor. Other areas' layered rules are out
of scope. The 2B-2c exact-sums item stays with 2B-4e.
