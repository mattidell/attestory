# Retrospective: Each Borrowing-Wide Answer Names Its Statement

Milestone key: claim-names-statement. Plan:
`docs/phases/engine-breadth/milestones/claim-names-statement.md`.
Closed 2026-11-30. Projection and page change; no ADR.

## What happened

mortgage-explanation-membership gave each payment comparison its own
claim slot but left the page drawing every claim as title and value, so
two statements' rows read alike. Track 1 traced every reader of the
claims, added the statement's report-card heading to each
statement-keyed claim, appended it on both page copies, and made the v4
validator require it exactly there. The controls render the product page
from a live run and fail on the base. The review was ready with notes:
C1 promised distinct rows, which fails when two statements share label
and payer; the foreman qualified C1 to the parked ADR 0089 decision and
added a test for the validator's refusals.

## What worked

- Reusing the report card's heading kept one name per statement on the
  page and needed no new decision about labels.

## What to change

- A contract that promises distinct text should name the label inputs it
  depends on; the stock synthetic pair shares every label, so it cannot
  show distinctness.
