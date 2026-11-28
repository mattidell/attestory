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

The six CLI regressions use synthetic Chrome and run in pytest's live lane
because they manage subprocesses. Ubuntu coverage, including the existing
real Chrome saved-page check, is through CI `verify`. The manual real
Chrome runner probes above ran on macOS. The local full suite was skipped.
