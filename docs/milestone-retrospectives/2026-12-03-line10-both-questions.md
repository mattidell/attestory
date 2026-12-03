# Retrospective: Schedule 1 Line 10 Asks Both Questions at Once

Milestone key: line10-both-questions. Plan:
`docs/phases/engine-breadth/milestones/line10-both-questions.md`.
Closed 2026-12-03. Core v122, registry v120, release v120; runner
change; no schema file.

## What happened

P0 (a Claude builder while Codex was at its limit) found that line 10
asked the Form 1099-K closure a round late because selection rules never
got the v118 cause-collecting step; the unresolved-statement wait was
correct. It recommended line 10 alone. The foreman widened the decision
to every selection rule, since naming one rule id would leave the same
gap on 26 others. Codex built it. The fresh review blocked three times:
the wider step dropped closure links v121 showed on line 10, flipped a
covered wash-sale block code by feeding an appended family into the
covered-basis rewrite, and named causes from a declaration that another
completion would not select. The repair classifies first, never removes
a question, and appends only when the selection is fixed. The final
review found that an answer can create the source that moves a default
onto a path; a last repair makes a default append only what every path
reaches. The counts did not shrink: every affected rule reaches the same
closure on each declaration.

## What worked

- A reviewer who asked "can the selection itself change?" found the
  unsoundness the completion controls did not cover, because those
  controls enumerated inside one declaration.
- Replay guards that compare question sets, codes and first causes line
  by line made "append only" checkable rather than asserted.

## What to change

- When a foreman widens a P0 recommendation, the Decisions name the new
  risks the narrow route avoided (here: selection that depends on an
  unanswered input, and appended names reaching code classification),
  so the build controls cover them from the start.
- Explanation-only data is kept apart from the values that decide a
  code, by construction, not by ordering.
