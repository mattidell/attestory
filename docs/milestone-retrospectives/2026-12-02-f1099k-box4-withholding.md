# Retrospective: Form 1099-K Withholding Reaches Line 25b

Milestone key: f1099k-box4-withholding. Plan:
`docs/phases/engine-breadth/milestones/f1099k-box4-withholding.md`.
Closed 2026-12-02. Core v120, registry v118, release v118; content
successors with runner, projection and page change; no schema file.

## What happened

form-1099-withholding had left Form 1099-K box 4 off line 25b because a
family on the published box 4 fact would change its existing uses. P0
on core v119 found a nonzero box 4 blocked the bottom line with no
question, and a box-4-only assertion was silently left out. It designed
a new box 4 fact with its own family, closure and subtotal, so no
published file or kernel change was needed. Track 1 built it on Codex.
The fresh review blocked twice: statement review still read the old
fact after a re-answer, and the rendered explanation ended at an
unlabeled "Recorded input". It also found that the new closure hid the
Form 1099-B question v119 showed, and that the replay test compared two
candidate runs. Codex hit its usage limit partway through the repair; a
Claude builder adopted its uncommitted edits and finished them. The
v119 control now compares against a snapshot produced on the base. The
final review found the earlier questions still hidden when the closure
was answered but an amount was missing, and that the Schedule 1 line 10
stop removed by the loss-reason successor was stated only in the
evidence; a second repair and the closeout fixed both.

## What worked

- Reading the rule as the code enforces it found a route through new
  ids rather than a published-file edit or a refusal.
- A reviewer that re-answered an upgraded statement and expanded the
  rendered explanation found both blocking defects; neither showed in
  values alone.

## What to change

- A replay control compares against a snapshot produced on the base,
  never against a second run of the candidate.
- When a successor rule adds a guard, a test checks that every question
  the predecessor showed in the same round still shows.
- A successor that removes a stop on another line is named in the
  Decisions and the Outcome, not only in the evidence.
- A unit that stops mid-repair leaves its edits uncommitted for the
  next builder to adopt; the resume brief names them file by file.
