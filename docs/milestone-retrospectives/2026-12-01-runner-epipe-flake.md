# Retrospective: The Runner Output-Failure Test Passes Reliably on CI

Milestone key: runner-epipe-flake. Plan:
`docs/phases/engine-breadth/milestones/runner-epipe-flake.md`.
Closed 2026-12-01. Test change only; no ADR.

## What happened

PR #333's suite shard 2 failed
`tests/test_presentation_runner_cleanup.py::test_report_epipe_survives_held_observation[deadline]`
with `timed out waiting for stdout-epipe` in 4.326 s (one failure across
fifteen sampled CI runs). Local macOS runs under load did not reproduce the
timeout, so the first two builder attempts patched the probe and `run.mjs`
to pre-mark `stdout-epipe` ahead of the `stdout.write` callback. Fresh review
and foreman inspection rejected both attempts: pre-marking bypassed or raced
the real callback, prepended a NUL byte on open streams, and broke
`"output": "observation"` tagging.

With owner approval, a temporary diagnostic probe ran unmodified `run.mjs`
and unmodified `runner-cleanup-probe.mjs` on the actual Linux `ubuntu-26.04`
CI runner (4 vCPUs, Node v24.22.3). That run proved `run.mjs` never drops
EPIPE across `OUTPUT_DRAIN_MS`, confirmed the one-turn gap between
`observation-writing` and `stdout-epipe`, and measured loaded maxima of
4.751 s to `observation-writing` and 5.920 s to exit against 4 s / 5 s test
budgets. The clean build left `run.mjs` and the probe untouched, sized test
waits to 10 s (7 s on stalled DevTools read) strictly below every backstop
timer, checked `stdout-epipe` after `communicate` on the deadline path while
keeping the pre-`SIGTERM` wait on interrupt, and made `wait_for_file` fail
fast with exit diagnostics. A fresh high-effort review caught one blocking
evidence misattribution and two minor items, all closed in a 15-turn repair.

## What worked

- Measuring unmodified code on the actual Linux CI runner ended speculation
  and prevented unnecessary changes to `run.mjs` and the probe.
- Independent high-effort reviews caught both the synthetic-callback bypass
  and the evidence-file misattribution between the failing shard's 4.326 s
  timeline and the loaded 4.751 s headroom run.
- Sizing every timeout constant explicitly against every backstop timer and
  verifying with six mutations kept full assertion power.

## What to change

- When local runs on a faster macOS host do not reproduce a Linux CI flake,
  measure on Linux before editing the harness or test probe instead of
  inventing workarounds for an unverified race.
- Keep test-probe markers strictly downstream of the real callback under
  test; never pre-mark an event before the code under test observes it.
