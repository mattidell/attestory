"""The native lab's freshness guard and ``ATTESTORY_NATIVE`` switch.

Most tests run everywhere, on synthetic crate trees and fake modules: the
build-input hash, the stale-build refusal (including a changed ``Cargo.toml``
or ``build.rs``), the switch values and side-by-side checking. ``BuiltModule``
runs only where ``lab/native`` is built into the interpreter
(``lab/native/README.md``) and checks the real module against the checkout.
``native-lab.yml`` sets ``NATIVE_LAB_EXPECT_BUILT=1`` so a missing build fails
there instead of skipping.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast

from packages.kernel import native

REPO = Path(__file__).resolve().parents[1]
BUILT = importlib.util.find_spec(native.MODULE_NAME) is not None
EXPECT_BUILT = os.environ.get("NATIVE_LAB_EXPECT_BUILT") == "1"

SYNTHETIC_CRATE = {
    "Cargo.toml": "[package]\nname = 'demo'\n",
    "Cargo.lock": "# demo lock\n",
    "build.rs": "fn main() {}\n",
    "pyproject.toml": "[project]\nname = 'demo'\n",
    "src/lib.rs": "// demo lib\n",
    "src/canonical.rs": "// demo canonical\n",
}
# Pins the hashing scheme. build.rs computes the same scheme; BuiltModule
# checks the two agree on the real crate.
SYNTHETIC_HASH = "3a3aa09f513429c7937f1657846925e03e511fd10e1b445d653830c052e1cd72"


def fake_module(hash_: str, experiments: tuple[str, ...] = ()) -> ModuleType:
    return cast(ModuleType, SimpleNamespace(BUILD_HASH=hash_, EXPERIMENTS=experiments))


def subprocess_env(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != native.ENV_VAR}
    env.update(overrides)
    return env


class DemoError(Exception):
    """An error whose state lives in an attribute, not in ``args``."""

    def __init__(self, message: str, count: int) -> None:
        super().__init__(message)
        self.count = count


class DemoAllEqual(type):
    """A metaclass whose classes all compare equal, so only identity tells them apart."""

    def __eq__(cls, other: object) -> bool:
        return True

    __hash__ = type.__hash__


class DemoEqualA(Exception, metaclass=DemoAllEqual):
    pass


class DemoEqualB(Exception, metaclass=DemoAllEqual):
    pass


class CrateCase(unittest.TestCase):
    def setUp(self) -> None:
        self.crate = Path(tempfile.mkdtemp(prefix="demo-native-crate-"))
        self.addCleanup(shutil.rmtree, self.crate)
        for relpath, text in SYNTHETIC_CRATE.items():
            self.write(relpath, text)

    def write(self, relpath: str, text: str) -> None:
        path = self.crate / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def hash(self) -> str:
        return native.build_inputs_hash(self.crate)


class BuildInputsHash(CrateCase):
    def test_known_answer(self) -> None:
        self.assertEqual(self.hash(), SYNTHETIC_HASH)

    def test_inputs_are_the_fixed_files_and_everything_under_src_in_byte_order(self) -> None:
        self.write("src/nested/deep.rs", "// demo\n")
        self.write("src/Upper.rs", "// demo\n")
        self.assertEqual(
            native.build_inputs(self.crate),
            [
                "Cargo.lock",
                "Cargo.toml",
                "build.rs",
                "pyproject.toml",
                "src/Upper.rs",
                "src/canonical.rs",
                "src/lib.rs",
                "src/nested/deep.rs",
            ],
        )

    def test_every_build_input_changes_the_hash(self) -> None:
        for relpath in SYNTHETIC_CRATE:
            with self.subTest(relpath=relpath):
                before = self.hash()
                self.write(relpath, SYNTHETIC_CRATE[relpath] + "// edited\n")
                self.assertNotEqual(self.hash(), before)
                self.write(relpath, SYNTHETIC_CRATE[relpath])
                self.assertEqual(self.hash(), before)

    def test_adding_or_renaming_a_source_file_changes_the_hash(self) -> None:
        before = self.hash()
        self.write("src/nested/vm.rs", "")
        added = self.hash()
        self.assertNotEqual(added, before)
        (self.crate / "src/nested/vm.rs").rename(self.crate / "src/nested/vn.rs")
        self.assertNotEqual(self.hash(), added)

    def test_moving_bytes_between_files_changes_the_hash(self) -> None:
        before = self.hash()
        self.write("src/lib.rs", SYNTHETIC_CRATE["src/lib.rs"] + "x")
        self.write("src/canonical.rs", SYNTHETIC_CRATE["src/canonical.rs"][:-1])
        self.assertNotEqual(self.hash(), before)

    def test_files_outside_the_inputs_do_not_change_the_hash(self) -> None:
        before = self.hash()
        self.write("README.md", "# demo\n")
        self.write("target/release/libdemo.dylib", "binary")
        self.assertEqual(self.hash(), before)

    def test_a_name_that_is_not_utf8_is_refused(self) -> None:
        # build.rs refuses such a name, so the guard must too, and as its own error.
        try:
            os.mkdir(os.path.join(os.fsencode(self.crate / "src"), b"demo-\xff"))
        except OSError:
            self.skipTest("this filesystem refuses names that are not UTF-8")
        with self.assertRaisesRegex(native.NativeGuardError, "not UTF-8"):
            self.hash()

    def test_a_missing_input_is_refused(self) -> None:
        (self.crate / "Cargo.lock").unlink()
        with self.assertRaisesRegex(native.NativeGuardError, "build inputs"):
            self.hash()


class Load(CrateCase):
    def load(self, module: object) -> ModuleType:
        return native.load(importer=lambda _name: cast(ModuleType, module), crate=self.crate)

    def test_a_fresh_build_loads(self) -> None:
        module = fake_module(self.hash())
        self.assertIs(self.load(module), module)

    def test_a_stale_build_is_refused(self) -> None:
        for relpath in ("Cargo.toml", "build.rs", "Cargo.lock", "pyproject.toml", "src/lib.rs"):
            with self.subTest(relpath=relpath):
                module = fake_module(self.hash())
                self.write(relpath, SYNTHETIC_CRATE[relpath] + "// edited after the build\n")
                with self.assertRaisesRegex(native.NativeGuardError, "stale.*Rebuild"):
                    self.load(module)
                self.write(relpath, SYNTHETIC_CRATE[relpath])

    def test_a_new_source_file_after_the_build_is_refused(self) -> None:
        module = fake_module(self.hash())
        self.write("src/vm.rs", "// demo\n")
        with self.assertRaisesRegex(native.NativeGuardError, "stale"):
            self.load(module)

    def test_a_module_without_a_hash_is_refused(self) -> None:
        with self.assertRaisesRegex(native.NativeGuardError, "no BUILD_HASH"):
            self.load(SimpleNamespace(EXPERIMENTS=()))

    def test_unknown_registered_experiments_are_refused(self) -> None:
        for registered in (("canonical", "demo-extra"), ["canonical"], None):
            with self.subTest(registered=registered):
                module = SimpleNamespace(BUILD_HASH=self.hash(), EXPERIMENTS=registered)
                with self.assertRaisesRegex(native.NativeGuardError, "unknown experiments"):
                    self.load(module)

    def test_a_missing_build_is_refused(self) -> None:
        def importer(name: str) -> ModuleType:
            raise ModuleNotFoundError(name)

        with self.assertRaisesRegex(native.NativeGuardError, "not built here"):
            native.load(importer=importer, crate=self.crate)


class Switch(unittest.TestCase):
    def test_off_values(self) -> None:
        for value in (None, "", "0", "off"):
            with self.subTest(value=value):
                self.assertEqual(native.parse_switch(value), (dict.fromkeys(native.EXPERIMENTS, "off"), None))

    def test_all_experiments(self) -> None:
        self.assertEqual(native.parse_switch("1"), (dict.fromkeys(native.EXPERIMENTS, "native"), None))
        self.assertEqual(native.parse_switch("check"), (dict.fromkeys(native.EXPERIMENTS, "check"), None))

    def test_one_value_per_experiment(self) -> None:
        for name in native.EXPERIMENTS:
            for value, mode in ((name, "native"), (f"{name}-check", "check")):
                with self.subTest(value=value):
                    modes, named = native.parse_switch(value)
                    self.assertEqual(named, name)
                    self.assertEqual(modes[name], mode)
                    self.assertEqual({m for n, m in modes.items() if n != name}, {"off"})

    def test_unknown_values_are_refused(self) -> None:
        for value in (
            "yes",
            "true",
            "CHECK",
            "canonical,vm",
            "canonical-native",
            "canonical-",
            "vm-",
            "canonical-check-",
            " canonical",
            "demo",
            "check-canonical",
            "-check",
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(native.NativeGuardError, "not a known value"):
                    native.parse_switch(value)

    def test_switch_values_lists_every_on_value(self) -> None:
        for value in native.switch_values():
            self.assertNotEqual(set(native.parse_switch(value)[0].values()), {"off"})


class Dispatch(unittest.TestCase):
    def setUp(self) -> None:
        self.loads = 0
        self.module = fake_module("unused", ("canonical",))

    def loader(self) -> ModuleType:
        self.loads += 1
        return self.module

    def run_dispatch(
        self,
        value: str | None,
        pure: Callable[[], Any],
        native_call: Callable[[ModuleType], Any],
        name: str = "canonical",
    ) -> Any:
        environ = {} if value is None else {native.ENV_VAR: value}
        return native.dispatch(name, "demo.py:1", pure, native_call, environ=environ, loader=self.loader)

    def refuse(self, _module: ModuleType) -> Any:
        raise AssertionError("native must not run")

    def test_unset_runs_pure_and_never_loads(self) -> None:
        for value in (None, "", "0", "off"):
            with self.subTest(value=value):
                self.assertEqual(self.run_dispatch(value, lambda: "pure", self.refuse), "pure")
        self.assertEqual(self.loads, 0)

    def test_another_experiments_value_leaves_this_one_off(self) -> None:
        self.assertEqual(self.run_dispatch("vm", lambda: "pure", self.refuse), "pure")
        self.assertEqual(self.loads, 0)

    def test_native_runs_native(self) -> None:
        for value in ("1", "canonical"):
            with self.subTest(value=value):
                self.assertEqual(self.run_dispatch(value, lambda: "pure", lambda module: "native"), "native")

    def test_a_stale_build_refuses_to_load_under_1(self) -> None:
        crate = Path(tempfile.mkdtemp(prefix="demo-native-crate-"))
        self.addCleanup(shutil.rmtree, crate)
        for relpath, text in SYNTHETIC_CRATE.items():
            (crate / relpath).parent.mkdir(parents=True, exist_ok=True)
            (crate / relpath).write_text(text, encoding="utf-8")
        built = fake_module(native.build_inputs_hash(crate), ("canonical",))
        (crate / "Cargo.toml").write_text("[package]\nname = 'demo-edited'\n", encoding="utf-8")

        def loader() -> ModuleType:
            return native.load(importer=lambda _name: built, crate=crate)

        with self.assertRaisesRegex(native.NativeGuardError, "stale"):
            native.dispatch(
                "canonical", "demo.py:1", lambda: "pure", self.refuse, environ={native.ENV_VAR: "1"}, loader=loader
            )

    def test_an_unregistered_experiment_runs_pure_under_1_or_check(self) -> None:
        self.module = fake_module("unused", ())
        for value in ("1", "check"):
            with self.subTest(value=value):
                self.assertEqual(self.run_dispatch(value, lambda: "pure", self.refuse), "pure")

    def test_naming_an_unregistered_experiment_is_refused(self) -> None:
        self.module = fake_module("unused", ())
        for value in ("canonical", "canonical-check"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(native.NativeGuardError, "does not register"):
                    self.run_dispatch(value, lambda: "pure", self.refuse)

    def test_an_unknown_experiment_name_is_refused(self) -> None:
        with self.assertRaisesRegex(native.NativeGuardError, "unknown native experiment"):
            self.run_dispatch(None, lambda: "pure", self.refuse, name="demo")

    def test_check_returns_the_pure_outcome_when_both_agree(self) -> None:
        value = {"b": [1, 2.5, None, True], "a": ("x", float("nan"))}
        same = {"b": [1, 2.5, None, True], "a": ("x", float("nan"))}
        for switch in ("check", "canonical-check"):
            with self.subTest(switch=switch):
                self.assertIs(self.run_dispatch(switch, lambda: value, lambda module: same), value)

    def test_check_re_raises_the_pure_error_when_both_raise_the_same(self) -> None:
        def pure() -> Any:
            raise TypeError("demo", 1)

        def native_call(module: ModuleType) -> Any:
            raise TypeError("demo", 1)

        with self.assertRaises(TypeError) as raised:
            self.run_dispatch("check", pure, native_call)
        self.assertEqual(raised.exception.args, ("demo", 1))

    def test_check_treats_equal_errors_with_nan_arguments_as_the_same(self) -> None:
        def raise_nan(*_args: object) -> Any:
            raise ValueError(float("nan"))

        with self.assertRaises(ValueError):
            self.run_dispatch("check", raise_nan, raise_nan)

    def test_check_accepts_equal_sets_in_any_order(self) -> None:
        self.assertEqual(self.run_dispatch("check", lambda: {1, "a"}, lambda module: {"a", 1}), {1, "a"})

    def test_a_parity_failure_names_types_and_position_never_values(self) -> None:
        huge = 10**5000
        cases: list[tuple[Callable[[], Any], Callable[[ModuleType], Any], str]] = [
            (lambda: {"demo-key": ["demo-secret-a"]}, lambda module: {"demo-key": ["demo-secret-b"]}, "<value 0>[0]"),
            (lambda: [huge], lambda module: [huge + 1], "[0]: int values differ"),
            (lambda: [1, 2], lambda module: [1], "length 2 against 1"),
        ]
        for pure, native_call, where in cases:
            with self.subTest(where=where):
                with self.assertRaises(native.NativeParityError) as raised:
                    self.run_dispatch("check", pure, native_call)
                message = str(raised.exception)
                self.assertIn(where, message)
                self.assertNotIn("demo-secret", message)
                self.assertNotIn("demo-key", message)
                self.assertLess(len(message), 300)

    def test_check_raises_on_a_difference_with_its_location(self) -> None:
        def raises(error: Exception) -> Callable[..., Any]:
            def call(*_args: object) -> Any:
                raise error

            return call

        differing: list[tuple[str, Callable[[], Any], Callable[[ModuleType], Any]]] = [
            ("value", lambda: b"a", lambda module: b"b"),
            ("int against float", lambda: 1, lambda module: 1.0),
            ("int against bool", lambda: 1, lambda module: True),
            ("list against tuple", lambda: [1], lambda module: (1,)),
            ("str subclass", lambda: "a", lambda module: type("DemoStr", (str,), {})("a")),
            ("nested type", lambda: {"a": [1]}, lambda module: {"a": [1.0]}),
            ("key order", lambda: {"a": 1, "b": 2}, lambda module: {"b": 2, "a": 1}),
            ("key type", lambda: {1: "a"}, lambda module: {True: "a"}),
            ("nan against number", lambda: float("nan"), lambda module: 0.0),
            ("value against error", lambda: "a", raises(ValueError("demo"))),
            ("error against value", raises(ValueError("demo")), lambda module: "a"),
            ("error type", raises(ValueError("demo")), raises(TypeError("demo"))),
            ("error message", raises(ValueError("demo")), raises(ValueError("other"))),
            ("error argument type", raises(ValueError(1)), raises(ValueError(True))),
            ("error attribute", raises(DemoError("demo", 1)), raises(DemoError("demo", 2))),
            ("error type under an all-equal metaclass", raises(DemoEqualA("demo")), raises(DemoEqualB("demo"))),
            ("signed zero", lambda: 0.0, lambda module: -0.0),
            ("nested signed zero", lambda: [0.0], lambda module: [-0.0]),
            ("set member type", lambda: {1}, lambda module: {True}),
            ("set members", lambda: {1, 2}, lambda module: {1, 3}),
            ("set against frozenset", lambda: {1}, lambda module: frozenset({1})),
        ]
        for label, pure, native_call in differing:
            with self.subTest(label=label):
                with self.assertRaisesRegex(native.NativeParityError, r"'canonical' differs from pure at demo\.py:1"):
                    self.run_dispatch("check", pure, native_call)


class UnsetChangesNothing(unittest.TestCase):
    def test_importing_the_seam_never_imports_the_extension(self) -> None:
        code = (
            "import sys\n"
            "from packages.kernel import native\n"
            "assert native.experiment('canonical') == ('off', None)\n"
            "assert native.dispatch('vm', 'demo', lambda: 1, lambda m: 2) == 1\n"
            f"assert {native.MODULE_NAME!r} not in sys.modules\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=REPO, env=subprocess_env(), capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipIf(BUILT or EXPECT_BUILT, "the native module is built here")
class NotBuilt(unittest.TestCase):
    def test_turning_the_switch_on_without_a_build_fails_loudly(self) -> None:
        code = "from packages.kernel import native\nnative.dispatch('canonical', 'demo', lambda: 1, lambda m: 2)\n"
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=REPO,
            env=subprocess_env(**{native.ENV_VAR: "1"}),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NativeGuardError", result.stderr)
        self.assertIn("not built here", result.stderr)


@unittest.skipUnless(BUILT or EXPECT_BUILT, "the native module is not built here (lab/native/README.md)")
class BuiltModule(unittest.TestCase):
    def test_the_build_matches_the_checkout(self) -> None:
        module = native.load()
        self.assertEqual(module.BUILD_HASH, native.build_inputs_hash(native.CRATE_DIR))
        self.assertTrue(set(module.EXPERIMENTS) <= set(native.EXPERIMENTS))

    def test_the_trivial_export_runs(self) -> None:
        self.assertEqual(native.load().ping(), "pong")

    def test_an_edited_copy_of_the_crate_refuses_the_real_build(self) -> None:
        for relpath in ("Cargo.toml", "build.rs", "src/lib.rs"):
            with self.subTest(relpath=relpath):
                copy = Path(tempfile.mkdtemp(prefix="demo-native-crate-"))
                self.addCleanup(shutil.rmtree, copy)
                for input_path in native.build_inputs(native.CRATE_DIR):
                    (copy / input_path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(native.CRATE_DIR / input_path, copy / input_path)
                self.assertIsNotNone(native.load(crate=copy))
                with (copy / relpath).open("a", encoding="utf-8") as handle:
                    handle.write("\n// edited after the build\n")
                with self.assertRaisesRegex(native.NativeGuardError, "stale"):
                    native.load(crate=copy)

    def test_a_fresh_process_loads_under_1(self) -> None:
        code = (
            "from packages.kernel import native\n"
            "mode, module = native.experiment('canonical')\n"
            "assert native.load().ping() == 'pong'\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=REPO,
            env=subprocess_env(**{native.ENV_VAR: "1"}),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
