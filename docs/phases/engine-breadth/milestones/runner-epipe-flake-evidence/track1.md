# Track 1 evidence

## CI failures

On 2026-11-30, PR #333's suite shard 2 failed
`tests/test_presentation_runner_cleanup.py::test_report_epipe_survives_held_observation[deadline]`
with `Failed: timed out waiting for stdout-epipe`. The other tests in that
shard passed. The PR did not change the harness.

A sample of the latest 40 `ci.yml` runs found 15 with
`pytest-durations-shard-*` JUnit for this module. Fourteen passed every
case in the module: 46373028948, 46381033485, 46399153154, 46409369660,
46459706669, 46473642581, 46504523092, 46517256580, 46521766425,
46533998686, 46541099082, 46549106252, 46553958482, and 46562652875.
Passing deadline times in that sample were 1.242–1.388 s. The one failure
was run [46571685603](https://github.com/mattidell/attestory/actions/runs/46571685603),
job 142384416573, shard 2, at 4.326 s. Shard 1 of that run was canceled.
No other test in the module failed in the sample. On shard 2,
`test_stalled_profile_removal_does_not_hold_server_or_startup_slot`
passed in 3.105 s. On shard 3 of that run,
`test_report_epipe_is_diagnostic_and_does_not_abort_cleanup` passed in
0.358 s.

## Linux measurements

A diagnostic run on draft PR #334 (run 46662487935, job 142695503572,
`ubuntu-26.04`, Linux 7.0.0-1020-azure, 4 vCPUs, Node v24.22.3) used
unmodified `tools/presentation_harness/run.mjs` and unmodified
`tools/presentation_harness/tests/helpers/runner-cleanup-probe.mjs`.

Closed-pipe `process.stdout.write` of 10 B, 2 KB, and 100 KB called its
callback with `EPIPE`/`-32` on the first `process.nextTick`, before the
`error` event, `setImmediate`, and timers.

`SIGSTOP` for 1.6 s at `observation-writing` (past `OUTPUT_DRAIN_MS` of
1000) was absent at the stop in 7 of 15 trials and present in 8.
All 15 later had `stdout-epipe`, exit 2, and `"output": "report"`.
Pausing past the drain does not make `run.mjs` drop the EPIPE callback.
`observation-writing` is `writeFileSync` in the same turn as the stdout
write; `stdout-epipe` is the callback on the next turn. That gap is why
about half of the stops saw one file without the other.

Forty-eight loaded runs (4 workers, 4 SHA-256 hogs, 2 filesystem-churn
workers) all passed. `dt_epipe` was 0.0001–0.0175 s. Spawn to
`observation-writing` was 2.512–4.751 s, past the 4 s `wait_for_file`.
Spawn to exit was 3.621–5.920 s, past `communicate(timeout=5)`.

## Cause and fix

The deadline case on run 46571685603 (job 142384416573, shard 2) waited
for `stdout-epipe` before `communicate`. The first wait
(`observation-writing`) returned in about 0.3 s. The second 4 s wait
(`stdout-epipe`) expired inside the 4.326 s test, across the one-turn
gap between `observation-writing` and the real `stdout.write` callback.
`run.mjs` is unchanged. The probe still marks `stdout-epipe` only inside
the real `stdout.write` callback, after that callback runs with `EPIPE`.

The deadline case now waits for `observation-writing`, lets
`communicate` cover the drain, and then requires `stdout-epipe`. The
interrupt case still waits for `stdout-epipe` before `SIGTERM`, so the
signal cannot race the callback. `wait_for_file` takes the runner. If the
runner has already exited and the file is missing, it fails with the
return code, the sorted marker names, and a bounded stderr read. A live
stderr pipe is not read. A timeout reports `runner.poll()` and the marker
names.

`MARKER_WAIT_S` and `RUNNER_EXIT_S` are 10 s. Those budgets use the
loaded-shard headroom from run 46662487935 (job 142695503572): `t_obs`
max 4.751 s and `t_exit` max 5.920 s. Ten seconds is above both maxima,
below the 12 s fake-Chrome self-exit (`waiting_chrome` and
`fake-chrome-group.mjs` in runner mode), and below the 30 s
`DEMO_RUNNER_LEAK` timer. A drain stretched to 30 s still exceeds 10 s.

`test_stalled_devtools_read_still_ends_launch` uses 7 s. Its interrupt
case sets an 8 s launch timeout, and its deadline case sets 900 ms with
the 12 s Chrome self-exit behind that. Seven seconds still fails a stall
that ignores the signal or the 900 ms deadline, before either backstop
can end the launch.

`test_exit_backstop_with_full_unread_stderr_pipe` keeps `wait(timeout=4)`.
That path does not launch Chrome. The failing shard passed it in 1.237 s.
The assertion is that a full stderr pipe loses to the 1 s output drain.
Four seconds stays under a drain that ignores that backstop. The 0.3 s
wait in `test_repeated_interrupt_during_launch_waits_for_chrome_group`
still requires the second signal not to reap the group. The real-Chrome
case keeps its 15 s communicate.

Sibling waits and communicates that used 4 s or 5 s on the same loaded
path now use 10 s: dispose failure (a 30 s leak still outlasts 10 s),
both interrupt-during-launch tests, gated profile disposal, the held or
failing observation write, stalled profile removal (the removal cutoff is
2 s; a removal that never returns still hits 10 s), the matrix interrupt,
the observation FIFO, the incomplete HTTP connection, the diagnostic
EPIPE case, and slot-release failure. Profile removal's server and slot
checks still happen while removal is held.

## Local reproduction

The local host was macOS arm64 with 10 logical CPUs and Node v22.23.2.
`NO_COLOR`, `FORCE_COLOR`, `CLICOLOR`, and `CLICOLOR_FORCE` were unset
so Node did not warn on stderr.

With the previous 4 s poll for `stdout-epipe`, the runner was stopped
(`SIGSTOP`) inside the observation write, before the stdout callback.
The wait failed at 4.013 s with `timed out waiting for stdout-epipe`.
The process state was `T`, and `stdout-epipe` was absent. After
`SIGCONT` the same process exited 2, created `stdout-epipe`, and stderr
contained `"output": "report"`. The test failed while the runner was
stopped, not dead.

The fixed deadline test, with the same stop held 4.5 s and then
continued, passed in 5.82 s.

## Repeated runs

Four Python workers hashed a 1 MiB buffer for the whole sample. Two
filesystem workers created and unlinked batches of 2,000 one-byte files
during the module run. Twelve invocations of
`test_report_epipe_survives_held_observation` passed (24 cases), in
1.37–1.46 s each:

```sh
python3 -m pytest tests/test_presentation_runner_cleanup.py \
  -k test_report_epipe_survives_held_observation \
  -p no:cacheprovider -n0 -q --tb=line
```

The synthetic module, excluding the real-Chrome case, passed 21 tests
in 16.20 s:

```sh
python3 -m pytest tests/test_presentation_runner_cleanup.py \
  -k 'not test_real_chrome_runner_cleans_up_after_report_epipe' \
  -p no:cacheprovider -n0 -q --tb=line
```

## Mutation checks

Each edit was local, then restored. `run.mjs`, the probe, and the test
matched their pre-edit bytes after every restore.

| Temporary edit | Result |
| --- | --- |
| `OUTPUT_DRAIN_MS = 30000` | Deadline failed in 10.24 s with `subprocess.TimeoutExpired`. |
| Drop the `output-write-failed` push in `recordWrite` | Deadline and interrupt both failed `"output": "report"`. |
| Omit `failure.output = output` | Deadline and interrupt both failed `"output": "report"`. |
| Probe marks `stdout-epipe` and does not call the stdout callback | Deadline and interrupt both failed `"output": "report"`. |
| Probe calls the callback and does not mark `stdout-epipe` | Deadline failed `stdout-epipe` missing. Interrupt failed at once: runner exit 2, marker names, and stderr, with no `stdout-epipe`. |
| Wait for a marker the diagnostic EPIPE runner never writes | Failed in 0.24 s with `returncode=2` and bounded stderr. It did not poll for 10 s. |
