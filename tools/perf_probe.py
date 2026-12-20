"""Measure the hot paths Stage 7 is trying to speed up, the same way every time.

Subcommands:

- ``run``: named workloads, unprofiled, median/IQR/min/max as JSON.
- ``profile``: cProfile top-N by own time, with call counts.
- ``ab --base <ref>``: the same workloads on a temporary detached worktree of
  ``<ref>`` and on the working tree, alternating iterations, as a markdown
  delta table for a PR body.
- ``ci-summary <dir>...``: worker seconds, summed shard session, CPU and runner
  CPU model from ``gh run download`` shard artifacts.

Workloads (``--list`` prints them): ``project``, ``currency``, ``run``,
``reference`` and ``live`` all work on the Track 5 return
(``tests/helpers/sli_recording.py``, ``Return().plain()``); ``node:<pytest id>``
runs one test with ``-n 0`` in a subprocess, and the presets
``lattice-blocked-current``, ``mortgage-slowest`` and ``age-blindness`` name
three slow ones.

Each in-process workload runs in its own worker process, so one workload's
caches and allocator state never reach the next. Measurements are evidence for
a PR body, not verification, and are never committed. Take the heavy-run lock
around a measuring run (``docs/plans/simplification-and-python-plan.md``,
Stage 7 decision 8) and wait while another worktree holds it::

    LOCK="$(git rev-parse --git-common-dir)/stage7-heavy-run.lock"
    until mkdir "$LOCK" 2>/dev/null; do sleep 20; done
    trap 'rmdir "$LOCK" 2>/dev/null || true' EXIT
    python3 tools/perf_probe.py run
"""

from __future__ import annotations

import argparse
import contextlib
import cProfile
import gc
import json
import os
import platform
import pstats
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence, TypedDict

ROOT = Path(__file__).resolve().parents[1]

SCHEMA = "perf-probe.v1"
DEFAULT_REPEAT = 7
DEFAULT_TOP = 25
PROTOCOL = "@@perf-probe "
WORKTREE_PARENT = Path("temp/perf-probe")

IN_PROCESS = ("project", "currency", "run", "reference", "live")
# Synthetic workloads exist so the smoke test can exercise the pipeline without
# building the Track 5 return. They are not part of any baseline.
SYNTHETIC = ("noop", "boom")
PRESETS = {
    "lattice-blocked-current": (
        "tests/test_incremental_lattice.py::test_every_fixture_prefix_matches_isolated_full_rebuild"
        "[packages/sample_data/sli_correction_t1/workspace/acts.blocked.jsonl-current]"
    ),
    "mortgage-slowest": (
        "tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::"
        "test_late_member_is_reclosed_and_recorded_through_offered_review"
    ),
    "age-blindness": "tests/test_age_blindness_asked.py::test_authority_matrix_and_late_on_the_current_core",
}
# A preset whose id is a function parametrized per case selects one test per
# case, and a base revision from before the split selects one. It must pass
# every test its own tree collects. Every other id must select exactly one.
PER_CASE_PRESETS = frozenset({PRESETS["age-blindness"]})
NODE_PREFIX = "node:"


class Stats(TypedDict):
    median: float
    iqr: float
    min: float
    max: float


def all_workloads() -> list[str]:
    return [*IN_PROCESS, *(f"{NODE_PREFIX}{name}" for name in PRESETS)]


def node_id(workload: str) -> str:
    """The pytest id behind ``node:<preset or id>``."""
    name = workload[len(NODE_PREFIX):]
    return PRESETS.get(name, name)


def validate_workload(workload: str) -> str:
    if workload in IN_PROCESS or workload in SYNTHETIC:
        return workload
    if workload.startswith(NODE_PREFIX) and workload[len(NODE_PREFIX):]:
        return workload
    raise argparse.ArgumentTypeError(
        f"unknown workload {workload!r}; use one of {', '.join(all_workloads())} or node:<pytest id>"
    )


def summarize(samples: Sequence[float]) -> Stats:
    if not samples:
        raise ValueError("no samples")
    ordered = sorted(samples)
    if len(ordered) > 1:
        q1, _, q3 = statistics.quantiles(ordered, n=4, method="inclusive")
    else:
        q1 = q3 = ordered[0]
    return Stats(median=statistics.median(ordered), iqr=q3 - q1, min=ordered[0], max=ordered[-1])


# ---------------------------------------------------------------------------
# Workload construction. Imports are lazy so `noop` and the parsers stay cheap
# and so a worker imports whichever tree its --root names.
# ---------------------------------------------------------------------------


def build_in_process(workload: str) -> Callable[[], object]:
    """Do the untimed setup and return the callable one iteration times."""
    if workload == "noop":
        return lambda: sum(range(1000))
    if workload == "boom":
        return lambda: 1 / 0

    from packages.derivation.live import live_coordinate_run
    from packages.derivation.live_workspace import WorkspaceCapability
    from packages.derivation.loader import DerivationSchemas
    from packages.derivation.reference_runner import run_reference
    from packages.derivation.runner import run
    from packages.kernel.currency import compute_currency
    from packages.kernel.findings import project
    from tests import core_v1
    from tests.helpers.live_run_probes import capturing_contexts
    from tests.helpers.sli_recording import SCOPE, USER, Return

    workspace = Return()
    workspace.plain()
    acts = workspace.acts()
    registry = workspace.registry
    state = project(acts, registry)
    schemas = DerivationSchemas()

    def live() -> object:
        with tempfile.TemporaryDirectory(prefix="perf-probe-live-") as work:
            outcome = live_coordinate_run(
                WorkspaceCapability(Path(work) / "workspace"), repo_root=core_v1.ROOT, authoritative_acts=acts,
                workspace_revision=len(acts), run_scope=SCOPE, scope_user=USER,
                request={"schema": "run-request.v1"}, run_id="demo.run.perf-probe",
                governance_pins=[], surface=core_v1.SURFACE, output_name="perf-probe.json",
            )
            if outcome.refusal is not None:
                raise AssertionError(f"live run refused: {outcome.refusal!r}")
            return outcome

    if workload == "live":
        return live
    # The forward and reference runners read the context the coordinator marshals.
    with capturing_contexts() as captured:
        live()
    [context] = captured
    if workload == "run":
        return lambda: run(context, schemas)
    if workload == "reference":
        return lambda: run_reference(context, schemas)
    if workload == "project":
        return lambda: project(acts, registry)
    if workload == "currency":
        return lambda: compute_currency(state)
    raise ValueError(workload)


def pytest_command(pytest_id: str) -> list[str]:
    return [sys.executable, "-m", "pytest", pytest_id, "-n", "0", "-q", "--tb=short",
            "-p", "no:cacheprovider", "--no-header"]


def pytest_env() -> dict[str, str]:
    env = dict(os.environ)
    for name in ("NO_COLOR", "FORCE_COLOR"):
        env.pop(name, None)
    return env


_COLLECTED = re.compile(r"(\d+) tests? collected")


def collected_count(pytest_id: str, root: Path) -> int:
    """How many tests ``pytest_id`` selects in the tree at ``root``."""
    command = [sys.executable, "-m", "pytest", pytest_id, "--collect-only", "-q", "-n", "0",
               "-p", "no:cacheprovider", "--no-header"]
    completed = subprocess.run(command, cwd=root, env=pytest_env(), capture_output=True, text=True, check=False)
    match = _COLLECTED.search(completed.stdout)
    if completed.returncode != 0 or match is None:
        raise RuntimeError(f"{pytest_id}: could not count the collected tests:\n{completed.stdout[-2000:]}")
    return int(match.group(1))


def single_pass_problem(output: str, expected: int = 1) -> str | None:
    """None when pytest's summary says exactly ``expected`` tests ran and passed.

    A zero exit also covers a skipped test or an id that selects a different
    number, and neither is a measurement of the workload.
    """
    summary = re.compile(rf"{expected} passed(?:, \d+ (?:warnings?|subtests passed))* in [0-9.]+s\b.*")
    lines = [line.strip().strip("=").strip() for line in output.splitlines() if line.strip()]
    if lines and summary.fullmatch(lines[-1]):
        return None
    what = "exactly one passing test" if expected == 1 else f"exactly {expected} passing tests"
    return f"expected {what}, got {lines[-1] if lines else 'no output'!r}"


def run_node_once(pytest_id: str, root: Path) -> tuple[float, float]:
    """One pytest subprocess: its wall seconds and the CPU seconds of its tree."""
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    completed = subprocess.run(pytest_command(pytest_id), cwd=root, env=pytest_env(),
                               capture_output=True, text=True, check=False)
    wall = time.perf_counter() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if completed.returncode != 0:
        raise RuntimeError(f"{pytest_id} exited {completed.returncode}:\n{completed.stdout[-2000:]}")
    expected = collected_count(pytest_id, root) if pytest_id in PER_CASE_PRESETS else 1
    problem = single_pass_problem(completed.stdout, expected)
    if problem:
        raise RuntimeError(f"{pytest_id}: {problem}:\n{completed.stdout[-2000:]}")
    return wall, (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)


def time_once(call: Callable[[], object]) -> tuple[float, float]:
    gc.collect()
    cpu_start = time.process_time()
    start = time.perf_counter()
    call()
    return time.perf_counter() - start, time.process_time() - cpu_start


# ---------------------------------------------------------------------------
# Worker: one process per (tree, workload), driven line by line over stdio.
# ---------------------------------------------------------------------------


def worker_main(root: Path, workload: str) -> int:
    root = root.resolve()
    # Import the tree under test, not the tools/ directory this script sits in.
    script_dir = Path(__file__).resolve().parent
    sys.path[:] = [str(root), *(p for p in sys.path if Path(p or ".").resolve() != script_dir)]
    os.chdir(root)
    step: Callable[[], tuple[float, float]]
    if workload.startswith(NODE_PREFIX):
        pytest_id = node_id(workload)
        step = lambda: run_node_once(pytest_id, root)  # noqa: E731
    else:
        call = build_in_process(workload)
        step = lambda: time_once(call)  # noqa: E731
    emit({"ready": True})
    for line in sys.stdin:
        if line.strip() != "step":
            break
        try:
            wall, cpu = step()
            emit({"wall": wall, "cpu": cpu})
        except Exception as exc:  # report to the driver, which stops the measurement
            emit({"error": f"{exc.__class__.__name__}: {exc}"})
            return 1
    return 0


def emit(message: Mapping[str, Any]) -> None:
    sys.stdout.write(PROTOCOL + json.dumps(message) + "\n")
    sys.stdout.flush()


class Worker:
    """A worker subprocess on one tree and one workload."""

    def __init__(self, root: Path, workload: str) -> None:
        self.workload = workload
        self.process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "_worker", "--root", str(root), "--workload", workload],
            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=pytest_env(),
        )
        self._read()  # ready

    def _read(self) -> dict[str, Any]:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            if line.startswith(PROTOCOL):
                message = json.loads(line[len(PROTOCOL):])
                if "error" in message:
                    raise RuntimeError(f"{self.workload}: {message['error']}")
                return dict(message)
        raise RuntimeError(f"{self.workload}: worker exited {self.process.wait()} before answering")

    def step(self) -> tuple[float, float]:
        assert self.process.stdin is not None
        self.process.stdin.write("step\n")
        self.process.stdin.flush()
        message = self._read()
        return float(message["wall"]), float(message["cpu"])

    def close(self) -> None:
        if self.process.stdin is not None:
            with contextlib.suppress(OSError):
                self.process.stdin.write("quit\n")
                self.process.stdin.close()
        self.process.wait()


@contextlib.contextmanager
def workers(root: Path, workload: str) -> Iterator[Worker]:
    worker = Worker(root, workload)
    try:
        yield worker
    finally:
        worker.close()


def default_warmup(workload: str) -> int:
    return 0 if workload.startswith(NODE_PREFIX) else 1


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


def machine() -> dict[str, str]:
    return {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine(),
            "cpu_model": cpu_model()}


def cpu_model() -> str:
    """The CPU model of this machine, or ``unknown``."""
    try:
        if platform.system() == "Darwin":
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                                  text=True, check=True).stdout.strip() or "unknown"
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                return line.partition(":")[2].strip() or "unknown"
    except (OSError, subprocess.CalledProcessError):
        pass
    return "unknown"


def measure(root: Path, workload: str, repeat: int, warmup: int) -> dict[str, Any]:
    walls: list[float] = []
    cpus: list[float] = []
    with workers(root, workload) as worker:
        for _ in range(warmup):
            worker.step()
        for _ in range(repeat):
            wall, cpu = worker.step()
            walls.append(wall)
            cpus.append(cpu)
    return {"samples": repeat, "wall_s": summarize(walls), "cpu_s": summarize(cpus)}


def command_run(workloads: Sequence[str], repeat: int, warmup: int | None) -> dict[str, Any]:
    results = {w: measure(ROOT, w, repeat, default_warmup(w) if warmup is None else warmup) for w in workloads}
    return {"schema": SCHEMA, "repeat": repeat, "machine": machine(), "workloads": results}


# ---------------------------------------------------------------------------
# ab
# ---------------------------------------------------------------------------


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd or ROOT, capture_output=True, text=True, check=True).stdout.strip()


@contextlib.contextmanager
def temporary_worktree(ref: str, parent: Path, repo: Path = ROOT) -> Iterator[Path]:
    """A detached worktree of ``ref`` under ``parent``, removed on exit."""
    parent.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="base-", dir=parent))
    added = False
    try:
        git("worktree", "add", "--detach", "--force", str(path), ref, cwd=repo)
        added = True
        yield path
    finally:
        if added:
            subprocess.run(["git", "worktree", "remove", "--force", str(path)], cwd=repo,
                           capture_output=True, text=True, check=False)
        # Not `git worktree prune`: that drops every registration whose directory is
        # missing, including other agents' worktrees on an unplugged volume.
        shutil.rmtree(path, ignore_errors=True)


def measure_pair(base: Path, head: Path, workload: str, repeat: int, warmup: int) -> dict[str, Any]:
    """Alternate base and head iterations; flip who goes first on every other round."""
    samples: dict[str, dict[str, list[float]]] = {
        side: {"wall": [], "cpu": []} for side in ("base", "head")}
    with workers(base, workload) as base_worker, workers(head, workload) as head_worker:
        sides = {"base": base_worker, "head": head_worker}
        for _ in range(warmup):
            for worker in sides.values():
                worker.step()
        for index in range(repeat):
            for side in (("base", "head") if index % 2 == 0 else ("head", "base")):
                wall, cpu = sides[side].step()
                samples[side]["wall"].append(wall)
                samples[side]["cpu"].append(cpu)
    return {side: {"samples": repeat, "wall_s": summarize(rows["wall"]), "cpu_s": summarize(rows["cpu"])}
            for side, rows in samples.items()}


def delta_percent(base: float, head: float) -> str:
    if base == 0:
        return "n/a"
    return f"{(head - base) / base * 100:+.1f}%"


def format_seconds(seconds: float) -> str:
    if seconds < 0.001:
        return f"{seconds * 1e6:.0f} µs"
    return f"{seconds * 1000:.1f} ms" if seconds < 1 else f"{seconds:.2f} s"


def delta_table(results: Mapping[str, Mapping[str, Any]], *, base_label: str, head_label: str,
                repeat: int) -> str:
    lines = [
        f"A/B, {repeat} alternating repeats, base `{base_label}` vs head `{head_label}`. "
        "Median wall (IQR); CPU is process user+system.",
        "",
        "| workload | base wall | head wall | wall delta | base CPU | head CPU | CPU delta |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for workload, pair in results.items():
        base, head = pair["base"], pair["head"]
        cells = [f"`{workload}`"]
        for key in ("wall_s", "cpu_s"):
            b, h = base[key], head[key]
            cells += [f"{format_seconds(b['median'])} ({format_seconds(b['iqr'])})",
                      f"{format_seconds(h['median'])} ({format_seconds(h['iqr'])})",
                      delta_percent(b["median"], h["median"])]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def head_label() -> str:
    sha = git("rev-parse", "--short", "HEAD")
    dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    return f"{sha}{' + working tree' if dirty else ''}"


def command_ab(base_ref: str, workloads: Sequence[str], repeat: int, warmup: int | None) -> str:
    base_label = git("rev-parse", "--short", base_ref)
    results: dict[str, Mapping[str, Any]] = {}
    with temporary_worktree(base_ref, ROOT / WORKTREE_PARENT) as base:
        for workload in workloads:
            results[workload] = measure_pair(
                base, ROOT, workload, repeat, default_warmup(workload) if warmup is None else warmup)
    return delta_table(results, base_label=f"{base_ref} ({base_label})", head_label=head_label(), repeat=repeat)


# ---------------------------------------------------------------------------
# profile
# ---------------------------------------------------------------------------


def display_path(filename: str) -> str:
    try:
        return str(Path(filename).resolve().relative_to(ROOT))
    except (ValueError, OSError):
        parts = Path(filename).parts
        return "/".join(parts[-2:]) if len(parts) > 1 else filename


def profile_rows(profiler: cProfile.Profile, top: int) -> tuple[float, list[tuple[int, int, float, float, str]]]:
    stats = pstats.Stats(profiler)
    table = getattr(stats, "stats")
    total = sum(entry[2] for entry in table.values())
    rows = [(entry[1], entry[0], entry[2], entry[3], f"{display_path(file)}:{line}({name})")
            for (file, line, name), entry in table.items()]
    rows.sort(key=lambda row: row[2], reverse=True)
    return total, rows[:top]


def command_profile(workload: str, top: int) -> str:
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    profiler = cProfile.Profile()
    if workload.startswith(NODE_PREFIX):
        import pytest

        profiler.enable()
        code = pytest.main([node_id(workload), "-n", "0", "-q", "--tb=short", "-p", "no:cacheprovider"])
        profiler.disable()
        if code != 0:
            raise RuntimeError(f"{node_id(workload)} exited {int(code)}")
    else:
        call = build_in_process(workload)
        call()  # one unprofiled iteration so first-call costs are out of the table
        gc.collect()
        profiler.enable()
        call()
        profiler.disable()
    total, rows = profile_rows(profiler, top)
    lines = [
        f"cProfile of `{workload}`, top {top} by own time. cProfile inflates call-heavy code, "
        "so shares are for locating, not for measuring a gain.",
        "",
        "| own s | own % | cumulative s | calls | function |",
        "| ---: | ---: | ---: | ---: | :--- |",
    ]
    for calls, _primitive, own, cumulative, where in rows:
        lines.append(f"| {own:.3f} | {own / total * 100:.1f}% | {cumulative:.3f} | {calls} | `{where}` |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# ci-summary
# ---------------------------------------------------------------------------

CPU_MODEL_FILE = "runner-cpu.txt"
UNKNOWN = "unknown"


def summarize_artifact_dir(directory: Path) -> dict[str, Any]:
    """One ``gh run download`` directory holding ``pytest-durations-shard-N/`` folders."""
    from tools.ci_gate import accounting, parse_manifest

    manifests = []
    models: list[str] = []
    for manifest_path in sorted(directory.glob("pytest-durations-shard-*/shard-manifest.json")):
        manifests.append(parse_manifest(json.loads(manifest_path.read_text(encoding="utf-8"))))
        model_path = manifest_path.parent / CPU_MODEL_FILE
        model = model_path.read_text(encoding="utf-8").strip() if model_path.is_file() else ""
        models.append(model or UNKNOWN)
    if not manifests:
        raise ValueError(f"no pytest-durations-shard-*/shard-manifest.json under {directory.name}")
    expected = {manifest["shard_count"] for manifest in manifests}
    indexes = sorted(manifest["shard_index"] for manifest in manifests)
    if len(expected) != 1 or indexes != list(range(next(iter(expected)))):
        raise ValueError(f"{directory.name}: shards {indexes} are not the complete set of {sorted(expected)}")
    totals = accounting(manifests)
    # accounting() skips a shard that lacks a record, which would understate the
    # sum. A total over fewer shards than the run had is unknown, not smaller.
    if any(not manifest["cpu"]["available"] for manifest in manifests):
        totals["cpu_user_seconds"] = None
    if any(manifest["junit"] is None for manifest in manifests):
        totals["worker_wall_seconds"] = totals["shard_junit_session_sum_seconds"] = None
    return {
        "run": directory.name,
        "shards": len(manifests),
        "worker_s": totals["worker_wall_seconds"],
        "session_sum_s": totals["shard_junit_session_sum_seconds"],
        "cpu_user_s": totals["cpu_user_seconds"],
        "cpu_models": sorted(set(models)) if models else [UNKNOWN],
    }


def command_ci_summary(directories: Sequence[Path]) -> str:
    rows = [summarize_artifact_dir(directory) for directory in directories]

    def number(value: object) -> str:
        return f"{value:,.0f}" if isinstance(value, (int, float)) else UNKNOWN

    lines = [
        "| run | shards | worker-s | summed shard session s | user CPU s | runner CPU model |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for row in rows:
        lines.append(f"| {row['run']} | {row['shards']} | {number(row['worker_s'])} | "
                     f"{number(row['session_sum_s'])} | {number(row['cpu_user_s'])} | "
                     f"{'; '.join(row['cpu_models'])} |")
    if len(rows) > 1:
        def middle(key: str) -> str:
            # A median over fewer runs than the label says would mislead.
            values = [row[key] for row in rows]
            if not all(isinstance(value, (int, float)) for value in values):
                return UNKNOWN
            return number(statistics.median(values))
        lines.append(f"| **median of {len(rows)}** | | {middle('worker_s')} | {middle('session_sum_s')} | "
                     f"{middle('cpu_user_s')} | |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def workload_arguments(parser: argparse.ArgumentParser, *, default_all: bool) -> None:
    parser.add_argument("--workload", "-w", action="append", type=validate_workload, dest="workloads",
                        metavar="NAME", help="repeatable; node:<pytest id> runs one test with -n 0"
                        + ("; default: every workload" if default_all else ""))


def measuring_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repeat", type=int, default=DEFAULT_REPEAT, help=f"measured iterations (default {DEFAULT_REPEAT})")
    parser.add_argument("--warmup", type=int, default=None,
                        help="unmeasured iterations first (default 1 in-process, 0 for node: workloads)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="perf_probe.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--list", action="store_true", help="print the workload names and exit")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", help="unprofiled median/IQR/min/max as JSON")
    workload_arguments(run, default_all=True)
    measuring_arguments(run)
    profile = commands.add_parser("profile", help="cProfile top-N by own time")
    profile.add_argument("workload", type=validate_workload)
    profile.add_argument("--top", type=int, default=DEFAULT_TOP)
    ab = commands.add_parser("ab", help="alternating base/head comparison as a markdown table")
    ab.add_argument("--base", required=True, help="git ref to measure against, e.g. origin/main")
    workload_arguments(ab, default_all=True)
    measuring_arguments(ab)
    ci = commands.add_parser("ci-summary", help="summarize gh run download shard artifacts")
    ci.add_argument("directories", nargs="+", type=Path)
    worker = commands.add_parser("_worker", help=argparse.SUPPRESS)
    worker.add_argument("--root", type=Path, required=True)
    worker.add_argument("--workload", required=True, type=validate_workload)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.list:
        sys.stdout.write("\n".join(all_workloads()) + "\n")
        return 0
    if args.command is None:
        parser.error("a subcommand is required")
    if args.command == "_worker":
        return worker_main(args.root, args.workload)
    if args.command in ("run", "ab") and args.repeat < 1:
        parser.error("--repeat must be at least 1")
    workloads = (args.workloads or all_workloads()) if args.command in ("run", "ab") else []
    if args.command == "run":
        sys.stdout.write(json.dumps(command_run(workloads, args.repeat, args.warmup), indent=2) + "\n")
    elif args.command == "ab":
        sys.stdout.write(command_ab(args.base, workloads, args.repeat, args.warmup) + "\n")
    elif args.command == "profile":
        sys.stdout.write(command_profile(args.workload, args.top) + "\n")
    elif args.command == "ci-summary":
        sys.path.insert(0, str(ROOT))
        sys.stdout.write(command_ci_summary(args.directories) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
