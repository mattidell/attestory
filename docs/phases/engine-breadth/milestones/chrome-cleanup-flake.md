<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "chrome-cleanup-flake",
  "status": "Closed 2026-11-30. Test fixture change only.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-chrome-cleanup-flake.md",
  "scope": [
    "tests/test_presentation_chrome_lifecycle.py::test_chrome_process_group_cleanup passes reliably on CI suite shards, with each subtest still failing when the behavior it guards breaks",
    "the cause of the CI failures is named from CI logs and local reproduction under load, and the fix addresses that cause"
  ],
  "non_goals": [
    "no change to product, package, schema or kernel code",
    "no weakening of what the cleanup tests prove; no skip or xfail; FAST_LANE_BUDGET_SECONDS unchanged",
    "the parked chrome-cleanup-gaps items stay parked unless the cause is one of them"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/chrome-cleanup-flake.md",
      "docs/phases/engine-breadth/milestones/chrome-cleanup-hang.md",
      "docs/phases/engine-breadth/milestones/chrome-cleanup-gaps.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/chrome-cleanup-flake.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-chrome-cleanup-flake.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Chrome Cleanup Tests Pass Reliably on CI (tooling)

Milestone key: chrome-cleanup-flake.
Branch: milestone/chrome-cleanup-flake.
Phase: Engine Breadth, tooling. Opening plan: 2026-11-30.
Starting point: main at `c0977bcef`.
Expected target: test or harness change only; no ADR.

## What we are trying to accomplish

`test_chrome_process_group_cleanup` runs
`tools/presentation_harness/tests/chrome-group-cleanup.test.mjs` inside
a CI suite shard. On 2026-11-30 it failed two of three full runs of one
unchanged head, each time on a different subtest that timed out after
about five and a half seconds (a dispose that removes a profile; an
observer that exits once the helper group ends). Earlier milestones'
PRs needed reruns for Chrome failures too. Every merge pays about an
hour per rerun. The tests guard real cleanup behavior, so the fix must
keep them able to fail.

## Stages

1. **Track 1 (diagnose and fix).** Count this test's failures and their
   subtests across recent CI runs (`gh run view --log`). Reproduce locally
   under CPU load comparable to a shard (the suite runs `-n auto`).
   Name the cause: a wait budget too tight for a loaded runner, a race
   in the test, or a real harness defect. Fix that cause; if it is a
   budget, size it from measured CI durations and say why the subtest
   still fails when cleanup is broken. Show the fix holds by repeated
   runs under load, and that a deliberately broken cleanup still fails.
2. Fresh review and repair; closeout, final review, merge.

## Outcome

The synthetic Chrome helper in
`tools/presentation_harness/tests/helpers/fake-chrome-group.mjs` ignored
SIGTERM and created 50 new profile files every millisecond until it was
killed, so the profile's size, and the time to remove it, depended on
how fast a loaded runner scheduled it. Two of ten completed CI runs
sampled on 2026-11-30 failed: the direct dispose test logged a removal
timeout against its two-second budget, and the observer test logged a
generic cleanup failure that a local loaded run reproduced as the same
timeout. The helper still writes while alive, but to one file, and both
helper subtests assert that the process group had ended when profile
removal began, so a cleanup that removes the profile too early still
fails. The budgets are
unchanged. See the [Track 1 evidence](chrome-cleanup-flake-evidence/track1.md).

## Contracts

- C1. The cause is named with evidence from CI logs and local
  reproduction.
- C2. Repeated runs under shard-like load pass; each changed subtest
  still fails against a deliberately broken cleanup.
- C3. No product, package, schema or kernel change; no skip, xfail or
  fast-lane budget change.
