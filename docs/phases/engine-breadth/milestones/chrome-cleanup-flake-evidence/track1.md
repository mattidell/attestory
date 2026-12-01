# Track 1 evidence

## CI failures

I sampled the latest 29 entries returned on November 30 by
`gh run list -R mattidell/attestory -w ci.yml -L 29`. For each completed
success or failure I downloaded `gh run view <id> -R mattidell/attestory --log`
and looked for the four shard summaries and failures of both tests in
`tests/test_presentation_chrome_lifecycle.py`. Ten runs had all four shard
summaries. Four entries were canceled, one was still running, and 14
failed before the suite shards ran.

| Verify run | Failed group-cleanup subtest | Subtest time | Pytest time |
| --- | --- | ---: | ---: |
| [46521766425](https://github.com/mattidell/attestory/actions/runs/46521766425) | dispose ends the whole Chrome group, and removes a profile a helper was writing into | 5.520 s | 15.119 s |
| [46533998686](https://github.com/mattidell/attestory/actions/runs/46533998686) | observer exits promptly with success once the helper group is ended | 5.934 s | 15.410 s |
| [46541099082](https://github.com/mattidell/attestory/actions/runs/46541099082) | Passed on the same head | | 14.247 s |

The other seven runs with shard summaries were 46517256580, 46504523092,
46473642581, 46459706669, 46409369660, 46399153154, and 46381033485. Across all
ten runs, `test_chrome_process_group_cleanup` failed twice and
`test_chrome_launch_lifecycle` had zero logged failures. Pytest times in
the table come from `pytest-durations-shard-0/pytest.xml` in those three runs.

Both failures were on shard 0 with four xdist workers. The first logs
`Chrome profile removal timed out` with `ETIMEDOUT`. The second logs
`browser-cleanup-failed` at cleanup and exits 2 instead of 0. That diagnostic
covers more than one cleanup failure. The observer's successful sibling
on the first run took 5.101 s, and the direct dispose passed in 4.893 s on
the second.

## Cause and fix

The synthetic helper ignores SIGTERM, keeps stderr open, and continues
writing during Chrome's three-second SIGTERM grace period. The old fixture
created 50 new files per timer callback, with a one-millisecond interval.
The number of files for recursive removal depended on how often the helper
ran before SIGKILL. This could use up the existing two-second removal
budget even after the group had ended.

The helper now writes one file before it advertises readiness and keeps
writing that file every 10 ms until killed. The direct and observer tests
still run a live writer that ignores SIGTERM and holds the inherited pipe.
They retain their group-exit, profile-removal, observer-exit, and
permission-failure checks and the existing time bounds.

## Local load and reproduction

The local host was macOS arm64 with 10 logical CPUs and Node 22.23.2.
The CI shards used four workers. To keep the local CPUs busy and add
filesystem contention, I ran 12 Python workers hashing a 1 MiB buffer in
a loop and four Python workers repeatedly creating and unlinking batches
of 2,000 one-byte files in separate directories. The workers and Node
temporary profiles shared the same filesystem. The Node command under
load was:

```sh
timeout 40 node --test tools/presentation_harness/tests/chrome-group-cleanup.test.mjs
```

Each invocation ran the file once, with its own Node process. The run
driver set `TMPDIR` to an owned scratch directory and removed
`DEMO_CHROME_STARTUP_DIR` from the test environment. The original test
passed six of six runs with 16 hash workers alone and eight of eight with
the mixed load, so steady local load alone did not reproduce the CI flake.

I then used scratch copies of the Node tests and harness for a controlled
A/B probe. Only the two helper-success paths waited immediately before
calling `chrome.dispose()`, giving the ready helper more time to write.
A directory count just before the unmodified removal call measured the
remaining entries. A temporary print exposed the observer's caught
cleanup error. With a five-second delay under the same mixed load, each
copy passed three runs, but the original left 31,390–32,513 entries and
the revised helper left two, including `DevToolsActivePort`.

A 7.5-second delay reproduced both failures in two runs of the original
fixture under that load. Direct disposal timed out removing profiles
with 38,077 and 41,433 entries. The observer exited 2 with
`browser-cleanup-failed` for profiles with 40,751 and 40,463 entries.
The extra observer diagnostic exposed the same removal `ETIMEDOUT`.
The delay came before the two-second removal deadline began. The first
original run also overlapped the short envelope hook tests. With the
same delay and mixed load, the revised fixture passed both runs and
left two entries at every measured removal. The CI observer log reports
only the outer cleanup error.

## Repeated runs

The revised fixture passed all 12 invocations of the regular Node
command under the mixed load. All four subtests ran on each invocation
(48 passes). Direct disposal
took 3.164–3.243 s and the successful observer took 3.234–3.302 s.
The complete Node runs took 10.690–10.913 s.

## Sensitivity to broken cleanup

I ran the same Node test command once per temporary harness mutation
with the revised helper. Each mutation used a separate scratch copy,
and each test invocation exited 1.

| Temporary mutation | Subtests that failed and why |
| --- | --- |
| Send SIGTERM again instead of escalating to SIGKILL | Direct disposal reported `chrome-process-group-survived`. The success observer exited 2 with `browser-cleanup-failed`. |
| Omit the profile removal call | Direct disposal and the success observer both still found the profile. The permission-failure observer exited 0 instead of 2, and direct disposal of the locked profile resolved instead of rejecting. |

## Targeted checks

```sh
python -m pytest tests/test_presentation_chrome_lifecycle.py \
  tests/test_presentation_runner_cleanup.py \
  -k 'not test_real_chrome_runner_cleans_up_after_report_epipe'
python -m pytest tests/test_envelope_hooks.py
```

The lifecycle and synthetic runner checks passed (23 tests). The envelope
hook checks passed (12 tests).

## Review repair

The bounded writer made the end-state checks insufficient to detect early
removal. The fake Chrome leader now records its process group ID outside the
profile. A test-only probe samples that group immediately before forwarding
the first profile `rm` call. The direct test installs the probe in its own
process and the observer success test preloads it in the observer process.
Both tests require a recorded removal attempt with the group already gone.

I ran the following command against a separate scratch copy of the harness
for each mutation, with `TMPDIR` set to an owned scratch directory and
`DEMO_CHROME_STARTUP_DIR` unset.

```sh
timeout -k 5 40 node --test "$scratch_harness/tests/chrome-group-cleanup.test.mjs"
```

| Temporary edit to `lib/chrome.mjs` | Result |
| --- | --- |
| Replace the escalation signal with a second `SIGTERM` | Exit 1. Both helper tests failed. Direct disposal reported `chrome-process-group-survived` and the observer reported `browser-cleanup-failed`. |
| Omit `await removeProfile(profileDir)` | Exit 1. All four tests failed. The helper profiles remained, the locked-profile observer exited 0, and locked-profile disposal resolved. |
| Move the removal call and its `catch` block above the first group signal | Exit 1. Both helper tests recorded the group as `alive` when removal began and failed the ordering assertion. Both permission-failure tests passed. |

With the same 12 hashing workers and four filesystem workers described
above, all 12 invocations of the repaired tests passed (48 subtests).
The direct helper subtest took 3.150–3.216 s, the observer helper subtest
took 3.243–3.300 s, and the complete invocations took 10.675–10.782 s.
Each invocation used a fresh scratch `TMPDIR` and this command at the
repository root:

```sh
timeout -k 5 40 node --test tools/presentation_harness/tests/chrome-group-cleanup.test.mjs
```

The targeted lifecycle, synthetic runner cleanup, and envelope hook checks
passed (35 tests):

```sh
timeout -k 5 110 python3 -m pytest -o cache_dir="$TMPDIR/pytest-cache" \
  tests/test_presentation_chrome_lifecycle.py \
  tests/test_presentation_runner_cleanup.py tests/test_envelope_hooks.py \
  -k 'not test_real_chrome_runner_cleans_up_after_report_epipe'
```
