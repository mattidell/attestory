"""Exercise the presentation runner's cleanup through its CLI."""

import json
import os
import shutil
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "tools/presentation_harness"
SMOKE_MANIFEST = "tools/presentation_harness/examples/manifests/smoke.v1.json"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is unavailable")


@contextmanager
def run_harness(
    tmp_path: Path, chrome: Path | None, *args: str,
    stdout: int = subprocess.DEVNULL, stderr: int = subprocess.PIPE,
    **settings: str,
) -> Iterator[subprocess.Popen[str]]:
    env = {
        **os.environ,
        "DEMO_RUNNER_STATE": str(tmp_path),
        "DEMO_RUNNER_LEAK": "0",
        "DEMO_RUNNER_DISPOSE_FAILURE": "0",
        "DEMO_CHROME_LAUNCH_TIMEOUT_MS": "8000",
        "TMPDIR": str(tmp_path),
    }
    env.pop("DEMO_CHROME_STARTUP_DIR", None)
    runner = subprocess.Popen(
        [
            "node", "--import", str(HARNESS / "tests/helpers/runner-cleanup-probe.mjs"),
            str(HARNESS / "run.mjs"),
            *(
                ["--manifest", SMOKE_MANIFEST, "--chrome", str(chrome)]
                if chrome else []
            ),
            *args,
        ],
        cwd=ROOT, env=env | settings, stdout=stdout, stderr=stderr,
        text=True,
    )
    try:
        yield runner
    finally:
        try:
            if runner.poll() is None:
                runner.kill()
                runner.wait(timeout=2)
        finally:
            for stream in (runner.stdout, runner.stderr):
                if stream is not None:
                    stream.close()
            pid_file = tmp_path / "chrome.pid"
            if pid_file.exists():
                try:
                    os.killpg(int(pid_file.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass
            for profile in tmp_path.glob("presentation-harness-profile-*"):
                shutil.rmtree(profile)
            slot = tmp_path / "chrome-startup-slot"
            if slot.exists():
                shutil.rmtree(slot)


def write_chrome(tmp_path: Path, script: str) -> Path:
    node = shutil.which("node")
    assert node is not None
    chrome = tmp_path / "demo-chrome"
    chrome.write_text(f"#!{node}\n{script}", encoding="utf-8")
    chrome.chmod(0o700)
    return chrome


@pytest.mark.parametrize("leaked_handle", [False, True], ids=["server-close", "exit-backstop"])
def test_runner_exits_after_dispose_failure(tmp_path: Path, leaked_handle: bool) -> None:
    chrome = write_chrome(tmp_path, "process.exit(7);\n")
    with run_harness(
        tmp_path, chrome,
        DEMO_RUNNER_DISPOSE_FAILURE="1",
        DEMO_RUNNER_LEAK="1" if leaked_handle else "0",
    ) as runner:
        try:
            _, stderr = runner.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            if not (tmp_path / "server-closed").exists():
                pytest.fail("server close did not complete after dispose failed")
            pytest.fail("runner remained alive after server close")
    assert (tmp_path / "dispose-failed").exists(), "profile removal failure was injected"
    assert (tmp_path / "server-closed").exists(), "server close did not complete after dispose failed"
    assert runner.returncode == 2
    assert '"reason": "browser-cleanup-failed"' in stderr


def wait_for_file(path: Path) -> None:
    deadline = time.monotonic() + 4
    while not path.exists():
        if time.monotonic() >= deadline:
            pytest.fail(f"timed out waiting for {path.name}")
        time.sleep(0.01)


@pytest.fixture
def waiting_chrome(tmp_path: Path) -> Path:
    return write_chrome(tmp_path, """
const { existsSync, writeFileSync } = require("node:fs");
const { spawn } = require("node:child_process");
const { join } = require("node:path");
const state = process.env.DEMO_RUNNER_STATE;
const helper = spawn(process.execPath, ["-e", "setTimeout(() => process.exit(1), 12000)"],
                     { stdio: "ignore" });
let helperExited = false;
helper.on("exit", () => { helperExited = true; });
process.once("SIGTERM", () => {
  writeFileSync(join(state, "chrome-terminating"), "");
  setInterval(() => {
    if (helperExited && existsSync(join(state, "allow-chrome-exit"))) process.exit(0);
  }, 10);
});
// Stay before DevTools readiness. Self-exit even if the test owner disappears.
setTimeout(() => process.exit(1), 12000);
writeFileSync(join(state, "helper.pid"), String(helper.pid));
writeFileSync(join(state, "chrome-started"), "");
""")


def assert_runner_cleaned_up(
    tmp_path: Path, runner: subprocess.Popen[str], *, profile_removed: bool = True
) -> None:
    assert_resources_released(tmp_path, profile_removed=profile_removed)
    assert runner.returncode == 2


def assert_resources_released(tmp_path: Path, *, profile_removed: bool = True) -> None:
    pgid = int((tmp_path / "chrome.pid").read_text())
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        pass
    else:
        pytest.fail("Chrome group was still alive at the cleanup checkpoint")
    assert (tmp_path / "server-closed").exists()
    if profile_removed:
        assert not list(tmp_path.glob("presentation-harness-profile-*"))
    if (tmp_path / "helper.pid").exists():
        with pytest.raises(ProcessLookupError):
            os.kill(int((tmp_path / "helper.pid").read_text()), 0)


def assert_helper_in_group(tmp_path: Path) -> None:
    leader = int((tmp_path / "chrome.pid").read_text())
    helper = int((tmp_path / "helper.pid").read_text())
    assert helper != leader
    assert os.getpgid(helper) == leader


@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGTERM], ids=["SIGINT", "SIGTERM"])
def test_repeated_interrupt_during_launch_waits_for_chrome_group(
    tmp_path: Path, waiting_chrome: Path, interrupt: signal.Signals
) -> None:
    with run_harness(tmp_path, waiting_chrome) as runner:
        wait_for_file(tmp_path / "chrome-started")
        assert_helper_in_group(tmp_path)
        runner.send_signal(interrupt)
        wait_for_file(tmp_path / "chrome-terminating")
        runner.send_signal(interrupt)
        try:
            runner.wait(timeout=0.3)
        except subprocess.TimeoutExpired:
            (tmp_path / "allow-chrome-exit").touch()
            runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)


@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGTERM], ids=["SIGINT", "SIGTERM"])
def test_interrupt_during_gated_launch_waits_for_slot_release(
    tmp_path: Path, waiting_chrome: Path, interrupt: signal.Signals
) -> None:
    slot = tmp_path / "chrome-startup-slot"
    with run_harness(tmp_path, waiting_chrome, DEMO_CHROME_STARTUP_DIR=str(tmp_path)) as runner:
        wait_for_file(tmp_path / "chrome-started")
        assert_helper_in_group(tmp_path)
        assert slot.is_dir()
        (tmp_path / "allow-chrome-exit").touch()
        runner.send_signal(interrupt)
        runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert not slot.exists(), "runner exited before the Chrome launch released its startup slot"


def test_gated_profile_disposal_rejection_reaches_shutdown(tmp_path: Path) -> None:
    chrome = write_chrome(tmp_path, "process.exit(7);\n")
    with run_harness(
        tmp_path, chrome, DEMO_CHROME_STARTUP_DIR=str(tmp_path),
        DEMO_RUNNER_HOLD_PROFILE="1", DEMO_RUNNER_DISPOSE_FAILURE="1",
    ) as runner:
        wait_for_file(tmp_path / "profile-creating")
        runner.send_signal(signal.SIGTERM)
        _, stderr = runner.communicate(timeout=5)
        assert (tmp_path / "dispose-failed").exists()
        assert runner.returncode == 2, stderr
        assert "browser-cleanup-failed" in stderr
        assert "chrome-profile" in stderr
        assert (tmp_path / "server-closed").exists()
        assert not (tmp_path / "chrome-startup-slot").exists()
        assert not (tmp_path / "chrome.pid").exists()


@pytest.fixture
def ready_chrome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DEMO_FAKE_MODE", "runner")
    monkeypatch.setenv("DEMO_FAKE_DIR", str(tmp_path))
    return HARNESS / "tests/helpers/fake-chrome-group.mjs"


@pytest.mark.parametrize("interrupt", [False, True], ids=["write-error", "blocked-write"])
def test_observation_write_cannot_prevent_cleanup(
    tmp_path: Path, ready_chrome: Path, interrupt: bool
) -> None:
    with run_harness(
        tmp_path, ready_chrome, "--observation-out", str(tmp_path / "demo-observation.json"),
        DEMO_RUNNER_HOLD_WRITE=str(int(interrupt)),
        DEMO_RUNNER_WRITE_FAILURE=str(int(not interrupt)),
    ) as runner:
        wait_for_file(tmp_path / "observation-writing")
        if interrupt:
            assert runner.poll() is None, "the observation write is still held"
            assert_resources_released(tmp_path)
            runner.send_signal(signal.SIGTERM)
        _, stderr = runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert ('"reason": "interrupted"' if interrupt else '"reason": "output-write-failed"') in stderr


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "interrupt"])
def test_stalled_devtools_read_still_ends_launch(
    tmp_path: Path, waiting_chrome: Path, cancel: bool
) -> None:
    (tmp_path / "allow-chrome-exit").touch()
    with run_harness(
        tmp_path, waiting_chrome, DEMO_CHROME_STARTUP_DIR=str(tmp_path),
        DEMO_RUNNER_STALL_READ="1",
        DEMO_CHROME_LAUNCH_TIMEOUT_MS="8000" if cancel else "900",
    ) as runner:
        wait_for_file(tmp_path / "port-reading")
        wait_for_file(tmp_path / "chrome-started")
        if cancel:
            runner.send_signal(signal.SIGTERM)
        _, stderr = runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert not (tmp_path / "chrome-startup-slot").exists()
        assert '"reason": "chrome-launch-failed"' in stderr
        assert ('"reason": "interrupted"' in stderr) == cancel


def test_stalled_profile_removal_does_not_hold_server_or_startup_slot(tmp_path: Path) -> None:
    chrome = write_chrome(tmp_path, "process.exit(7);\n")
    with run_harness(
        tmp_path, chrome, DEMO_CHROME_STARTUP_DIR=str(tmp_path),
        DEMO_RUNNER_STALL_DISPOSAL="1",
    ) as runner:
        wait_for_file(tmp_path / "profile-removing")
        assert runner.poll() is None, "the profile removal is still held"
        assert_resources_released(tmp_path, profile_removed=False)
        assert not (tmp_path / "chrome-startup-slot").exists()
        assert list(tmp_path.glob("presentation-harness-profile-*")), "the profile has not been removed"
        _, stderr = runner.communicate(timeout=5)
        assert runner.returncode == 2
        failure = json.loads(stderr)
        assert {"reason": "browser-cleanup-failed", "stage": "chrome-profile"} in failure["failures"]


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "interrupt"])
def test_report_epipe_survives_held_observation(
    tmp_path: Path, ready_chrome: Path, cancel: bool
) -> None:
    reader, writer = os.pipe()
    os.close(reader)
    try:
        with run_harness(
            tmp_path, ready_chrome, "--observation-out", str(tmp_path / "demo-observation.json"),
            stdout=writer, DEMO_RUNNER_HOLD_WRITE="1", DEMO_RUNNER_WATCH_STDOUT="1",
        ) as runner:
            wait_for_file(tmp_path / "observation-writing")
            wait_for_file(tmp_path / "stdout-epipe")
            if cancel:
                runner.send_signal(signal.SIGTERM)
            _, stderr = runner.communicate(timeout=5)
            assert_runner_cleaned_up(tmp_path, runner)
            assert ('"reason": "interrupted"' in stderr) == cancel
            assert '"reason": "output-write-failed"' in stderr
            assert '"output": "report"' in stderr
    finally:
        os.close(writer)


def test_interrupt_while_matrix_is_waiting_for_devtools(
    tmp_path: Path, ready_chrome: Path
) -> None:
    with run_harness(
        tmp_path, ready_chrome, stdout=subprocess.PIPE, DEMO_RUNNER_HOLD_MATRIX="1",
    ) as runner:
        wait_for_file(tmp_path / "matrix-active")
        assert not (tmp_path / "server-closed").exists()
        os.killpg(int((tmp_path / "chrome.pid").read_text()), 0)
        runner.send_signal(signal.SIGTERM)
        stdout, stderr = runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert not stdout
        assert '"reason": "interrupted"' in stderr


def test_observation_fifo_without_reader_cannot_hold_runner(
    tmp_path: Path, ready_chrome: Path
) -> None:
    path = tmp_path / "demo-observation.json"
    os.mkfifo(path)
    with run_harness(tmp_path, ready_chrome, "--observation-out", str(path)) as runner:
        _, stderr = runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert '"reason": "output-write-failed"' in stderr


def test_dispose_failure_closes_incomplete_http_connection(
    tmp_path: Path, waiting_chrome: Path
) -> None:
    with run_harness(
        tmp_path, waiting_chrome, DEMO_RUNNER_OPEN_CONNECTION="1",
        DEMO_RUNNER_DISPOSE_FAILURE="1",
    ) as runner:
        wait_for_file(tmp_path / "chrome-started")
        port = int((tmp_path / "server-port").read_text())
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            client.sendall(b"GET / HTTP/1.1\r\nHost: demo")
            wait_for_file(tmp_path / "server-connected")
            (tmp_path / "allow-chrome-exit").touch()
            runner.send_signal(signal.SIGTERM)
            _, stderr = runner.communicate(timeout=5)
            assert client.recv(1) == b""
        assert_runner_cleaned_up(tmp_path, runner, profile_removed=False)
        assert "browser-cleanup-failed" in stderr
        assert "chrome-profile" in stderr


def test_report_epipe_is_diagnostic_and_does_not_abort_cleanup(
    tmp_path: Path, ready_chrome: Path
) -> None:
    reader, writer = os.pipe()
    os.close(reader)
    try:
        with run_harness(tmp_path, ready_chrome, stdout=writer) as runner:
            _, stderr = runner.communicate(timeout=5)
            assert_runner_cleaned_up(tmp_path, runner)
            assert '"reason": "output-write-failed"' in stderr
    finally:
        os.close(writer)


def test_real_chrome_runner_cleans_up_after_report_epipe() -> None:
    from tests.helpers.chrome_startup_slot import browser_startup_slot
    from tools.sale_page_observation import _new_owned_chrome_tempdir

    state = _new_owned_chrome_tempdir()
    reader, writer = os.pipe()
    os.close(reader)
    try:
        with browser_startup_slot(), run_harness(
            state, None, "--manifest", SMOKE_MANIFEST, stdout=writer,
            DEMO_CHROME_LAUNCH_TIMEOUT_MS="",
        ) as runner:
            _, stderr = runner.communicate(timeout=15)
            if '"reason": "chrome-not-found"' in stderr:
                pytest.skip("Chrome is unavailable")
            assert_runner_cleaned_up(state, runner)
            assert '"reason": "output-write-failed"' in stderr
    finally:
        os.close(writer)
        shutil.rmtree(state)


def test_exit_backstop_with_full_unread_stderr_pipe(tmp_path: Path) -> None:
    reader, writer = os.pipe()
    try:
        os.set_blocking(writer, False)
        with pytest.raises(BlockingIOError):
            while True:
                os.write(writer, b"x" * 4096)
        # Fill any space left by the final pipe-buffer boundary.
        with pytest.raises(BlockingIOError):
            while True:
                os.write(writer, b"x")
        os.set_blocking(writer, True)
        with run_harness(tmp_path, None, stderr=writer) as runner:
            assert runner.wait(timeout=4) == 2
    finally:
        os.close(writer)
        os.close(reader)


@pytest.mark.parametrize("other_failures", [False, True], ids=["slot", "slot-profile-server"])
def test_slot_release_failure_is_retained_after_launch_error_and_signal(
    tmp_path: Path, other_failures: bool
) -> None:
    chrome = write_chrome(tmp_path, "process.exit(7);\n")
    with run_harness(
        tmp_path, chrome, DEMO_CHROME_STARTUP_DIR=str(tmp_path),
        DEMO_RUNNER_SLOT_FAILURE="1",
        DEMO_RUNNER_DISPOSE_FAILURE=str(int(other_failures)),
        DEMO_RUNNER_SERVER_FAILURE=str(int(other_failures)),
    ) as runner:
        wait_for_file(tmp_path / "slot-releasing")
        runner.send_signal(signal.SIGTERM)
        _, stderr = runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner, profile_removed=not other_failures)
        failure = json.loads(stderr)
        assert failure["reason"] == "browser-cleanup-failed"
        stages = {item.get("stage") for item in failure["failures"]}
        assert "chrome-startup-slot" in stages
        assert ("chrome-profile" in stages) == other_failures
        assert ("loopback-server" in stages) == other_failures
        assert {"reason": "chrome-launch-failed"} in failure["failures"]
        assert (tmp_path / "chrome-startup-slot").exists(), "the simulated EIO leaves the slot for the test to remove"
