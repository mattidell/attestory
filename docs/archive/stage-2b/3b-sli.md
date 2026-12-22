# 2B-3b · Student loan explanation

The topic's basis, said and account code retired. `line21Explanation` keeps
statement and loan names, amounts, the status, the route that counted each
statement, the current loan-cost and enrollment answers, and the worked
figures. The assumption tree carries what was said, derived, assumed,
unresolved and missing. The `basis` blocks on the statement loan-support and
combined-standing rules retired.

## What no longer appears, and where its meaning went

- **"The older yes stands in for …" sentences.** The row says the statement
  counted on the older box 1 answer. The tree's qualification node lists
  what was left unanswered.
- **"Recorded, not used".** A statement named by a reason shows no route.
  Its borrowing answers stay listed.
- **Answer history on the row.** The row lists current answers only. The act
  log keeps history, and a correction session still reports a superseded
  answer it was shown.
- **Relationship and eligibility answers on the row.** Eligibility answers
  are items on the tree. Loan names come from the inclusions.

## Retired test assertions

Tests of the account rows now assert the route, the reason and the borrowing
answers. The Track 2 control case without a second borrowing compared only
cover sentences and was removed, as were the history assertions on corrected
and withdrawn answers.
