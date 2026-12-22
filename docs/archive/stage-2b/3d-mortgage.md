# 2B-3d · Mortgage explanations

The topic's `basis.py`, its effective-answer and conflict code, and the line 8a
`basis` block retired. `mortgageBorrowingExplanation` (now v5) keeps statement
and borrowing names, box observations, the reason result, the statement's own
answers, borrowing-wide claims, payment comparisons and the line 8a record.
`mortgageInterestExplanation` (now v2) keeps the statement, amounts, conclusion
and recorded answers.

## What no longer appears, and where its meaning went

- **`effectiveAnswers` and `answerConflicts`.** Each effective answer is a node
  on the assumption tree. A conflict shows both sides there, and the page says
  the person corrects whichever is wrong.
- **Conflicts on a denied, unresolved or withdrawn link.** No longer called
  out. The statement is not part of that borrowing, so no rule weighs its
  answer against the borrowing's. Both answers and the link status still show.
- **"Used in line 8a" / "recorded, not used".** Dropped for effective answers.
  Borrowing-wide claims still say which were used.
- **`declaredDefaults`.** Assumed defaults are tree nodes with their parameter
  and posture.
- **Line 8a `basis`.** The limits moved into the description of the
  `qualified` reason, which both mortgage cards show, and, for a linked
  borrowing, into `left_with_person` on the proceeds-use node.
- **Earlier saved block versions.** No longer read. A saved presentation that
  carries one is reported as needing recalculation.

## Retired test assertions

The answer-label test that swapped a bundle out of the resolved package went
with `basis.py`; labels now come from the fact types the workspace recorded its
answers under. Assertions on legacy v1 and v3 borrowing blocks, on `basis`
groups and on per-answer consumption were removed. The pin-selection test is
now `tests/derivation/test_presentation_producing_rule.py`.
