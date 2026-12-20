"""The stale-binary guard and ``ATTESTORY_ACCEL`` switch, on synthetic trees.

No test here compiles anything. ``tools.build_mypyc.build`` runs with a fake
compile step that writes placeholder files where mypyc would put ``.so``
files, so the manifest the guard checks is the one the real tool writes. The
real compile and the fresh-process behavior are in
``tests/test_accel_guard_process.py``.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from collections.abc import Sequence
from importlib.machinery import ExtensionFileLoader, ModuleSpec, SourceFileLoader
from pathlib import Path
from unittest import mock

from packages import accel_guard
from tools import build_mypyc

REPO = Path(__file__).resolve().parents[1]
ALLOW = tuple(accel_guard.ALLOWLIST)
FIRST = ALLOW[0]
OTHER_MODULE = "packages/zz_not_allowlisted.py"


def fake_compile(root: Path, allowlist: Sequence[str], *, group: str | None = None) -> None:
    """Write placeholder compiled files where mypyc would.

    A one-module build keeps its runtime beside the module; a multi-module
    build keeps ``<group>__mypyc`` at the repository root.
    """
    suffix = accel_guard.running_interpreter()[1]
    for relpath in allowlist:
        (root / (relpath[: -len(".py")] + suffix)).write_bytes(b"compiled " + relpath.encode())
    if group is None and len(allowlist) > 1:
        group = "d256f8eff5da9c206936"
    runtime = f"{group}__mypyc{suffix}" if group else allowlist[0][: -len(".py")] + "__mypyc" + suffix
    (root / runtime).write_bytes(b"runtime")


def make_tree(root: Path) -> None:
    for relpath in ALLOW:
        path = root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {relpath}\nVALUE = 1\n", encoding="utf-8")
    (root / OTHER_MODULE).write_text("VALUE = 1\n", encoding="utf-8")
    (root / "packages" / "accel_guard.py").write_bytes((REPO / "packages" / "accel_guard.py").read_bytes())
    (root / "tools").mkdir(exist_ok=True)
    (root / "tools" / "build_mypyc.py").write_text("# build tool\n", encoding="utf-8")
    (root / "mypy.ini").write_text("[mypy]\nstrict = True\n", encoding="utf-8")


class TreeCase(unittest.TestCase):
    def setUp(self) -> None:
        # The lane may run under ATTESTORY_ACCEL=off or require; these tests
        # choose their own mode.
        patched = mock.patch.dict(os.environ)
        patched.start()
        self.addCleanup(patched.stop)
        os.environ.pop(accel_guard.ENV_VAR, None)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        make_tree(self.root)

    def build(self) -> None:
        build_mypyc.build(self.root, compile_step=fake_compile)

    def check(self, mode: str | None = None, **kwargs: object) -> None:
        environ = {} if mode is None else {accel_guard.ENV_VAR: mode}
        accel_guard.check(str(self.root), environ=environ, install_finder=False, **kwargs)  # type: ignore[arg-type]

    def refused(self, mode: str | None = None, **kwargs: object) -> str:
        with self.assertRaises(accel_guard.AccelGuardError) as caught:
            self.check(mode, **kwargs)
        return str(caught.exception)

    def edit(self, relpath: str, text: str = "\n# edited\n") -> None:
        with open(self.root / relpath, "a", encoding="utf-8") as handle:
            handle.write(text)


class PureTreeTests(TreeCase):
    def test_nothing_built_passes_unless_compiled_is_required(self) -> None:
        for mode in (None, "", "auto", "off", "OFF"):
            self.check(mode)
        self.assertIn("nothing is built", self.refused("require"))

    def test_an_unknown_switch_value_is_refused(self) -> None:
        self.assertIn("'sideways'", self.refused("sideways"))

    def test_the_pure_check_lists_only_the_allowlisted_directories(self) -> None:
        listed: list[str] = []
        real = os.scandir

        def spy(path: str) -> object:
            listed.append(os.path.relpath(str(path), self.root))
            return real(path)

        with mock.patch("os.scandir", spy):
            self.check()
        expected = {".", *(os.path.dirname(relpath) for relpath in ALLOW)}
        self.assertEqual(set(listed), expected)
        self.assertEqual(len(listed), len(expected))


class FreshBuildTests(TreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.build()

    def test_a_fresh_build_passes_auto_and_require_and_fails_off(self) -> None:
        self.check()
        self.check("auto")
        self.check("require")
        self.assertIn("compiled files are present", self.refused("off"))

    def test_the_manifest_records_what_the_guard_checks(self) -> None:
        import json

        manifest = json.loads((self.root / accel_guard.MANIFEST_RELPATH).read_text("utf-8"))
        self.assertEqual(manifest["schema"], accel_guard.MANIFEST_SCHEMA)
        self.assertEqual(sorted(manifest["modules"]), sorted(ALLOW))
        self.assertEqual(
            (manifest["cache_tag"], manifest["ext_suffix"]), accel_guard.running_interpreter()
        )
        self.assertEqual(
            manifest["build_inputs_hash"],
            accel_guard.build_inputs_hash(str(self.root), ALLOW, accel_guard.mypy_version()),
        )
        for record in manifest["artifacts"].values():
            self.assertEqual(set(record), {"sha256", "size"})

    def test_status_reports_fresh_and_then_refuses_a_stale_build(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(build_mypyc.status(self.root), 0)
        self.assertIn(f"compiled  {FIRST}", out.getvalue())
        self.edit(FIRST)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(build_mypyc.status(self.root), 1)
        self.assertIn("REFUSED", out.getvalue())

    def test_stale_source_is_refused_by_hash_and_recovers_when_restored(self) -> None:
        original = (self.root / FIRST).read_bytes()
        self.edit(FIRST)
        for mode in (None, "require"):
            self.assertIn(f"{FIRST} source changed", self.refused(mode))
        (self.root / FIRST).write_bytes(original)
        os.utime(self.root / FIRST, (1, 1))  # mtime is irrelevant: only bytes count
        self.check("require")

    def test_changed_build_inputs_are_refused(self) -> None:
        for relpath in accel_guard.INPUT_FILES:
            with self.subTest(relpath):
                self.edit(relpath)
                self.assertIn("build inputs changed", self.refused())
                self.build()
                self.check()
        self.assertIn("allowlisted but not built", self.refused(allowlist=(*ALLOW, OTHER_MODULE)))
        self.assertIn("no longer allowlisted", self.refused(allowlist=ALLOW[1:] or (OTHER_MODULE,)))

    def test_a_changed_mypy_version_is_a_changed_build_input(self) -> None:
        with mock.patch.object(accel_guard, "mypy_version", lambda: "0.0.0-other"):
            self.assertIn("build inputs changed", self.refused())

    def test_an_unrecorded_compiled_file_is_refused(self) -> None:
        suffix = accel_guard.running_interpreter()[1]
        stray = f"packages/zz_not_allowlisted{suffix}"
        (self.root / stray).write_bytes(b"x")
        message = self.refused()
        self.assertIn(f"{stray} is not in the manifest and belongs to no allowlisted module", message)
        (self.root / stray).unlink()
        extra = self.root / (FIRST[: -len(".py")] + "_extra" + suffix)
        extra.write_bytes(b"x")
        self.assertIn("is not in the manifest and belongs to no allowlisted module", self.refused())

    def test_a_replaced_or_missing_artifact_is_refused(self) -> None:
        suffix = accel_guard.running_interpreter()[1]
        artifact = self.root / (FIRST[: -len(".py")] + suffix)
        original = artifact.read_bytes()
        artifact.write_bytes(original + b"more")
        self.assertIn("changed since the build", self.refused())
        artifact.unlink()
        self.assertIn("is in the manifest but missing", self.refused())

    def test_a_build_for_another_interpreter_is_refused_both_ways(self) -> None:
        # The running interpreter differs from the one the manifest records.
        message = self.refused(interpreter=("cpython-399", ".cpython-399-plan9.so"))
        self.assertIn("built for", message)
        self.assertIn("running cpython-399", message)
        # The manifest agrees with the running interpreter, but a file on disk
        # carries a foreign tag and would silently not load.
        foreign = self.root / (FIRST[: -len(".py")] + ".cpython-399-plan9.so")
        foreign.write_bytes(b"x")
        self.assertIn("is not loadable by this interpreter", self.refused())

    def test_an_unreadable_or_foreign_manifest_is_refused(self) -> None:
        manifest = self.root / accel_guard.MANIFEST_RELPATH
        manifest.write_text("{not json", encoding="utf-8")
        self.assertIn("unreadable manifest", self.refused())
        manifest.write_text('{"schema": "other"}', encoding="utf-8")
        self.assertIn("is not accel-manifest.v1", self.refused())

    def test_every_problem_is_reported_at_once(self) -> None:
        self.edit(FIRST)
        self.edit("mypy.ini")
        message = self.refused()
        self.assertIn("source changed", message)
        self.assertIn("build inputs changed", message)


class ReviewedGapTests(TreeCase):
    def suffix(self) -> str:
        return accel_guard.running_interpreter()[1]

    def test_a_manifest_artifact_of_no_allowlisted_module_is_refused(self) -> None:
        import json

        self.build()
        stray = f"packages/zz_not_allowlisted{self.suffix()}"
        (self.root / stray).write_bytes(b"x")
        path = self.root / accel_guard.MANIFEST_RELPATH
        manifest = json.loads(path.read_text("utf-8"))
        manifest["artifacts"][stray] = {"size": 1, "sha256": "0" * 64}
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertIn(f"{stray} is in the manifest but belongs to no allowlisted module", self.refused())

    def test_a_manifest_without_artifacts_is_refused(self) -> None:
        import json

        self.build()
        for artifact in accel_guard.compiled_files(str(self.root), ALLOW, full=True):
            (self.root / artifact).unlink()
        path = self.root / accel_guard.MANIFEST_RELPATH
        manifest = json.loads(path.read_text("utf-8"))
        manifest["artifacts"] = {}
        path.write_text(json.dumps(manifest), encoding="utf-8")
        for mode in (None, "require"):
            self.assertIn(f"{FIRST} has no compiled file in the manifest", self.refused(mode))

    def test_a_same_size_replacement_is_caught_by_require_only(self) -> None:
        self.build()
        artifact = self.root / (FIRST[: -len(".py")] + self.suffix())
        artifact.write_bytes(bytes(len(artifact.read_bytes())))
        self.check()
        self.assertIn("changed since the build (bytes)", self.refused("require"))

    def test_a_source_edited_during_the_build_is_not_published(self) -> None:
        def racing(root: Path, allowlist: Sequence[str]) -> None:
            fake_compile(root, allowlist)
            with open(root / FIRST, "a", encoding="utf-8") as handle:
                handle.write("\n# edited mid-build\n")

        with self.assertRaisesRegex(RuntimeError, "changed during the build"):
            build_mypyc.build(self.root, compile_step=racing)
        self.assertFalse((self.root / "generated" / "mypyc").exists())
        self.assertEqual(accel_guard.compiled_files(str(self.root), ALLOW, full=True), [])

    def test_an_unexpected_compiler_output_is_not_published(self) -> None:
        def noisy(root: Path, allowlist: Sequence[str]) -> None:
            fake_compile(root, allowlist)
            (root / "packages" / f"zz_not_allowlisted{self.suffix()}").write_bytes(b"x")

        with self.assertRaisesRegex(RuntimeError, "unexpected compiled file"):
            build_mypyc.build(self.root, compile_step=noisy)

    def test_clean_and_build_leave_unrelated_compiled_files_alone(self) -> None:
        unrelated = self.root / f"unrelated{self.suffix()}"
        unrelated.write_bytes(b"not ours")
        self.assertEqual(build_mypyc.clean(self.root), [])
        self.assertEqual(build_mypyc.unowned(self.root), [unrelated.name])
        with self.assertRaisesRegex(RuntimeError, "not allowlist outputs"):
            build_mypyc.build(self.root, compile_step=fake_compile)
        self.assertTrue(unrelated.exists())

    def test_ownership_is_exact_not_a_suffix_match(self) -> None:
        suffix = self.suffix()
        directory = os.path.dirname(FIRST)
        stem = FIRST[: -len(".py")]
        single = (FIRST,)
        multi = (FIRST, OTHER_MODULE)
        for artifact in (stem + suffix, stem + "__mypyc" + suffix, stem + ".abi3.so", stem + ".so"):
            self.assertTrue(accel_guard.artifact_owned(artifact, single), artifact)
        for artifact in (
            f"demo__mypyc{suffix}", "demo__mypyc.so", f"{stem}.demo.so", f"{directory}/other{suffix}",
            f"{stem}.notes", f"d256f8eff5da9c206936__mypyc{suffix}", f"{stem}.cpu.so",
            f"{stem}.abi3.backup.so", f"{stem}.cpython-x-darwin.so", f"{stem}.cpython-314.so",
            f"{stem}.cpython-314-dar.win.so", f"{stem}.cp313.so",
        ):
            self.assertFalse(accel_guard.artifact_owned(artifact, single), artifact)
        for artifact in (f"{stem}.cpython-313-x86_64-linux-gnu.so", f"{stem}.cp313-win_amd64.pyd"):
            self.assertTrue(accel_guard.artifact_owned(artifact, single), artifact)
        self.assertTrue(accel_guard.artifact_owned(f"d256f8eff5da9c206936__mypyc{suffix}", multi))
        self.assertTrue(accel_guard.artifact_owned(stem + suffix, multi))
        self.assertFalse(accel_guard.artifact_owned(stem + "__mypyc" + suffix, multi))
        self.assertFalse(accel_guard.artifact_owned(f"demo__mypyc{suffix}", multi))

    def test_a_symlink_alias_is_checked_whatever_the_walk_order(self) -> None:
        self.build()
        directory = self.root / os.path.dirname(FIRST)
        (self.root / "packages" / "alias").symlink_to(directory, target_is_directory=True)
        (directory / f"native{self.suffix()}").write_bytes(b"x")
        message = self.refused()
        self.assertIn("packages/alias/native", message)
        self.assertIn(f"{os.path.dirname(FIRST)}/native", message)

    def test_a_symlinked_directory_is_walked(self) -> None:
        self.build()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / f"native{self.suffix()}").write_bytes(b"x")
        (self.root / "packages" / "linked").symlink_to(elsewhere, target_is_directory=True)
        (self.root / "packages" / "loop").symlink_to(self.root / "packages", target_is_directory=True)
        message = self.refused()
        self.assertIn("packages/linked/native", message)
        self.assertIn("belongs to no allowlisted module", message)

    def test_a_hand_run_mypyc_build_directory_triggers_the_full_walk(self) -> None:
        stray = self.root / "packages" / f"zz_not_allowlisted{self.suffix()}"
        stray.write_bytes(b"x")
        self.check()  # outside the allowlisted directories and no build tree: not looked for
        (self.root / "build").mkdir()
        self.assertIn("no manifest", self.refused())

    def test_a_multi_module_runtime_at_the_root_is_an_allowed_output(self) -> None:
        # A group of two or more modules keeps one shared runtime at the root.
        guard_copy = self.root / "packages" / "accel_guard.py"
        guard_copy.write_text(
            guard_copy.read_text("utf-8") + f'\nALLOWLIST = (*ALLOWLIST, "{OTHER_MODULE}")\n',
            encoding="utf-8",
        )
        group = (*ALLOW, OTHER_MODULE)

        def grouped(root: Path, allowlist: Sequence[str]) -> None:
            self.assertEqual(tuple(allowlist), group)
            fake_compile(root, allowlist, group="d256f8eff5da9c206936")

        build_mypyc.build(self.root, compile_step=grouped)
        self.check("require", allowlist=group)


class UnrecordedBuildTests(TreeCase):
    def test_compiled_files_with_no_manifest_are_refused_in_every_mode_but_off_says_so(self) -> None:
        fake_compile(self.root, ALLOW)
        self.assertIn("no manifest", self.refused())
        self.assertIn("no manifest", self.refused("require"))
        self.assertIn("compiled files are present", self.refused("off"))

    def test_a_shared_runtime_at_the_repository_root_is_seen(self) -> None:
        suffix = accel_guard.running_interpreter()[1]
        (self.root / f"abc123__mypyc{suffix}").write_bytes(b"runtime")
        self.assertIn("no manifest", self.refused())


class CleanAndBuildTests(TreeCase):
    def test_clean_removes_everything_it_built_and_is_idempotent(self) -> None:
        self.build()
        removed = build_mypyc.clean(self.root)
        self.assertIn("generated/mypyc/", removed)
        self.assertEqual(len(removed), len(ALLOW) + 2)
        self.assertEqual(accel_guard.compiled_files(str(self.root), ALLOW, full=True), [])
        self.assertFalse((self.root / "generated" / "mypyc").exists())
        self.assertEqual(build_mypyc.clean(self.root), [])
        self.check("off")

    def test_clean_leaves_vendored_trees_and_bytecode_alone(self) -> None:
        for name in ("node_modules", "__pycache__"):
            vendored = self.root / "packages" / name
            vendored.mkdir()
            (vendored / "native.so").write_bytes(b"x")
        self.assertEqual(build_mypyc.clean(self.root), [])
        self.assertTrue((self.root / "packages" / "node_modules" / "native.so").exists())

    def test_a_failed_build_leaves_nothing_behind(self) -> None:
        def broken(root: Path, allowlist: Sequence[str]) -> None:
            fake_compile(root, allowlist)
            raise RuntimeError("compiler exploded")

        with self.assertRaisesRegex(RuntimeError, "compiler exploded"):
            build_mypyc.build(self.root, compile_step=broken)
        self.assertEqual(accel_guard.compiled_files(str(self.root), ALLOW, full=True), [])
        self.assertFalse((self.root / "generated" / "mypyc").exists())
        self.check("off")

    def test_a_build_that_misses_a_module_is_refused(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no compiled file"):
            build_mypyc.build(self.root, compile_step=lambda root, allowlist: None)

    def test_a_rebuild_replaces_a_stale_build(self) -> None:
        self.build()
        self.edit(FIRST)
        self.refused()
        self.build()
        self.check("require")


class FinderTests(unittest.TestCase):
    def spec(self, loader: object) -> ModuleSpec:
        return ModuleSpec("packages.derivation.shapes", loader)  # type: ignore[arg-type]

    def finder(self, want_compiled: bool) -> accel_guard._AccelFinder:
        return accel_guard._AccelFinder(frozenset({"packages.derivation.shapes"}), want_compiled)

    def find(self, finder: accel_guard._AccelFinder, name: str, loader: object | None) -> object:
        spec = None if loader is None else self.spec(loader)
        with mock.patch("importlib.machinery.PathFinder.find_spec", return_value=spec):
            return finder.find_spec(name, None)

    def test_require_accepts_only_a_compiled_load(self) -> None:
        compiled = ExtensionFileLoader("packages.derivation.shapes", "x.so")
        pure = SourceFileLoader("packages.derivation.shapes", "x.py")
        finder = self.finder(want_compiled=True)
        self.assertIsNotNone(self.find(finder, "packages.derivation.shapes", compiled))
        with self.assertRaisesRegex(accel_guard.AccelGuardError, "as pure Python"):
            self.find(finder, "packages.derivation.shapes", pure)

    def test_off_accepts_only_a_pure_load(self) -> None:
        compiled = ExtensionFileLoader("packages.derivation.shapes", "x.so")
        pure = SourceFileLoader("packages.derivation.shapes", "x.py")
        finder = self.finder(want_compiled=False)
        self.assertIsNotNone(self.find(finder, "packages.derivation.shapes", pure))
        with self.assertRaisesRegex(accel_guard.AccelGuardError, "from a compiled file"):
            self.find(finder, "packages.derivation.shapes", compiled)

    def test_other_modules_and_missing_modules_pass_through(self) -> None:
        finder = self.finder(want_compiled=True)
        self.assertIsNone(self.find(finder, "packages.kernel.facts", None))
        self.assertIsNone(self.find(finder, "packages.derivation.shapes", None))

    def test_the_guard_installs_one_finder_for_off_and_require_only(self) -> None:
        def installed() -> list[accel_guard._AccelFinder]:
            return [f for f in sys.meta_path if isinstance(f, accel_guard._AccelFinder)]

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        make_tree(root)
        original = list(sys.meta_path)
        self.addCleanup(lambda: sys.meta_path.__setitem__(slice(None), original))
        before = installed()
        accel_guard.check(str(root), environ={accel_guard.ENV_VAR: "auto"})
        self.assertEqual(installed(), before)
        for _ in range(2):
            accel_guard.check(str(root), environ={accel_guard.ENV_VAR: "off"})
            self.assertEqual(len(installed()), 1)
        self.assertFalse(installed()[0].want_compiled)


class NamingTests(unittest.TestCase):
    def test_module_names(self) -> None:
        self.assertEqual(accel_guard.module_name("packages/derivation/shapes.py"), "packages.derivation.shapes")
        self.assertEqual(accel_guard.module_name("packages/kernel/__init__.py"), "packages.kernel")

    def test_the_allowlist_names_real_modules_under_packages(self) -> None:
        for relpath in ALLOW:
            self.assertTrue(relpath.startswith("packages/") and relpath.endswith(".py"), relpath)
            self.assertTrue((REPO / relpath).is_file(), relpath)

    def test_the_repository_itself_is_in_a_loadable_state(self) -> None:
        accel_guard.check(install_finder=False, environ={})
