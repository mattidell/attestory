# Retrospective: The Chrome Cleanup Tests Pass Reliably on CI

Milestone key: chrome-cleanup-flake. Plan:
`docs/phases/engine-breadth/milestones/chrome-cleanup-flake.md`.
Closed 2026-11-30. Test fixture change only; no ADR.

## What happened

The f1098-box-order PR needed three full CI runs on one head because the
Chrome process-group cleanup test failed twice, on a different subtest
each time. Track 1 counted the failures in recent CI logs, reproduced
both under local load, and traced them to the synthetic helper: it
created files without bound while waiting to be killed, so removing the
profile could take longer than its budget. The fix kept the budgets and
bounded the writer. The review found that the bounded writer had also
removed the test's power to catch a cleanup that removes the profile
before the group ends, because nothing was left writing to show the
race. The repair added an ordering assertion: the group must have ended
when removal begins. Codex Sol built, reviewed and repaired.

## What worked

- Mutation checks named in the charter (no SIGKILL, no removal) caught
  most of what the fix had to keep; the reviewer's added mutation caught
  the rest.
- Reading the CI logs first gave the failure rate and subtests, so the
  fix was sized from evidence, not from raising a timeout.

## What to change

- When a test fixture is made cheaper, list what each subtest proves and
  check each against a matching mutation; a side effect of the old
  fixture may have been carrying an assertion.
