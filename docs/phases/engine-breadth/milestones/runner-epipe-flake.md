<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "runner-epipe-flake",
  "status": "Closed 2026-12-01. Test change only.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-runner-epipe-flake.md",
  "scope": [
    "tests/test_presentation_runner_cleanup.py::test_report_epipe_survives_held_observation passes reliably on CI suite shards, and still fails when the behavior it guards breaks",
    "the cause is named from CI logs and local reproduction under load; sibling tests in the module that share the cause are fixed with it"
  ],
  "non_goals": [
    "no change to product, package, schema or kernel code",
    "no weakening of what the cleanup tests prove; no skip or xfail; FAST_LANE_BUDGET_SECONDS unchanged",
    "the parked chrome-cleanup-gaps items stay parked unless the cause is one of them"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/runner-epipe-flake.md",
      "docs/phases/engine-breadth/milestones/chrome-cleanup-flake.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/runner-epipe-flake.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-12-01-runner-epipe-flake.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Runner Output-Failure Test Passes Reliably on CI (tooling)

Milestone key: runner-epipe-flake.
Branch: milestone/runner-epipe-flake.
Phase: Engine Breadth, tooling. Opening plan: 2026-11-30.
Starting point: main at `f49226166`.
Expected target: test or harness change only; no ADR.

## What we are trying to accomplish

On 2026-11-30, PR #333's suite shard 2 failed
`tests/test_presentation_runner_cleanup.py::test_report_epipe_survives_held_observation[deadline]`
with "timed out waiting for stdout-epipe"; the other 2,092 tests in the
shard passed, and the PR touched no harness code. The test closes the
read end of the runner's stdout, holds the observation write, and waits
up to four seconds (`wait_for_file`) for the runner to record that its
report write hit EPIPE. chrome-cleanup-flake fixed a sibling flake whose
cause was a fixture that grew without bound under load. Every merge pays
about an hour per rerun, so a flaky gate test is a real cost; the test
guards real behavior (a broken stdout must not hang or hide a held
observation), so the fix must keep it able to fail.

## Stages

1. **Track 1 (diagnose and fix).** Count this test's failures, and those
   of other tests in the module, across recent CI runs (`gh run view
   --log`, or `gh api .../jobs/<id>/logs`). Reproduce locally under CPU
   load like a shard (the suite runs `-n auto`). Name the cause: a wait
   too tight for a loaded runner, a race in the test or harness (for
   example the EPIPE marker written only after something slow), or a
   real runner defect. Fix that cause; if it is a budget, size it from
   measured durations and say why the test still fails when the
   behavior breaks. Fix siblings in the module that share the cause.
   Show the fix holds by repeated runs under load, and that a
   deliberately broken behavior still fails.
2. Fresh review and repair; closeout, final review, merge.

## Outcome

Across fifteen sampled CI runs with JUnit for this module, fourteen passed
every case and one (PR #333, run `46571685603`, shard 2) failed
`test_report_epipe_survives_held_observation[deadline]` in 4.326 s after
`observation-writing` returned in about 0.3 s and the second 4 s wait for
`stdout-epipe` expired. A Linux CI diagnostic run (`ubuntu-26.04`, 4 vCPUs,
Node v24.22.3) against unmodified `tools/presentation_harness/run.mjs` and
unmodified `runner-cleanup-probe.mjs` proved that `run.mjs` does not drop
EPIPE: closed-pipe writes of 10 B, 2 KB, and 100 KB invoke their callback
with `EPIPE` on the first `process.nextTick`, 15 of 15 `SIGSTOP` trials
held past `OUTPUT_DRAIN_MS` (1.6 s) still wrote `stdout-epipe` and reported
`"output": "report"` (with 7 of 15 lacking `stdout-epipe` during the stop,
confirming the one-turn gap after `observation-writing`), and 48 loaded runs
all passed while reaching 4.751 s to `observation-writing` and 5.920 s to
exit — both exceeding the test's 4 s wait and 5 s `communicate` budgets.

`run.mjs` and `runner-cleanup-probe.mjs` are unchanged; `stdout-epipe` still
records only the real `stdout.write` callback. In
`tests/test_presentation_runner_cleanup.py`, the deadline case now waits for
`observation-writing`, lets `communicate` cover the drain, and asserts
`stdout-epipe` afterward, while the interrupt case still waits for
`stdout-epipe` before sending `SIGTERM`. `MARKER_WAIT_S` and `RUNNER_EXIT_S`
are sized to 10 s (7 s for stalled DevTools read), above the measured loaded
Linux maxima and below every backstop timer (12 s fake-Chrome self-exit, 8 s
launch timeout, 30 s leak and stretched-drain timers), and `wait_for_file`
fails fast with exit status, marker names, and bounded stderr if the runner
exits early (rechecking `path.exists()` after `poll()`). Twelve loaded local
runs (24 cases) and a 4.5 s `SIGSTOP` stall pass; six mutations still fail.
See the [Track 1 evidence](runner-epipe-flake-evidence/track1.md).

## Contracts

- C1. The cause is named with evidence from CI logs and local
  reproduction.
- C2. Repeated runs under shard-like load pass; each changed test still
  fails against a deliberately broken behavior (for example the runner
  hanging on a broken stdout, or not reporting `output-write-failed`).
- C3. No product, package, schema or kernel change; no skip, xfail or
  fast-lane budget change.
