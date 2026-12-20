"""Smoke tests for tools/perf_probe.py: parsing, JSON shape, one tiny workload.

The Track 5 workloads take seconds to build, so these use the synthetic
``noop`` workload through the real worker process.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools import perf_probe
from tools.ci_gate import CpuRecord, JunitRecord, ShardManifest


def _main(argv: list[str]) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = perf_probe.main(argv)
    assert code == 0
    return out.getvalue()


class ParsingTests(unittest.TestCase):
    def test_every_subcommand_parses_with_its_defaults(self) -> None:
        parser = perf_probe.build_parser()
        run = parser.parse_args(["run"])
        self.assertEqual((run.command, run.repeat, run.workloads, run.warmup), ("run", 7, None, None))
        self.assertEqual(parser.parse_args(["profile", "live"]).top, perf_probe.DEFAULT_TOP)
        ab = parser.parse_args(["ab", "--base", "origin/main", "-w", "project", "-w", "node:mortgage-slowest"])
        self.assertEqual((ab.base, ab.workloads), ("origin/main", ["project", "node:mortgage-slowest"]))
        self.assertEqual(parser.parse_args(["ci-summary", "a", "b"]).directories, [Path("a"), Path("b")])

    def test_unknown_workload_is_refused_and_node_ids_pass(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            perf_probe.build_parser().parse_args(["run", "--workload", "nonsense"])
        self.assertEqual(perf_probe.validate_workload("node:tests/test_x.py::t"), "node:tests/test_x.py::t")

    def test_list_names_every_planned_workload(self) -> None:
        names = _main(["--list"]).split()
        self.assertEqual(
            names,
            ["project", "currency", "run", "reference", "live",
             "node:lattice-blocked-current", "node:mortgage-slowest", "node:age-blindness"],
        )

    def test_presets_name_collectable_tests(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for preset, pytest_id in perf_probe.PRESETS.items():
            path = pytest_id.partition("::")[0]
            self.assertTrue((root / path).is_file(), preset)
            self.assertEqual(perf_probe.node_id(f"node:{preset}"), pytest_id)


class StatsTests(unittest.TestCase):
    def test_summary_is_median_iqr_min_max(self) -> None:
        stats = perf_probe.summarize([5.0, 1.0, 3.0, 2.0, 4.0])
        self.assertEqual(stats, {"median": 3.0, "iqr": 2.0, "min": 1.0, "max": 5.0})
        self.assertEqual(perf_probe.summarize([2.0]), {"median": 2.0, "iqr": 0.0, "min": 2.0, "max": 2.0})
        with self.assertRaises(ValueError):
            perf_probe.summarize([])

    def test_delta_table_reads_head_against_base(self) -> None:
        pair = {side: {"samples": 3, "wall_s": perf_probe.summarize([wall] * 3),
                       "cpu_s": perf_probe.summarize([wall] * 3)} for side, wall in (("base", 2.0), ("head", 1.0))}
        table = perf_probe.delta_table({"live": pair}, base_label="base", head_label="head", repeat=3)
        self.assertIn("| `live` | 2.00 s (0 µs) | 1.00 s (0 µs) | -50.0% |", table)


class RunTests(unittest.TestCase):
    def test_run_prints_the_json_shape_for_one_tiny_workload(self) -> None:
        document = json.loads(_main(["run", "-w", "noop", "--repeat", "3"]))
        self.assertEqual(document["schema"], perf_probe.SCHEMA)
        self.assertEqual(document["repeat"], 3)
        self.assertEqual(set(document["machine"]), {"python", "system", "machine", "cpu_model"})
        entry = document["workloads"]["noop"]
        self.assertEqual(entry["samples"], 3)
        for clock in ("wall_s", "cpu_s"):
            self.assertEqual(set(entry[clock]), {"median", "iqr", "min", "max"})
            self.assertLessEqual(entry[clock]["min"], entry[clock]["median"])
            self.assertLessEqual(entry[clock]["median"], entry[clock]["max"])

    def test_pair_alternates_two_trees_and_reports_both_sides(self) -> None:
        root = Path(__file__).resolve().parents[1]
        pair = perf_probe.measure_pair(root, root, "noop", repeat=4, warmup=1)
        self.assertEqual(set(pair), {"base", "head"})
        self.assertEqual(pair["base"]["samples"], pair["head"]["samples"])

    def test_worker_error_is_reported_not_swallowed(self) -> None:
        root = Path(__file__).resolve().parents[1]
        with self.assertRaises(RuntimeError):
            perf_probe.measure(root, "boom", repeat=1, warmup=0)


class NodeWorkloadTests(unittest.TestCase):
    def test_only_one_passing_test_counts_as_a_measurement(self) -> None:
        self.assertIsNone(perf_probe.single_pass_problem("\n1 passed in 0.12s\n"))
        self.assertIsNone(perf_probe.single_pass_problem("1 passed, 3 subtests passed in 2.50s (0:00:02)"))
        for output in ("1 skipped in 0.01s", "2 passed in 1.00s", "1 passed, 1 skipped in 1.00s", "1 deselected in 0.01s", ""):
            self.assertIsNotNone(perf_probe.single_pass_problem(output), output)

    def test_a_per_case_preset_must_pass_every_test_its_tree_collects(self) -> None:
        self.assertEqual(perf_probe.PER_CASE_PRESETS, {perf_probe.node_id("node:age-blindness")})
        self.assertIsNone(perf_probe.single_pass_problem("39 passed in 29.10s", 39))
        for output in ("1 passed in 0.12s", "38 passed, 1 skipped in 29.10s", "39 passed, 1 failed in 29.10s"):
            self.assertIsNotNone(perf_probe.single_pass_problem(output, 39), output)

    def test_collected_count_reads_this_tree_and_a_split_and_an_unsplit_test(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "test_demo.py").write_text(
                "import pytest\n"
                "@pytest.mark.parametrize('n', range(3))\n"
                "def test_split(n): pass\n"
                "def test_whole(): pass\n"
            )
            self.assertEqual(perf_probe.collected_count("test_demo.py::test_split", root), 3)
            self.assertEqual(perf_probe.collected_count("test_demo.py::test_whole", root), 1)
            with self.assertRaises(RuntimeError):
                perf_probe.collected_count("test_demo.py::test_missing", root)


class WorktreeTests(unittest.TestCase):
    def test_temporary_worktree_is_removed_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw) / "repo"
            repo.mkdir()
            for args in (["init", "-q"], ["config", "user.email", "demo@example.invalid"],
                         ["config", "user.name", "Demo"], ["commit", "-q", "--allow-empty", "-m", "demo"]):
                perf_probe.git(*args, cwd=repo)
            parent = Path(raw) / "temp" / "perf-probe"
            with self.assertRaises(KeyError), perf_probe.temporary_worktree("HEAD", parent, repo) as path:
                self.assertTrue(path.is_dir())
                raise KeyError("measurement failed")
            self.assertEqual(list(parent.iterdir()), [])
            self.assertEqual(len(perf_probe.git("worktree", "list", cwd=repo).splitlines()), 1)


def _manifest(index: int, *, session: float, user: float) -> ShardManifest:
    return ShardManifest(
        format=1, shard_index=index, shard_count=2, nproc=4, pytest_exit=0, collection_sha256="demo",
        collected_count=1, assigned_count=1, problems=[],
        cpu=CpuRecord(available=True, user_seconds=user, system_seconds=1.0, elapsed_seconds=session),
        junit=JunitRecord(session_seconds=session, testcase_seconds=session / 2, tests_attr=1,
                          testcase_count=1, failures=0, errors=0, skipped=0),
        executions=[],
    )


class CiSummaryTests(unittest.TestCase):
    def test_reads_artifacts_and_reports_a_missing_cpu_model_as_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            run = Path(raw) / "demo-run-1"
            for index, user in ((0, 100.0), (1, 200.0)):
                shard = run / f"pytest-durations-shard-{index}"
                shard.mkdir(parents=True)
                (shard / "shard-manifest.json").write_text(json.dumps(_manifest(index, session=60.0, user=user)))
            old = perf_probe.summarize_artifact_dir(run)
            self.assertEqual((old["shards"], old["worker_s"], old["session_sum_s"], old["cpu_user_s"]),
                             (2, 60.0, 120.0, 300.0))
            self.assertEqual(old["cpu_models"], ["unknown"])
            (run / "pytest-durations-shard-0" / perf_probe.CPU_MODEL_FILE).write_text("Demo CPU 9000\n")
            self.assertEqual(perf_probe.summarize_artifact_dir(run)["cpu_models"], ["Demo CPU 9000", "unknown"])
            table = perf_probe.command_ci_summary([run, run, run])
            self.assertIn("| demo-run-1 | 2 | 60 | 120 | 300 | Demo CPU 9000; unknown |", table)
            self.assertIn("**median of 3**", table)

    def test_incomplete_shard_set_is_an_error_and_missing_cpu_is_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            run = Path(raw) / "demo-run-2"
            for index in (0, 1):
                shard = run / f"pytest-durations-shard-{index}"
                shard.mkdir(parents=True)
                manifest = _manifest(index, session=60.0, user=100.0)
                if index == 1:
                    manifest["cpu"] = CpuRecord(available=False, user_seconds=None,
                                                system_seconds=None, elapsed_seconds=None)
                (shard / "shard-manifest.json").write_text(json.dumps(manifest))
            self.assertIsNone(perf_probe.summarize_artifact_dir(run)["cpu_user_s"])
            shutil.rmtree(run / "pytest-durations-shard-1")
            with self.assertRaises(ValueError):
                perf_probe.summarize_artifact_dir(run)

    def test_median_is_unknown_unless_every_run_has_the_value(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            runs = []
            for name, available in (("demo-run-a", True), ("demo-run-b", False)):
                run = Path(raw) / name
                shard = run / "pytest-durations-shard-0"
                shard.mkdir(parents=True)
                manifest = _manifest(0, session=60.0, user=100.0)
                manifest["shard_count"] = 1
                if not available:
                    manifest["cpu"] = CpuRecord(available=False, user_seconds=None,
                                                system_seconds=None, elapsed_seconds=None)
                (shard / "shard-manifest.json").write_text(json.dumps(manifest))
                runs.append(run)
            last = perf_probe.command_ci_summary(runs).splitlines()[-1]
            self.assertEqual(last, "| **median of 2** | | 30 | 60 | unknown | |")

    def test_empty_directory_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw, self.assertRaises(ValueError):
            perf_probe.summarize_artifact_dir(Path(raw))


if __name__ == "__main__":
    unittest.main()
