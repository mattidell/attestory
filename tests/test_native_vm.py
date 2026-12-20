"""Parity for the ``vm`` native experiment (Stage 7C-3).

The Rust VM (``lab/native/src/vm.rs``) runs 7C-2's bytecode for each rule it
can compile, and the Python VM runs the rest. Against the tree walker it must
return the same value and type, leave the same ``AccessLog`` and raise the
same ``EvalBlocked``. The seeded generator is the one
``tests/derivation/test_bytecode_vm.py`` uses for the Python VM.

The native tests run where the module is built and are skipped otherwise
(``native-lab.yml`` sets ``NATIVE_LAB_EXPECT_BUILT=1`` so a missing build
fails); the opcode-table and switch tests run everywhere.
"""

from __future__ import annotations

import importlib.util
import os
import random
import re
import weakref
from decimal import Decimal, Inexact, InvalidOperation, Rounded, localcontext
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.evaluation import vm
from packages.derivation.evaluation.core import tree_evaluate
from packages.derivation.evaluation.environment import AccessLog
from packages.derivation.evaluation_switch import eval_mode
from packages.derivation.rule_ast import bytecode as bc
from packages.derivation.rule_ast.nodes import (
    AddExpr,
    AnyExpr,
    CategoricalCompareExpr,
    CategoryLiteralExpr,
    CompareExpr,
    ConditionalDependencySetExpr,
    DivideExpr,
    MaxExpr,
    ParameterExpr,
    RefExpr,
    RoundExpr,
    SubtractExpr,
)
from packages.kernel import native
from tests.derivation.test_bytecode_vm import ANSWER, _content_expressions, _env, _expr, _outcome, _wrap

REPO = Path(__file__).resolve().parents[1]
BUILT = importlib.util.find_spec(native.MODULE_NAME) is not None
EXPECT_BUILT = os.environ.get("NATIVE_LAB_EXPECT_BUILT") == "1"
needs_build = pytest.mark.skipif(
    not (BUILT or EXPECT_BUILT), reason="the native module is not built here (lab/native/README.md)",
)


def _rust_opcodes() -> dict[str, int]:
    source = (REPO / "lab/native/src/vm.rs").read_text("utf-8")
    return {name: int(number) for name, number in re.findall(r"^const ([A-Z_]+): i64 = (\d+);$", source, re.M)}


def test_rust_opcodes_match_the_bytecode_module() -> None:
    opcodes = _rust_opcodes()
    assert len(opcodes) == 29
    for name, number in opcodes.items():
        assert getattr(bc, name) == number, name
    # Every leaf runs through its shared handler, in opcode order.
    assert (opcodes["PARAMETER"], opcodes["BLOCK"]) == (bc.FIRST_LEAF, len(bc.OPCODE_NAMES) - 1)
    assert len(vm._LEAF_HANDLERS) == opcodes["BLOCK"] - opcodes["PARAMETER"] + 1


def test_switch_values() -> None:
    assert eval_mode({"ATTESTORY_EVAL": "native"}) == "native"
    assert eval_mode({"ATTESTORY_EVAL": "native-check"}) == "native-check"
    for value, mode in (("1", "native"), ("vm", "native"), ("check", "native-check"), ("vm-check", "native-check")):
        assert eval_mode({"ATTESTORY_NATIVE": value}) == mode
        assert eval_mode({"ATTESTORY_NATIVE": value, "ATTESTORY_EVAL": mode}) == mode
    assert eval_mode({"ATTESTORY_NATIVE": "canonical"}) == "tree"
    assert eval_mode({"ATTESTORY_NATIVE": "canonical", "ATTESTORY_EVAL": "native"}) == "native"
    assert eval_mode({"ATTESTORY_NATIVE": "off", "ATTESTORY_EVAL": "bytecode"}) == "bytecode"
    for environ in (
        {"ATTESTORY_NATIVE": "1", "ATTESTORY_EVAL": "tree"},
        {"ATTESTORY_NATIVE": "vm", "ATTESTORY_EVAL": "native-check"},
        {"ATTESTORY_NATIVE": "check", "ATTESTORY_EVAL": "bytecode"},
        {"ATTESTORY_EVAL": "rust"},
    ):
        with pytest.raises(ValueError):
            eval_mode(environ)


@pytest.mark.skipif(BUILT or EXPECT_BUILT, reason="the native module is built here")
def test_native_mode_refuses_to_start_without_a_build() -> None:
    for mode in ("native", "native-check"):
        with pytest.raises(native.NativeGuardError):
            vm.selected_evaluate(mode)


# -- native parity -------------------------------------------------------------


@needs_build
def test_the_build_exports_the_same_opcodes() -> None:
    assert dict(vm._load_native().VM_OPCODES) == _rust_opcodes()
    assert vm.selected_evaluate("native") is vm.native_evaluate
    assert vm.selected_evaluate("native-check") is vm.native_check_evaluate


@needs_build
def test_a_program_compiles_exactly_when_every_instruction_is_native() -> None:
    supported = set(_rust_opcodes().values()) | set(range(bc.FIRST_LEAF, len(bc.OPCODE_NAMES)))
    module = vm._load_native()
    compiled = 0
    for node in _content_expressions():
        program = bc.compile_expr(node)
        native_program = module.vm_compile(program)
        assert (native_program is not None) == all(op in supported for op, _a, _b in program)
        if native_program is not None:
            compiled += 1
            assert native_program.has_any == any(op == bc.ANY_RECORDING for op, _a, _b in program)
    assert compiled > 1000


@needs_build
def test_every_content_expression_matches_the_walker() -> None:
    env = _env()
    vm.reset_native_coverage()
    for node in _content_expressions():
        tree_log, native_log = AccessLog(), AccessLog()
        tree = _outcome(lambda: tree_evaluate(node, env, tree_log))
        alone = _outcome(lambda: vm.native_evaluate(node, env, native_log))
        assert vm.first_difference(_wrap(tree), _wrap(alone)) is None
        assert vm.first_difference(vm._snapshot(tree_log), vm._snapshot(native_log)) is None
    assert vm.native_coverage().native > 1000


@needs_build
def test_malformed_programs_do_not_compile() -> None:
    module = vm._load_native()
    one = (bc.CONST, 1, None)
    assert module.vm_compile((one,)) is not None
    for code in (
        (),
        ((bc.JUMP, 0, None),),
        (one, (bc.JUMP, 1, None)),
        (one, one),
        (one, (bc.JUMP, 5, None)),
        (one, (bc.ADD, 2, None)),
        (one, (bc.COMPARE, "eq", None)),
        (one, (bc.JUMP_IF_FALSE, 2, None)),
        ((bc.ROUND_MODE, None, None), one),
        (one, one, (bc.JUMP_IF_FALSE, 4, None), one, one),
    ):
        assert module.vm_compile(code) is None, code


@needs_build
def test_native_program_cache_misses_on_a_different_node() -> None:
    vm.clear_program_cache()
    node = AddExpr((RefExpr("demo.n1"), "2"))
    assert vm.native_program(node) is vm.native_program(node)
    equal = AddExpr((RefExpr("demo.n1"), "2"))
    assert vm.native_program(equal) is not vm.native_program(node)
    changed = AddExpr((RefExpr("demo.n1"), "3"))
    assert vm.native_evaluate(changed, _env(), AccessLog()) == Decimal("15.5")


@needs_build
@pytest.mark.parametrize("record_later", [False, True])
def test_seeded_expressions_match_the_walker(record_later: bool) -> None:
    rng = random.Random(7030 + record_later)
    env = _env(record_later_any_refs=record_later)
    vm.reset_native_coverage()
    for _ in range(1500):
        expr = _expr(rng, 4)
        prior = AccessLog(refs={"demo.prior"}, result_fact_type=("demo.prior", "v1"))
        tree_log, native_log, checked_log = (vm._copy_log(prior)[0] for _ in range(3))
        tree = _outcome(lambda: tree_evaluate(expr, env, tree_log))
        alone = _outcome(lambda: vm.native_evaluate(expr, env, native_log))
        assert vm.first_difference(_wrap(tree), _wrap(alone)) is None
        assert vm.first_difference(vm._snapshot(tree_log), vm._snapshot(native_log)) is None
        # Check mode raises on any difference; the caller gets the walker's run.
        checked = _outcome(lambda: vm.native_check_evaluate(expr, env, checked_log))
        assert vm.first_difference(_wrap(tree), _wrap(checked)) is None
        assert vm.first_difference(vm._snapshot(tree_log), vm._snapshot(checked_log)) is None
    ran, fell_back = vm.native_coverage()
    assert ran > 500 and fell_back > 0


_TARGETED: tuple[Any, ...] = (
    RefExpr("demo.absent"),
    RefExpr("demo.obj", "missing"),
    RefExpr("demo.badcat"),
    CategoricalCompareExpr(RefExpr("demo.cat"), CategoryLiteralExpr(ANSWER, "no"), "ne"),
    CategoricalCompareExpr(RefExpr("demo.cat"), RefExpr("demo.s"), "eq"),
    CompareExpr(RefExpr("demo.b"), 1, "eq"),
    CompareExpr(RefExpr("demo.s"), 1, "lt"),
    CompareExpr("NaN", 1, "eq"),
    CompareExpr("1.50", "1.5", "gte"),
    AddExpr((RefExpr("demo.n1"), 3, "0.25")),
    AddExpr(()),
    MaxExpr(()),
    MaxExpr((RefExpr("demo.n2"), "3.0", 1)),
    SubtractExpr("-0", "0"),
    ConditionalDependencySetExpr(True, (RefExpr("demo.gone"), RefExpr("demo.n1"), RefExpr("demo.absent"))),
    ConditionalDependencySetExpr(True, (RefExpr("demo.gone"), RefExpr("demo.badcat"))),
    ParameterExpr("demo.pk", "a", True),
    ParameterExpr("demo.pk", "b", True),
    ParameterExpr("demo.nope", "a", True),
    RoundExpr("2.5", "half_up"),
    RoundExpr("2.5", "bogus"),
    RoundExpr("2.5", "up"),
    AnyExpr((False, RefExpr("demo.cat"))),
)


@needs_build
@pytest.mark.parametrize("expr", _TARGETED, ids=lambda expr: type(expr).__name__)
def test_each_native_path_matches_the_walker(expr: Any) -> None:
    env = _env()
    assert vm.native_program(expr) is not None
    tree_log, native_log = AccessLog(), AccessLog()
    vm.reset_native_coverage()
    tree = _outcome(lambda: tree_evaluate(expr, env, tree_log))
    alone = _outcome(lambda: vm.native_evaluate(expr, env, native_log))
    assert vm.native_coverage() == vm.NativeCoverage(1, 0)
    assert vm.first_difference(_wrap(tree), _wrap(alone)) is None
    assert vm.first_difference(vm._snapshot(tree_log), vm._snapshot(native_log)) is None


class _Record(dict[str, Any]):
    pass


class _Items(list[Any]):
    def __len__(self) -> int:
        raise ValueError("no length")


class _Elusive:
    @property  # type: ignore[misc]
    def __class__(self) -> type:
        raise StopIteration


@needs_build
def test_objects_with_their_own_code_behave_as_in_python() -> None:
    record = _Record(amount=7, a="5")
    items = _Items(["1", "2"])
    elusive = _Elusive()
    env = _env(
        symbols={**_env().symbols, "demo.proxy": weakref.proxy(record), "demo.items": items, "demo.odd": elusive},
        parameters={**_env().parameters, "demo.px": {"id": "demo.px", "version": "v1", "values": weakref.proxy(record)}},
    )
    for expr in (
        RefExpr("demo.proxy", "amount"),
        ParameterExpr("demo.px", "a", True),
        AddExpr((RefExpr("demo.items"), 1)),
        AddExpr((1, RefExpr("demo.odd"))),
        MaxExpr((1, RefExpr("demo.odd"))),
    ):
        tree_log, native_log = AccessLog(), AccessLog()
        tree = _outcome(lambda: tree_evaluate(expr, env, tree_log))
        alone = _outcome(lambda: vm.native_evaluate(expr, env, native_log))
        assert vm.first_difference(_wrap(tree), _wrap(alone)) is None, expr
        assert vm.first_difference(vm._snapshot(tree_log), vm._snapshot(native_log)) is None, expr


@needs_build
def test_decimal_arithmetic_runs_under_the_callers_context() -> None:
    env = _env()
    expr = AddExpr(("12345.678", "0.0004", RefExpr("demo.n1")))
    with localcontext() as context:
        context.prec = 4
        assert vm.first_difference(vm.native_evaluate(expr, env, AccessLog()), tree_evaluate(expr, env, AccessLog())) is None
        assert vm.native_evaluate(expr, env, AccessLog()) == Decimal("1.236E+4")
        context.clear_flags()
        assert vm.native_check_evaluate(expr, env, AccessLog()) == Decimal("1.236E+4")
        assert context.flags[Inexact] and context.flags[Rounded]
    with pytest.raises(InvalidOperation):
        vm.native_evaluate(CompareExpr("NaN", 1, "lt"), env, AccessLog())


@needs_build
def test_rules_the_rust_vm_cannot_run_go_to_the_python_vm() -> None:
    env = _env()
    vm.reset_native_coverage()
    divide = DivideExpr(RefExpr("demo.n1"), 2, 2, "half_up")
    assert vm.native_program(divide) is None
    assert vm.native_evaluate(divide, env, AccessLog()) == tree_evaluate(divide, env, AccessLog())
    assert vm.native_evaluate("7", env, AccessLog()) == "7"
    read_log = AccessLog()
    assert vm.native_evaluate(AddExpr((RefExpr("demo.n2"),)), env, read_log, read=tree_evaluate) == Decimal(3)
    assert read_log.refs == {"demo.n2"}
    recording = AnyExpr((False, RefExpr("demo.b")))
    assert vm.native_program(recording).has_any
    assert vm.native_evaluate(recording, _env(record_later_any_refs=True), AccessLog()) is True
    assert vm.native_coverage() == vm.NativeCoverage(0, 3)
    assert vm.native_evaluate(recording, env, AccessLog()) is True
    assert vm.native_coverage() == vm.NativeCoverage(1, 3)


@needs_build
def test_native_check_reports_a_difference_without_its_value(monkeypatch: pytest.MonkeyPatch) -> None:
    class Wrong:
        has_any = False

        def run(self, env: Any, access: AccessLog) -> Any:
            return Decimal("999.25")

    monkeypatch.setattr(vm, "native_program", lambda node: Wrong())
    with pytest.raises(vm.EvalParityError) as caught:
        vm.native_check_evaluate(AddExpr((RefExpr("demo.n1"), 1)), _env(), AccessLog())
    assert "Decimal values differ" in str(caught.value)
    assert "999" not in str(caught.value)
