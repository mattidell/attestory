"""Exercise the presentation runner's cleanup through its CLI."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "tools/presentation_harness"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is unavailable")


@pytest.mark.parametrize("leaked_handle", [False, True], ids=["server-close", "exit-backstop"])
def test_runner_exits_after_dispose_failure(tmp_path: Path, leaked_handle: bool) -> None:
    chrome = tmp_path / "demo-chrome"
    chrome.write_text("#!/usr/bin/env node\nprocess.exit(7);\n", encoding="utf-8")
    chrome.chmod(0o700)
    env = {
        **os.environ,
        "DEMO_RUNNER_STATE": str(tmp_path),
        "DEMO_RUNNER_LEAK": "1" if leaked_handle else "0",
        "DEMO_CHROME_LAUNCH_TIMEOUT_MS": "2000",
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
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True,
    )
    timed_out = False
    try:
        _, stderr = runner.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        if runner.poll() is None:
            runner.kill()
            runner.communicate(timeout=2)
        for profile in tmp_path.glob("presentation-harness-profile-*"):
            shutil.rmtree(profile)

    assert (tmp_path / "dispose-failed").exists(), "profile removal failure was injected"
    assert (tmp_path / "server-closed").exists(), "server close did not complete after dispose failed"
    assert not timed_out, "runner remained alive after server close"
    assert runner.returncode == 2
    assert '"reason": "browser-cleanup-failed"' in stderr
