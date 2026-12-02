# Retrospective: A Blocked Line Names Every Cause It Can Know

Milestone key: blocked-cause-named. Plan:
`docs/phases/engine-breadth/milestones/blocked-cause-named.md`.
Closed 2026-12-02. Core v118, registry v116, release v116; runner and
evaluator change; no schema file.

## What happened

P0 ran a shadow evaluation that keeps going past every blocking node
over the recorded lists and synthetic starts. It never changed a
disposition, code or value, and it found knowable causes hidden behind
the first: the Form 1099-B no-sale box 4 question on line 25b, and a
line 25a box 2 closure that had slipped to round two since core v77. It
also showed that naming causes behind an unanswered condition would
silence 1,465 recorded line occurrences (a pre-repair census count), so the design named only
unconditional causes, gated on a core v118 switch. Track 1 built it.
The fresh review blocked on the collector's `any`: an arm that can only
settle true did not end the `any`, so line 25b missed three income
forms' closures. The repair fixed it. One full suite during the repair
ran 5.5 hours under a machine load near 100; a rerun of the same code
took 38 minutes, and profiling put the collector at about 12 ms a run.

## What worked

- A shadow census that asserts it changes nothing answered both "how
  often" and "is it safe" before any production edit.
- Splitting causes into unconditional and conditional turned an open
  parked item into a rule with a measurable boundary.

## What to change

- A collecting evaluator must mirror the real evaluator's short-circuits
  exactly; test the returned state, not only the names, and nest `any`
  inside `all`.
- A suite run far past its usual time is checked against machine load
  before code is blamed; a `faulthandler_timeout` run names a real hang.
- The build copied the P0 census's scan logic, so the census carried
  the same `any` defect. The repair re-ran the v117-vs-v118 replay but
  not the census; P0's committed counts predate the repair. A repair to
  logic shared with evidence re-runs that evidence.
