"""Exercise the presentation runner's cleanup through its CLI."""

import os
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "tools/presentation_harness"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is unavailable")


@contextmanager
def run_harness(
    tmp_path: Path, chrome: Path, **settings: str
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
            str(HARNESS / "run.mjs"), "--manifest",
            "tools/presentation_harness/examples/manifests/smoke.v1.json",
            "--chrome", str(chrome),
        ],
        cwd=ROOT, env=env | settings, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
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
            if runner.stderr is not None:
                runner.stderr.close()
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
const { join } = require("node:path");
const state = process.env.DEMO_RUNNER_STATE;
process.once("SIGTERM", () => {
  writeFileSync(join(state, "chrome-terminating"), "");
  setInterval(() => {
    if (existsSync(join(state, "allow-chrome-exit"))) process.exit(0);
  }, 10);
});
// Stay before DevTools readiness. Self-exit even if the test owner disappears.
setTimeout(() => process.exit(1), 12000);
writeFileSync(join(state, "chrome-started"), "");
""")


def assert_runner_cleaned_up(tmp_path: Path, runner: subprocess.Popen[str]) -> None:
    pgid = int((tmp_path / "chrome.pid").read_text())
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        pass
    else:
        pytest.fail("Chrome group was still alive after the runner exited")
    assert runner.returncode == 2
    assert (tmp_path / "server-closed").exists()
    assert not list(tmp_path.glob("presentation-harness-profile-*"))


@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGTERM], ids=["SIGINT", "SIGTERM"])
def test_repeated_interrupt_during_launch_waits_for_chrome_group(
    tmp_path: Path, waiting_chrome: Path, interrupt: signal.Signals
) -> None:
    with run_harness(tmp_path, waiting_chrome) as runner:
        wait_for_file(tmp_path / "chrome-started")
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
        assert slot.is_dir()
        (tmp_path / "allow-chrome-exit").touch()
        runner.send_signal(interrupt)
        runner.communicate(timeout=5)
        assert_runner_cleaned_up(tmp_path, runner)
        assert not slot.exists(), "runner exited before the Chrome launch released its startup slot"
