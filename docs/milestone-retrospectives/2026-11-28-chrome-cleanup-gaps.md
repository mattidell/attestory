# Retrospective: The Harness Cleans Up When Cleanup Fails

Milestone key: chrome-cleanup-gaps. Plan:
`docs/phases/engine-breadth/milestones/chrome-cleanup-gaps.md`.
Closed 2026-11-28. Tooling; no package version change.

## What happened

The chrome-cleanup-hang milestone parked three runner gaps. Track 1 made
the runner close its server and exit promptly when Chrome disposal
fails, and end the Chrome group after an interrupt during launch. The
fresh review then found seven more ways cleanup could be defeated, all
through failing or blocked input and output. Repair 1 closed them. The
track was resumed across a Codex usage limit.

## What worked

- Asking for a regression that fails on main for each gap: the builder
  found a second gap (a retained timer) only because the first fix's
  test still hung.

## What to change

- A cleanup charter should list the failure surfaces up front: every
  promise, write, pipe, connection and child process the path touches.
  The plan named only the parked symptoms, and the review found the rest.
- A fake process in a process-group test needs a child, or it cannot
  show that the whole group ends.
