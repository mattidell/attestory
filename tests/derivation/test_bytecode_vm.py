"""The bytecode VM against the tree walker: op coverage, format, parity, check mode."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.evaluation import collection, vm
from packages.derivation.evaluation.collection import _IndeterminateOperand, _collect_decided
from packages.derivation.evaluation.core import evaluate, tree_evaluate
from packages.derivation.evaluation.environment import (
    BLOCK_ABSENT,
    AccessLog,
    Environment,
    EvalBlocked,
    categorical_domain_key,
)
from packages.derivation.evaluation_switch import eval_mode
from packages.derivation.rule_ast import NODE_TYPES, Node, parse_expr
from packages.derivation.rule_ast import bytecode as bc
from packages.derivation.rule_ast.nodes import (
    AddExpr,
    AllExpr,
    AnyExpr,
    BlockExpr,
    BoundSourcesExpr,
    BracketFoldExpr,
    CategoricalCompareExpr,
    CategoryLiteralExpr,
    ChooseExpr,
    CollectCategoricalAllEqualExpr,
    CollectExpr,
    CollectMembersExpr,
    CompareExpr,
    ConditionalDependencySetExpr,
    CountExpr,
    DateCompareExpr,
    DivideExpr,
    EnumeratePublishedExpr,
    ExactPin,
    LinkCountExpr,
    LinkCoverageExpr,
    MaxExpr,
    MultiplyExpr,
    NotExpr,
    ParameterExpr,
    RangeLookupExpr,
    RefExpr,
    RequireClosedExpr,
    RequirePairedExpr,
    RoundExpr,
    SharedKeyCountExpr,
    SubtractExpr,
)

ROOT = Path(__file__).resolve().parents[2]
ANSWER = ExactPin("demo.answer", "v1")


def _env(**overrides: Any) -> Environment:
    table = [
        {"lower": "0", "upper": "10", "value": "1", "rate": "0.1"},
        {"lower": "10", "upper": None, "value": "2", "rate": "0.25"},
    ]
    env = Environment(
        symbols={
            "demo.n1": "12.5", "demo.n2": 3, "demo.n0": "0", "demo.b": True, "demo.s": "abc",
            "demo.cat": "yes", "demo.badcat": "maybe", "demo.date": "2024-03-01",
            "demo.obj": {"amount": "7", "flag": "x"}, "demo.mode": "half_up",
        },
        sources={"demo.rows": ["1", "2.50"], "demo.cats": ["yes", "yes"], "demo.mixed": ["yes", "no"]},
        closed_sets=frozenset({"demo.rows.set", "demo.empty.set"}),
        parameters={
            "demo.p": {"id": "demo.p", "version": "v1", "values": "100"},
            "demo.pk": {"id": "demo.pk", "version": "v1", "values": {"a": "5", "yes": "9"}},
            "demo.table": {"id": "demo.table", "version": "v1", "values": {"single": table}},
        },
        canon={
            "round": {"spec": {"modes": ["half_up", "down"], "unit": "1"}},
            "range_lookup": {"spec": {"boundary": "lower_inclusive_upper_exclusive", "on_miss": "block"}},
            "bracket_fold": {"spec": {}},
        },
        symbol_fact_types={"demo.cat": "demo.answer", "demo.badcat": "demo.answer"},
        symbol_fact_versions={"demo.cat": "v1", "demo.badcat": "v1"},
        categorical_domains={categorical_domain_key("demo.answer", "v1"): ["yes", "no"]},
        fact_type_versions={"demo.answer": frozenset({"v1"})},
    )
    return replace(env, **overrides) if overrides else env


# -- op coverage and format ----------------------------------------------------


def test_every_op_is_listed_compiled_or_fallback() -> None:
    assert set(bc.OP_COVERAGE) == {node.op for node in NODE_TYPES}
    assert len(bc.OP_COVERAGE) == 32
    fallback = {op for op, how in bc.OP_COVERAGE.items() if how == "fallback"}
    assert fallback == {"collect_members", "enumerate_published", "collect_subject_results"}
    assert set(bc.OP_COVERAGE.values()) == {"compiled", "fallback"}


def test_row_sources_fall_back_and_fail_as_the_walker_does() -> None:
    node = EnumeratePublishedExpr(ANSWER)
    assert bc.compile_expr(node) == ((bc.FALLBACK, node, None),)
    with pytest.raises(KeyError):
        tree_evaluate(node, _env(), AccessLog())
    vm.reset_eval_coverage()
    with pytest.raises(KeyError):
        vm.vm_evaluate(node, _env(), AccessLog())
    assert vm.eval_coverage() == vm.EvalCoverage(0, 1)


def test_program_format_is_flat_and_jumps_forward() -> None:
    expr = ChooseExpr(
        CompareExpr(RefExpr("demo.n1"), "10", "gt"),
        AddExpr((RefExpr("demo.n2"), CollectExpr("demo.rows", "demo.rows.set"))),
        "0",
    )
    program = bc.compile_expr(expr)
    assert bc.disassemble(program) == [
        "  0 REF 'ref'",
        "  1 DECIMAL",
        "  2 CONST '10'",
        "  3 DECIMAL",
        "  4 COMPARE 'gt'",
        "  5 JUMP_IF_FALSE 10",
        "  6 REF 'ref'",
        "  7 COLLECT 'collect'",
        "  8 ADD 2",
        "  9 JUMP 11",
        " 10 CONST '0'",
    ]
    assert bc.disassemble(bc.compile_expr(expr, shallow=True))[:3] == [
        "  0 READ 'compare'", "  1 JUMP_IF_FALSE 4", "  2 READ 'add'",
    ]
    assert len(bc.OPCODE_NAMES) == bc.BLOCK + 1


def _content_expressions() -> list[Node]:
    from packages.derivation.rule_ast.nodes import EXPR_NODE_TYPES

    ops = {node.op for node in EXPR_NODE_TYPES}
    found: list[Node] = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if value.get("op") in ops:
                try:
                    node = parse_expr(value)
                except Exception:
                    node = None
                if isinstance(node, Node):
                    found.append(node)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    for path in sorted((ROOT / "packages/content").rglob("*.json")):
        visit(json.loads(path.read_text("utf-8")))
    return found


def test_every_content_expression_compiles_without_a_fallback() -> None:
    nodes = _content_expressions()
    assert len(nodes) > 1000
    for node in nodes:
        for shallow in (False, True):
            program = bc.compile_expr(node, shallow=shallow)
            assert all(op != bc.FALLBACK for op, _a, _b in program)
            for index, (op, a, b) in enumerate(program):
                assert 0 <= op < len(bc.OPCODE_NAMES)
                if op in (bc.JUMP, bc.JUMP_IF_FALSE, bc.ALL_TEST, bc.ANY_TEST, bc.CDS_TEST):
                    assert index < a <= len(program)
                if op == bc.ANY_RECORDING:
                    assert index < b <= len(program)


# -- parity --------------------------------------------------------------------

_SCALARS: tuple[Any, ...] = (
    "1", "2.5", "-0", 0, 3, True, False, None, "abc", "half_up", "down", "bogus",
    "2024-01-01", "single", "a", "yes", "1e2",
)
_CMPS = ("eq", "ne", "gt", "gte", "lt", "lte")


def _leaf(rng: random.Random) -> Any:
    choice = rng.randrange(16)
    if choice < 4:
        return rng.choice(_SCALARS)
    if choice < 8:
        name = rng.choice(("demo.n1", "demo.n2", "demo.n0", "demo.b", "demo.s", "demo.cat",
                           "demo.badcat", "demo.date", "demo.absent", "demo.mode", "demo.stop"))
        return RefExpr(name)
    return rng.choice((
        RefExpr("demo.obj", "amount"), RefExpr("demo.obj", "missing"), RefExpr("demo.n1", "amount"),
        CategoryLiteralExpr(ANSWER, rng.choice(("yes", "no", "maybe"))),
        CollectExpr("demo.rows", "demo.rows.set"), CollectExpr("demo.none", "demo.empty.set"),
        CollectExpr("demo.none", None), CountExpr("demo.rows", "demo.rows.set"),
        CountExpr("demo.rows", "demo.open.set"), RequireClosedExpr(rng.choice(("demo.rows.set", "demo.open.set"))),
        ParameterExpr("demo.p"), ParameterExpr("demo.missing"), BoundSourcesExpr("demo.bound"),
        BlockExpr(BLOCK_ABSENT, ("demo.declared",)), LinkCountExpr("demo.links"),
        SharedKeyCountExpr("demo.ft", "demo.key"), RequirePairedExpr("demo.key", "demo.w", ("demo.i",)),
        LinkCoverageExpr("demo.links", "demo.red", ExactPin("demo.empty", "v1")),
    ))


def _categorical(rng: random.Random, depth: int) -> Any:
    choice = rng.randrange(5)
    if choice == 0:
        return CategoryLiteralExpr(ANSWER, rng.choice(("yes", "no", "maybe")))
    if choice < 3:
        return RefExpr(rng.choice(("demo.cat", "demo.badcat", "demo.absent", "demo.n1")))
    if choice == 3:
        return RefExpr("demo.obj", "flag")
    return _expr(rng, depth)


def _expr(rng: random.Random, depth: int) -> Any:
    if depth <= 0 or rng.random() < 0.25:
        return _leaf(rng)
    d = depth - 1
    kind = rng.randrange(19)
    if kind == 0:
        return AddExpr(tuple(_expr(rng, d) for _ in range(rng.randrange(4))))
    if kind == 1:
        return MaxExpr(tuple(_expr(rng, d) for _ in range(rng.randrange(4))))
    if kind == 2:
        return SubtractExpr(_expr(rng, d), _expr(rng, d))
    if kind == 3:
        return MultiplyExpr(_expr(rng, d), _expr(rng, d))
    if kind == 4:
        return DivideExpr(_expr(rng, d), _expr(rng, d), rng.randrange(4), rng.choice(("half_up", "down", "bogus")))
    if kind == 5:
        return RoundExpr(_expr(rng, d), rng.choice(("half_up", "down", "bogus", RefExpr("demo.mode"))))
    if kind == 6:
        return CompareExpr(_expr(rng, d), _expr(rng, d), rng.choice(_CMPS))
    if kind == 7:
        return DateCompareExpr(_expr(rng, d), rng.choice(("2024-02-01", "bad")), rng.choice(_CMPS))
    if kind == 8:
        return CategoricalCompareExpr(_categorical(rng, d), _categorical(rng, d), rng.choice(("eq", "ne")))
    if kind == 9:
        return NotExpr(_expr(rng, d))
    if kind == 10:
        return AllExpr(tuple(_expr(rng, d) for _ in range(rng.randrange(4))))
    if kind == 11:
        return AnyExpr(tuple(_expr(rng, d) for _ in range(rng.randrange(4))))
    if kind == 12:
        return ChooseExpr(_expr(rng, d), _expr(rng, d), _expr(rng, d))
    if kind == 13:
        members = tuple(RefExpr(rng.choice(("demo.n1", "demo.absent", "demo.badcat", "demo.gone")))
                        for _ in range(rng.randrange(1, 4)))
        return ConditionalDependencySetExpr(_expr(rng, d), members)
    if kind == 14:
        return ParameterExpr("demo.pk", _expr(rng, d), True)
    if kind == 15:
        return RangeLookupExpr("demo.table", rng.choice(("single", RefExpr("demo.s"), _expr(rng, d))), _expr(rng, d))
    if kind == 16:
        return BracketFoldExpr("demo.table", rng.choice(("single", "nope")), _expr(rng, d))
    if kind == 17:
        name = rng.choice(("demo.cats", "demo.mixed", "demo.none"))
        return CollectCategoricalAllEqualExpr(name, _categorical(rng, d))
    return _leaf(rng)


class _Stop(Exception):
    """A caller's callback refusing an operand."""


def _stateful_read() -> tuple[list[Any], Any]:
    calls: list[Any] = []

    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        calls.append(operand)
        if isinstance(operand, RefExpr) and operand.name == "demo.stop":
            access.refs.add("demo.stop")
            raise _Stop()
        return tree_evaluate(operand, env, access)

    return calls, read


def _outcome(call: Any) -> Any:
    try:
        return ("value", call())
    except Exception as error:  # noqa: BLE001 - compared below
        return ("raised", error)


@pytest.mark.parametrize("record_later", [False, True])
def test_seeded_expressions_match_the_walker(record_later: bool) -> None:
    rng = random.Random(7020 + record_later)
    env = _env(record_later_any_refs=record_later)
    for _ in range(1500):
        expr = _expr(rng, 4)
        prior = AccessLog(refs={"demo.prior"}, result_fact_type=("demo.prior", "v1"))
        # Deep: check mode raises on any difference; the caller gets the walker's run.
        plain_log, checked_log = vm._copy_log(prior)[0], vm._copy_log(prior)[0]
        plain = _outcome(lambda: tree_evaluate(expr, env, plain_log))
        checked = _outcome(lambda: vm.check_evaluate(expr, env, checked_log))
        assert vm.first_difference(_wrap(plain), _wrap(checked)) is None
        assert vm.first_difference(vm._snapshot(plain_log), vm._snapshot(checked_log)) is None
        # Through a stateful callback: called once per read, in the walker's order.
        plain_calls, plain_read = _stateful_read()
        checked_calls, checked_read = _stateful_read()
        plain_log, checked_log = vm._copy_log(prior)[0], vm._copy_log(prior)[0]
        plain = _outcome(lambda: tree_evaluate(expr, env, plain_log, read=plain_read))
        checked = _outcome(lambda: vm.check_evaluate(expr, env, checked_log, read=checked_read))
        assert vm.first_difference(_wrap(plain), _wrap(checked)) is None
        assert vm.first_difference(vm._snapshot(plain_log), vm._snapshot(checked_log)) is None
        assert len(checked_calls) == len(plain_calls)
        assert all(a is b for a, b in zip(checked_calls, plain_calls))


def _wrap(outcome: Any) -> Any:
    kind, value = outcome
    return vm._Raised(value) if kind == "raised" else value


def test_vm_alone_matches_the_walker_on_typed_results() -> None:
    env = _env()
    cases = [
        (AddExpr((RefExpr("demo.n1"), CollectExpr("demo.rows", "demo.rows.set"))), Decimal("16.00")),
        (CountExpr("demo.rows", "demo.rows.set"), 2),
        (CollectExpr("demo.rows", "demo.rows.set"), [Decimal("1"), Decimal("2.50")]),
        (ChooseExpr(True, RefExpr("demo.cat"), "no"), "yes"),
        (RefExpr("demo.obj", "amount"), "7"),
    ]
    for expr, expected in cases:
        tree_log, vm_log = AccessLog(), AccessLog()
        tree_value = tree_evaluate(expr, env, tree_log)
        vm_value = vm.vm_evaluate(expr, env, vm_log)
        assert vm.first_difference(tree_value, expected) is None
        assert vm.first_difference(vm_value, tree_value) is None
        assert vm_log == tree_log
    log = AccessLog()
    vm.vm_evaluate(ChooseExpr(True, RefExpr("demo.cat"), "no"), env, log)
    assert log.result_fact_type == ("demo.answer", "v1")


def test_blocked_details_match() -> None:
    env = _env(record_later_any_refs=True)
    expr = AnyExpr((CompareExpr(CountExpr("demo.rows", "demo.open.set"), 1, "gt"), RefExpr("demo.later")))
    errors = []
    for evaluate_with in (tree_evaluate, vm.vm_evaluate):
        with pytest.raises(EvalBlocked) as caught:
            evaluate_with(expr, env, AccessLog())
        errors.append(caught.value)
    tree_error, vm_error = errors
    assert vars(vm_error) == vars(tree_error)
    assert tree_error.from_count and tree_error.later_refs == ["demo.later"]


# -- check mode ------------------------------------------------------------------


def test_check_mode_reports_a_difference_without_its_value(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "demo-secret-amount-918273"
    env = _env(symbols={"demo.n1": secret})
    wrong = bc.compile_expr(CountExpr("demo.rows", "demo.rows.set"))
    monkeypatch.setattr(vm, "program", lambda node, *, shallow: wrong)
    with pytest.raises(vm.EvalParityError) as caught:
        vm.check_evaluate(RefExpr("demo.n1"), env, AccessLog())
    assert "value" in str(caught.value)
    assert secret not in str(caught.value)


def test_check_mode_reports_a_different_read_sequence(monkeypatch: pytest.MonkeyPatch) -> None:
    env = _env()
    expr = SubtractExpr(RefExpr("demo.n1"), RefExpr("demo.n2"))
    swapped = bc.compile_expr(SubtractExpr(RefExpr("demo.n2"), RefExpr("demo.n1")), shallow=True)
    monkeypatch.setattr(vm, "program", lambda node, *, shallow: swapped)
    _calls, read = _stateful_read()
    with pytest.raises(vm.EvalParityError, match="different operand"):
        vm.check_evaluate(expr, env, AccessLog(), read=read)


def _collect_run(expr: Any, env: Environment, monkeypatch: pytest.MonkeyPatch, evaluate_with: Any) -> Any:
    """``_collect_decided`` with its evaluator swapped, counting every callback."""
    monkeypatch.setattr(collection, "evaluate", evaluate_with)
    counted = []
    original = collection._collect_decided

    def counting(operand: Any, env: Environment, access: AccessLog, names: Any) -> Any:
        counted.append(operand)
        return original(operand, env, access, names)

    monkeypatch.setattr(collection, "_collect_decided", counting)
    names: list[str] = []
    access = AccessLog()
    outcome = _outcome(lambda: original(expr, env, access, names))
    monkeypatch.undo()
    return outcome, names, access, counted


@pytest.mark.parametrize("expr", [
    pytest.param(SubtractExpr(RefExpr("demo.n1"), RefExpr("demo.n2")), id="resolved-reference"),
    pytest.param(SubtractExpr(RefExpr("demo.absent"), RefExpr("demo.n2")), id="indeterminate-operand"),
])
def test_collect_through_check_mode_has_one_set_of_effects(expr: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _env()
    plain = _collect_run(expr, env, monkeypatch, tree_evaluate)
    checked = _collect_run(expr, env, monkeypatch, vm.check_evaluate)
    assert vm.first_difference(_wrap(plain[0]), _wrap(checked[0])) is None
    assert checked[1] == plain[1]
    assert checked[2] == plain[2]
    assert [id(x) for x in checked[3]] == [id(x) for x in plain[3]]
    if expr.left.name == "demo.absent":
        assert plain[1] == ["demo.absent"]
        assert isinstance(_wrap(plain[0]), collection._Unsettled)
    else:
        assert plain[0] == ("value", Decimal("9.5"))


def test_indeterminate_operand_is_replayed_not_reraised_by_a_new_call(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        calls.append(operand)
        access.refs.add("demo.read")
        raise _IndeterminateOperand(collection._UNKNOWN)

    access = AccessLog()
    with pytest.raises(_IndeterminateOperand):
        vm.check_evaluate(NotExpr(RefExpr("demo.n1")), _env(), access, read=read)
    assert len(calls) == 1
    assert access.refs == {"demo.read"}


# -- switch, counter, cache --------------------------------------------------------


def test_switch_values() -> None:
    assert eval_mode({}) == "tree"
    assert eval_mode({"ATTESTORY_EVAL": ""}) == "tree"
    assert [eval_mode({"ATTESTORY_EVAL": m}) for m in ("tree", "bytecode", "check")] == ["tree", "bytecode", "check"]
    with pytest.raises(ValueError):
        eval_mode({"ATTESTORY_EVAL": "native"})
    assert vm.selected_evaluate("tree") is tree_evaluate
    assert vm.selected_evaluate("bytecode") is vm.vm_evaluate
    assert vm.selected_evaluate("check") is vm.check_evaluate
    assert evaluate is vm.selected_evaluate(eval_mode())


def test_coverage_counts_nodes_and_fallbacks() -> None:
    vm.reset_eval_coverage()
    vm.vm_evaluate(AddExpr((RefExpr("demo.n1"), "2")), _env(), AccessLog())
    assert vm.eval_coverage() == vm.EvalCoverage(3, 0)
    vm.vm_evaluate(AnyExpr((False, RefExpr("demo.b"))), _env(record_later_any_refs=True), AccessLog())
    assert vm.eval_coverage() == vm.EvalCoverage(3, 1)
    vm.reset_eval_coverage()
    assert vm.eval_coverage() == vm.EvalCoverage(0, 0)


def test_program_cache_is_keyed_by_the_node_itself() -> None:
    vm.clear_program_cache()
    node = AddExpr((RefExpr("demo.n1"), "2"))
    assert vm.program(node, shallow=False) is vm.program(node, shallow=False)
    other = AddExpr((RefExpr("demo.n1"), "3"))
    assert vm.program(other, shallow=False) != vm.program(node, shallow=False)
    assert vm.program(node, shallow=True) != vm.program(node, shallow=False)
    equal = AddExpr((RefExpr("demo.n1"), "2"))
    assert vm.program(equal, shallow=False) is not vm.program(node, shallow=False)
    collected = CollectMembersExpr(ANSWER, ANSWER)
    assert vm.program(collected, shallow=False) == ((bc.FALLBACK, collected, None),)


def test_check_mode_compares_the_log_entering_each_callback(monkeypatch: pytest.MonkeyPatch) -> None:
    expr = NotExpr(RefExpr("demo.n1"))
    # A VM that clears ``result_fact_type`` before handing the operand over.
    skewed = ((bc.CONST, "x", None),) + bc.compile_expr(expr, shallow=True)
    monkeypatch.setattr(vm, "program", lambda node, *, shallow: skewed)

    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        seen = access.result_fact_type
        access.result_fact_type = None
        return seen is None

    with pytest.raises(vm.EvalParityError, match="log entering the call"):
        vm.check_evaluate(expr, _env(), AccessLog(result_fact_type=("demo.prior", "v1")), read=read)


@pytest.mark.parametrize("junction", [AllExpr, AnyExpr])
def test_stop_iteration_from_an_arm_becomes_runtime_error(junction: Any) -> None:
    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        raise StopIteration

    expr = junction((RefExpr("demo.n1"),))
    for evaluate_with in (tree_evaluate, vm.vm_evaluate, vm.check_evaluate):
        with pytest.raises(RuntimeError, match="generator raised StopIteration"):
            evaluate_with(expr, _env(), AccessLog(), read=read)


def test_callback_removals_and_shared_log_sets_replay_exactly() -> None:
    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        access.refs.discard("demo.prior")
        access.refs.add("demo.read")
        return True

    expr = NotExpr(RefExpr("demo.n1"))
    shared: set[str] = {"demo.prior"}
    plain_shared: set[str] = {"demo.prior"}
    checked = AccessLog(refs=shared, collects=shared)
    plain = AccessLog(refs=plain_shared, collects=plain_shared)
    assert vm.check_evaluate(expr, _env(), checked, read=read) is tree_evaluate(expr, _env(), plain, read=read)
    assert checked.refs is shared and checked.collects is shared
    assert vm._snapshot(checked) == vm._snapshot(plain)
    assert shared == {"demo.read"}


def test_coverage_counts_a_node_that_raises() -> None:
    vm.reset_eval_coverage()
    with pytest.raises(EvalBlocked):
        vm.vm_evaluate(RefExpr("demo.absent"), _env(), AccessLog())
    assert vm.eval_coverage() == vm.EvalCoverage(1, 0)


def test_stop_iteration_from_an_arms_truth_becomes_runtime_error() -> None:
    class Stubborn:
        def __bool__(self) -> bool:
            raise StopIteration

    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        return Stubborn()

    for evaluate_with in (tree_evaluate, vm.vm_evaluate, vm.check_evaluate):
        with pytest.raises(RuntimeError, match="generator raised StopIteration"):
            evaluate_with(AllExpr((RefExpr("demo.n1"),)), _env(), AccessLog(), read=read)


@pytest.mark.parametrize("expr", [
    ParameterExpr("demo.missing", RefExpr("demo.n1"), True),
    RoundExpr(RefExpr("demo.n1"), "half_up"),
    RangeLookupExpr("demo.missing", "single", "1"),
    CollectCategoricalAllEqualExpr("demo.none", CategoryLiteralExpr(ANSWER, "yes")),
])
def test_coverage_counts_a_node_that_raises_at_its_opening(expr: Any) -> None:
    env = _env(canon={}) if isinstance(expr, RoundExpr) else _env()
    vm.reset_eval_coverage()
    with pytest.raises((EvalBlocked, KeyError)):
        vm.vm_evaluate(expr, env, AccessLog())
    assert vm.eval_coverage() == vm.EvalCoverage(1, 0)


def test_callback_replacing_a_shared_log_set_replays_exactly() -> None:
    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        access.refs = {"demo.read"}
        access.collects.add("demo.collected")
        return True

    expr = NotExpr(RefExpr("demo.n1"))
    shared: set[str] = {"demo.prior"}
    plain_shared: set[str] = {"demo.prior"}
    checked = AccessLog(refs=shared, collects=shared)
    plain = AccessLog(refs=plain_shared, collects=plain_shared)
    assert vm.check_evaluate(expr, _env(), checked, read=read) is tree_evaluate(expr, _env(), plain, read=read)
    assert vm._snapshot(checked) == vm._snapshot(plain)
    assert checked.collects is shared and checked.refs is not shared
    assert checked.refs == plain.refs == {"demo.read"}


def _callback_case(read: Any, shared_fields: bool) -> tuple[AccessLog, AccessLog, set[str], set[str]]:
    expr = NotExpr(RefExpr("demo.n1"))
    logs = []
    originals = []
    for evaluate_with in (vm.check_evaluate, tree_evaluate):
        refs: set[str] = {"demo.prior"}
        collects = refs if shared_fields else {"demo.collected"}
        log = AccessLog(refs=refs, collects=collects)
        evaluate_with(expr, _env(), log, read=read)
        logs.append(log)
        originals.append(refs)
    return logs[0], logs[1], originals[0], originals[1]


def test_callback_joining_two_log_sets_replays_exactly() -> None:
    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        access.refs = access.collects
        access.refs.add("demo.read")
        return True

    checked, plain, checked_refs, plain_refs = _callback_case(read, shared_fields=False)
    assert vm._snapshot(checked) == vm._snapshot(plain)
    assert checked.refs is checked.collects
    assert checked_refs == plain_refs == {"demo.prior"}


def test_callback_mutating_then_replacing_a_shared_set_keeps_the_mutation() -> None:
    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        access.refs.add("demo.read")
        access.refs = {"demo.new"}
        access.collects = {"demo.new"}
        return True

    checked, plain, checked_refs, plain_refs = _callback_case(read, shared_fields=True)
    assert vm._snapshot(checked) == vm._snapshot(plain)
    assert checked_refs == plain_refs == {"demo.prior", "demo.read"}


def test_a_change_made_to_a_detached_original_set_is_kept() -> None:
    expr = NotExpr(RefExpr("demo.n1"))
    results = []
    for evaluate_with in (vm.check_evaluate, tree_evaluate):
        refs: set[str] = {"demo.prior"}

        def read(operand: Any, env: Environment, access: AccessLog, refs: set[str] = refs) -> Any:
            access.refs = set()
            refs.add("demo.audit")
            return True

        log = AccessLog(refs=refs)
        evaluate_with(expr, _env(), log, read=read)
        results.append((refs, vm._snapshot(log)))
    assert results[0] == results[1]
    assert results[0][0] == {"demo.prior", "demo.audit"}
