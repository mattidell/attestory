# Track 1 evidence

The regression module is
`tests/test_presentation_runner_cleanup.py`. It runs the presentation CLI
with a synthetic Chrome and observes the actual process group, profile,
startup slot, and loopback server. The test harness bounds the CLI and
terminates its Chrome group if a check fails. The synthetic Chrome also has a
bounded lifetime.

| Gap | Fix | Failing observation on `origin/main` and result after the fix |
| --- | --- | --- |
| A rejected Chrome disposal skipped server closure. | The runner closes the loopback server in a finalizer and reports Chrome disposal failure as `browser-cleanup-failed` with exit status 2. | In `test_runner_exits_after_dispose_failure[server-close]`, the injected profile removal failure ran and the server close callback never fired before the five-second test guard. With the fix the callback fires, the runner reports the failure, and it exits 2. |
| A stray handle could keep the CLI alive after cleanup. | After cleanup, the runner flushes stdout and stderr and exits with the selected status. | `test_runner_exits_after_dispose_failure[exit-backstop]` first failed on the missing server closure. With server closure fixed and the exit backstop absent, the callback fired and the deliberately retained timer kept the runner alive past the five-second test guard. With the backstop it exits 2 before the guard. |
| A repeated interrupt during Chrome launch could terminate Node while Chrome was still running. | The runner keeps handling SIGINT and SIGTERM through shutdown. The first signal requests cancellation through the Chrome launcher's existing ownership callback. The runner waits for launch and cleanup before exiting. | Both signal variants of `test_repeated_interrupt_during_launch_waits_for_chrome_group` found the synthetic Chrome group still alive after the runner exited on the second signal. With the fix the group, profile, and server are gone when the runner exits 2. |
| A single interrupt could exit before a gated launch released its startup slot. | The runner waits for the launch promise to settle, which includes releasing the startup slot. | Both signal variants of `test_interrupt_during_gated_launch_waits_for_slot_release` found the slot still held after the runner exited. With the fix the slot is released as well as the Chrome group, profile, and server. |

All six cases failed against the ratified source and passed on the branch.
Direct SIGKILL of the observer falls under Decision 2 in
[Chrome Cleanup Does Not Hang CI](../chrome-cleanup-hang.md#decisions).

## Real Chrome and CI

On macOS, the demo smoke matrix completed all six cases with the two
expected tamper failures and exit 1. A test probe injected a profile removal
error after the same real Chrome matrix and kept a timer alive. The runner
closed its server, confirmed the Chrome group was gone, and exited 2 with
`browser-cleanup-failed` in under one second. The probe removed its
intentionally retained profile. A separate real Chrome probe withheld
readiness from the runner and sent SIGINT after Chrome wrote its readiness
file. The runner exited 2 in under one second, with the server closed, the
Chrome group gone, and the profile removed.

The existing real Chrome saved-page test in
`tests/test_sale_page_observation_temp_paths.py` also passed on macOS.
The focused lifecycle and envelope tests and the pytest fast lane passed
locally.

## Repair 1

The failure probes ran against the reviewed Track 1 source, and the group
regression also ran against a copy of the repair that signalled only the
Chrome leader. The repaired runner passed the regressions.

| Finding | Fix and regression |
| --- | --- |
| R1 | `test_gated_profile_disposal_rejection_reaches_shutdown` sends SIGTERM while profile creation is pending and makes profile removal fail with EIO. The reviewed source exited 1 on an unhandled rejection. The repair awaits disposal through the launch or shutdown path, emits `browser-cleanup-failed` for `chrome-profile`, closes the server, releases the slot, and exits 2. |
| R2 | `test_observation_write_cannot_prevent_cleanup` holds an observation write pending during SIGTERM and separately injects a write error. On the reviewed source the blocked case timed out and the error case reported only `internal-error`. The runner now completes browser and server cleanup before writing output, handles cancellation during output, and reports a write error as `output-write-failed`. `test_observation_fifo_without_reader_cannot_hold_runner` also exercises a real observation FIFO. The repair opens it without blocking and reports the failure promptly. |
| R3 | `test_dispose_failure_closes_incomplete_http_connection` leaves HTTP headers unfinished while Chrome profile removal fails. The reviewed source timed out waiting for server closure. The repair stops accepting connections and destroys active connections before waiting for the close callback. The client sees EOF and the runner exits 2 with the profile failure. |
| R4 | `test_report_epipe_is_diagnostic_and_does_not_abort_cleanup` closes the reader end of the report pipe. The reviewed source exited 1. The repaired runner closes the server, removes the profile, confirms the Chrome group is gone, and reports `output-write-failed` on stderr with exit 2. The same check runs with real Chrome when available. |
| R5 | `test_exit_backstop_with_full_unread_stderr_pipe` fills stderr before invoking the runner with an invalid manifest. The reviewed source waited past the guard. The repair bounds the output drain and exits 2 with the reader still idle. Diagnostic delivery is best effort when stderr is full or closed. |
| R6 | Both cases of `test_slot_release_failure_is_retained_after_launch_error_and_signal` send SIGTERM during a failing startup-slot release after a launch error. The reviewed source emitted either no diagnostic or one that omitted the slot. The repaired diagnostic retains the launch error and names every cleanup failure, including the slot and the injected profile and server failures in the combined case. A slot whose removal returns EIO is reported and the test removes it during teardown. |
| R7 | The repeated and gated SIGINT and SIGTERM tests verify a distinct helper starts in the leader's process group. After shutdown they check both the helper PID and the entire group are gone. All four tests failed against the leader-only kill mutation. Both fake processes have bounded lifetimes and the test owner terminates the group on failure. |

The focused pytest modules, Node launcher and server tests, and pytest
fast lane passed on macOS. Real Chrome passed the automated closed-report-pipe
runner check and the existing saved-page test. Manual macOS probes also
verified a normal smoke run and SIGTERM during a held observation write.
The CLI regressions run in pytest's live lane because they manage
subprocesses. Linux coverage for the synthetic regressions, the real
Chrome runner pipe check, and the separate real Chrome saved-page observer
comes through Ubuntu CI `verify`. Ubuntu verification for this repair is
pending. The local full suite was skipped.

## Repair 2

Repair 2 bounds the DevTools readiness read by the existing launch deadline
and cancellation, ends the owned Chrome group, and closes the loopback
server and releases the startup slot before starting profile removal.
Profile removal has a cutoff within the existing retry budget. The runner
records each completed output failure as it occurs so interruption and the
drain deadline preserve diagnostics already earned.

| Finding | Regression and observation |
| --- | --- |
| R1 | Both cases of `test_stalled_devtools_read_still_ends_launch` held the actual readiness read pending. The curated source timed out in the test on both the launch deadline and SIGTERM paths. The repair exits 2, closes the server, ends the Chrome group, removes the profile, and releases the slot. In `test_stalled_profile_removal_does_not_hold_server_or_startup_slot`, the curated source reached the held removal with the server open and slot held. The repair reaches removal with the server closed and slot released and reports `browser-cleanup-failed` for `chrome-profile` before exit 2. |
| R4 | `test_report_epipe_survives_held_observation` waits for the actual stdout EPIPE callback while the observation write is held, then sends SIGTERM or waits for the drain deadline. The curated source lost the earlier EPIPE. The repaired diagnostic retains `output-write-failed` for the report in both cases and includes `interrupted` on SIGTERM. |
| R7 | `test_observation_write_cannot_prevent_cleanup[blocked-write]` now checks the server, profile, and group while the observation write is still held, before SIGTERM. Moving output ahead of cleanup failed that check with the group still alive. `test_interrupt_while_matrix_is_waiting_for_devtools` withholds a navigation response, signals the active runner, and checks shutdown and empty report output. Removing the matrix's interruption race made the test time out. |

R6 corrects the coverage claim. On Linux, Crashpad starts its handler in a
separate session. The process-group checks, including the real Chrome
runner check, cover the original owned group. The Crashpad handler and
R2, R3, and R5 are parked in the [milestone Decisions](../chrome-cleanup-gaps.md#decisions).
[Chromium launcher](https://chromium.googlesource.com/chromium/src/+/5077d9590b8298df3b4f6d5b1c6ed65f4ac01e03/components/crash/core/app/crashpad_linux.cc#259),
[Crashpad subprocess implementation](https://github.com/chromium/crashpad/blob/main/util/posix/spawn_subprocess.cc#L139).

The focused runner and browser lifecycle checks, the real Chrome runner and
saved-page checks, and the fast lane ran on macOS. Ubuntu verification is
through CI `verify`. The local full suite was skipped.

Pre-curation history is available at `refs/snapshot/2026-11-28-chrome-cleanup-gaps-pre-pr-curation`.
