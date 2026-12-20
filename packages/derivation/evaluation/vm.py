"""A pure-Python VM over ``rule_ast/bytecode.py`` programs, and its check mode.

``ATTESTORY_EVAL`` (``packages/derivation/evaluation_switch.py``) picks what
``evaluate`` is, once, when ``evaluation/core.py`` is imported:

- unset, empty or ``tree``: the tree walker (``core.tree_evaluate``). The
  default path is the walker itself, with no switch on it.
- ``bytecode``: :func:`vm_evaluate`.
- ``check``: :func:`check_evaluate`, which runs both and raises
  :class:`EvalParityError` on the first difference.
- ``native``: :func:`native_evaluate`, the Rust VM of the native lab
  (``lab/native/src/vm.rs``) for each rule it can run, and this VM for the
  rest.
- ``native-check``: :func:`native_check_evaluate`, ``check`` with
  :func:`native_evaluate` in place of :func:`vm_evaluate`.

Any other value fails the import. The tree walker stays the reference
semantics: a ``FALLBACK`` instruction calls it, and check mode returns its
outcome.

The VM matches the walker exactly: the value and its type, every
``AccessLog`` field, an ``EvalBlocked``'s category, names, ``from_count``,
``later_refs`` and ``from_declaring_block``, and the sequence of calls to a
caller's ``read`` callback. It does so by doing the same work in the same
order; the leaf helpers (``_collect``, ``_count``, the coverage operations)
are shared with the walker rather than copied.

Compiled programs are cached per node. A node is frozen and immutable, and a
cache entry holds the node itself, so the ``id`` it is keyed by cannot be
reused while the entry lives. The cache is cleared when it grows past
``_CACHE_LIMIT``.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import Decimal, getcontext, localcontext
from typing import Any, Callable, Final, NamedTuple, Protocol, TypeAlias

from packages.derivation.evaluation.categories import (
    _categorical_ref_type,
    _validate_categorical_value,
    _validate_ref_categorical_value,
)
from packages.derivation.evaluation.core import (
    Read,
    _any_recording_later_refs,
    _block,
    _bound_sources,
    _collect,
    _count,
    _link_count_op,
    _link_coverage_op,
    _parameter,
    _require_closed,
    _require_paired_op,
    _shared_key_count_op,
    tree_evaluate,
)
from packages.derivation.evaluation.dates import _parse_iso_date
from packages.derivation.evaluation.environment import (
    AccessLog,
    BLOCK_ABSENT,
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    BLOCK_INVALID,
    BLOCK_LOOKUP_MISS,
    Environment,
    EvalBlocked,
    _as_decimal,
    _declared_subject_values,
    _in_band,
    _lookup_rows,
    categorical_domain_key,
    parameter_unversioned,
    parameter_version_count,
)
from packages.derivation.evaluation.operands import _ROUND_MODES, _citizen, _compare, _flatten
from packages.derivation.rule_ast import Expr, Node, parse_expr
from packages.derivation.rule_ast.bytecode import (
    ADD,
    ALL_TEST,
    ALL_TRUE,
    ANY_FALSE,
    ANY_RECORDING,
    ANY_TEST,
    BRACKET_FOLD_END,
    CATEGORICAL_COMPARE,
    CATEGORY_LITERAL,
    CATEGORY_OPERAND_INVALID,
    CATEGORY_OPERAND_LITERAL,
    CATEGORY_OPERAND_REF,
    CDS_MEMBERS,
    CDS_MEMBERS_READ,
    CDS_TEST,
    COLLECT_CATEGORICAL_BEGIN,
    COLLECT_CATEGORICAL_END,
    COMPARE,
    CONST,
    DATE_COMPARE,
    DECIMAL,
    DIVIDE,
    FALLBACK,
    FIRST_LEAF,
    JUMP,
    JUMP_IF_FALSE,
    MAX,
    MULTIPLY,
    NOT,
    PARAMETER,
    PARAMETER_KEYED,
    PARAMETER_LOOKUP,
    RANGE_LOOKUP_END,
    READ,
    REF,
    ROUND_BEGIN,
    ROUND_END,
    ROUND_MODE,
    SUBTRACT,
    TABLE_BEGIN,
    Program,
    compile_expr,
)
from packages.derivation.rule_ast.nodes import RefExpr


class Evaluate(Protocol):
    def __call__(
        self, expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
        read: Read | None = None,
    ) -> Any: ...


def selected_evaluate(mode: str) -> Evaluate:
    if mode == "bytecode":
        return vm_evaluate
    if mode == "check":
        return check_evaluate
    if mode in ("native", "native-check"):
        _load_native()
        return native_evaluate if mode == "native" else native_check_evaluate
    return tree_evaluate


# -- coverage ----------------------------------------------------------------


class EvalCoverage(NamedTuple):
    """Expression nodes the VM executed itself, and fallbacks to the walker.

    A node counts when the VM reaches the instruction that carries its own
    operation (the first one, for an operation that spans several), whether
    or not it then raises. A node an earlier operand stopped is not counted.
    ``fallback`` counts ``FALLBACK`` instructions and ``any`` nodes handed to
    the walker; their subtrees are not counted.
    """

    bytecode: int
    fallback: int


_coverage = [0, 0]


def eval_coverage() -> EvalCoverage:
    return EvalCoverage(_coverage[0], _coverage[1])


def reset_eval_coverage() -> None:
    _coverage[0] = _coverage[1] = 0


# -- programs ----------------------------------------------------------------

_CACHE_LIMIT: Final = 1 << 16
_DEEP: dict[int, tuple[Node, Program]] = {}
_SHALLOW: dict[int, tuple[Node, Program]] = {}


def program(node: Node, *, shallow: bool) -> Program:
    """The cached program for ``node``."""
    cache = _SHALLOW if shallow else _DEEP
    entry = cache.get(id(node))
    if entry is not None and entry[0] is node:
        return entry[1]
    code = compile_expr(node, shallow=shallow)
    if len(cache) >= _CACHE_LIMIT:
        cache.clear()
    cache[id(node)] = (node, code)
    return code


def clear_program_cache() -> None:
    _DEEP.clear()
    _SHALLOW.clear()
    _NATIVE.clear()


# -- the VM ------------------------------------------------------------------

_LEAF_HANDLERS: Final[tuple[Callable[[Any, Environment, AccessLog, Any], Any], ...]] = (
    _parameter, _collect, _count, _bound_sources, _require_closed, _link_coverage_op,
    _link_count_op, _shared_key_count_op, _require_paired_op, _block,
)


def vm_evaluate(
    expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
    read: Read | None = None,
) -> Any:
    """``evaluate``, run as a compiled program."""
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    if not isinstance(node, Node):
        _coverage[0] += 1
        access.result_fact_type = None
        return node
    return run(program(node, shallow=read is not None), env, access, read)


def _ref(node: RefExpr, env: Environment, access: AccessLog) -> Any:
    """``core._ref`` followed by ``evaluate``'s result-type step for a ref."""
    name = node.name
    access.refs.add(name)
    if name not in env.symbols:
        raise EvalBlocked(BLOCK_ABSENT, [name])
    val = env.symbols[name]
    field = node.field
    if field is not None:
        if not isinstance(val, dict) or field not in val:
            raise EvalBlocked(BLOCK_INVALID, [f"{name}.{field}"])
        access.result_fact_type = None
        return val[field]
    fact_type_id = env.symbol_fact_types.get(name)
    if fact_type_id is not None:
        produced_type = env.symbol_result_fact_types.get(name)
        version: str | None
        if produced_type is not None:
            fact_type_id = produced_type[0]
            version = produced_type[1]
        else:
            version = env.symbol_fact_versions.get(name)
        _validate_ref_categorical_value(fact_type_id, str(val), env, version)
    result_type = env.symbol_result_fact_types.get(name)
    if result_type is None:
        type_id = env.symbol_fact_types.get(name)
        type_version = env.symbol_fact_versions.get(name)
        if (
            type_id is not None
            and type_version is not None
            and categorical_domain_key(type_id, type_version) in env.categorical_domains
        ):
            result_type = (type_id, type_version)
    access.result_fact_type = result_type
    return val


def _categorical_ref_operand(node: RefExpr, val: Any, env: Environment) -> tuple[str, str]:
    """The rest of ``operands._eval_categorical_operand`` once a ref is read."""
    if node.field is not None:
        raise EvalBlocked(
            BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
            [f"not a categorical expression: {_citizen(node)}"],
        )
    fact_type_id, version = _categorical_ref_type(node, env)
    versions = env.fact_type_versions.get(fact_type_id, frozenset())
    if (
        version is not None
        and version in versions
        and categorical_domain_key(fact_type_id, version) not in env.categorical_domains
        and len(versions) > 1
    ):
        return categorical_domain_key(fact_type_id, version), str(val)
    return _validate_ref_categorical_value(fact_type_id, str(val), env, version), str(val)


def _table_parameter(table_id: str, env: Environment, access: AccessLog) -> dict[str, Any]:
    param = parameter_unversioned(env.parameters, table_id, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, table_id, env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [table_id])
        raise EvalBlocked(BLOCK_ABSENT, [table_id])
    access.parameter_versions.add((table_id, str(param["version"])))
    return param


def run(code: Program, env: Environment, access: AccessLog, read: Read | None) -> Any:
    """Execute ``code``. ``read`` is the caller's callback for a shallow program."""
    stack: list[Any] = []
    push = stack.append
    pop = stack.pop
    pc = 0
    end = len(code)
    executed = fell_back = 0
    try:
        while pc < end:
            op, a, b = code[pc]
            pc += 1
            if op == REF:
                executed += 1
                push(_ref(a, env, access))
            elif op == CONST:
                executed += 1
                push(a)
                access.result_fact_type = None
            elif op == READ:
                assert read is not None
                if b:
                    # An ``all`` / ``any`` arm: the walker reads it and takes
                    # its truth inside a generator expression, which turns
                    # StopIteration into RuntimeError.
                    try:
                        push(bool(read(a, env, access)))
                    except StopIteration as exc:
                        raise RuntimeError("generator raised StopIteration") from exc
                else:
                    push(read(a, env, access))
            elif op == JUMP_IF_FALSE:
                executed += 1
                if not bool(pop()):
                    pc = a
            elif op == JUMP:
                pc = a
            elif op == CATEGORY_LITERAL:
                executed += 1
                pin = a.fact_type
                result_type = (pin.id, pin.version)
                _validate_categorical_value(pin.id, a.value, env, pin.version)
                access.result_fact_type = result_type
                push(a.value)
            elif op == DECIMAL:
                stack[-1] = _as_decimal(stack[-1])
            elif op == COMPARE:
                executed += 1
                right = pop()
                stack[-1] = _compare(stack[-1], right, a)
                access.result_fact_type = None
            elif op == CATEGORY_OPERAND_REF:
                stack[-1] = _categorical_ref_operand(a, stack[-1], env)
            elif op == CATEGORY_OPERAND_LITERAL:
                executed += 1
                pin = a.fact_type
                push((_validate_categorical_value(pin.id, a.value, env, pin.version), a.value))
            elif op == CATEGORICAL_COMPARE:
                executed += 1
                right_domain, right_val = pop()
                left_domain, left_val = pop()
                if left_domain != right_domain:
                    raise EvalBlocked(
                        BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{left_domain} != {right_domain}"],
                    )
                push(left_val == right_val if a == "eq" else left_val != right_val)
                access.result_fact_type = None
            elif op == ALL_TEST:
                if not bool(pop()):
                    push(False)
                    access.result_fact_type = None
                    executed += 1
                    pc = a
            elif op == ALL_TRUE:
                executed += 1
                push(True)
                access.result_fact_type = None
            elif op == ANY_RECORDING:
                if env.record_later_any_refs:
                    fell_back += 1
                    push(_any_recording_later_refs(a, env, access))
                    access.result_fact_type = None
                    pc = b
            elif op == ANY_TEST:
                if bool(pop()):
                    push(True)
                    access.result_fact_type = None
                    executed += 1
                    pc = a
            elif op == ANY_FALSE:
                executed += 1
                push(False)
                access.result_fact_type = None
            elif op == NOT:
                executed += 1
                stack[-1] = not bool(stack[-1])
                access.result_fact_type = None
            elif op == SUBTRACT:
                executed += 1
                right = pop()
                stack[-1] = stack[-1] - right
                access.result_fact_type = None
            elif op == ADD or op == MAX:
                executed += 1
                if a:
                    values = stack[-a:]
                    del stack[-a:]
                else:
                    values = []
                if op == ADD:
                    push(sum((_as_decimal(v) for v in _flatten(values)), Decimal(0)))
                else:
                    push(max(_as_decimal(v) for v in _flatten(values)))
                access.result_fact_type = None
            elif op == MULTIPLY:
                executed += 1
                right = pop()
                stack[-1] = stack[-1] * right
                access.result_fact_type = None
            elif op == DIVIDE:
                executed += 1
                right = pop()
                left = pop()
                if right == 0:
                    raise EvalBlocked(BLOCK_INVALID, ["division by zero"])
                mode = a.rounding
                if mode not in _ROUND_MODES:
                    raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
                quantum = Decimal(1).scaleb(-a.min_decimal_places)
                push((left / right).quantize(quantum, rounding=_ROUND_MODES[mode]))
                access.result_fact_type = None
            elif op == CDS_TEST:
                if not bool(pop()):
                    push(True)
                    access.result_fact_type = None
                    executed += 1
                    pc = a
            elif op == CDS_MEMBERS or op == CDS_MEMBERS_READ:
                executed += 1
                absent: list[str] = []
                for member in a.members:
                    try:
                        if op == CDS_MEMBERS:
                            executed += 1
                            _ref(member, env, access)
                        else:
                            assert read is not None
                            read(member, env, access)
                    except EvalBlocked as exc:
                        if exc.category != BLOCK_ABSENT:
                            raise
                        absent.extend(exc.missing)
                if absent:
                    raise EvalBlocked(BLOCK_ABSENT, absent)
                push(True)
                access.result_fact_type = None
            elif op == PARAMETER_KEYED:
                executed += 1
                param_id = a.parameter_id
                access.parameters.add(param_id)
                param = parameter_unversioned(env.parameters, param_id, env.parameter_index)
                if param is None:
                    if parameter_version_count(env.parameters, param_id, env.parameter_index) > 1:
                        raise EvalBlocked(BLOCK_INVALID, [param_id])
                    raise EvalBlocked(BLOCK_ABSENT, [param_id])
                access.parameter_versions.add((param_id, str(param["version"])))
                push(param["values"])
            elif op == PARAMETER_LOOKUP:
                key = pop()
                values = pop()
                if not isinstance(values, dict) or key not in values:
                    raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{a.parameter_id}[{key!r}]"])
                push(_as_decimal(values[key]))
                access.result_fact_type = None
            elif op == ROUND_BEGIN:
                executed += 1
                access.operations.add("round")
                push(env.canon["round"]["spec"])
            elif op == ROUND_MODE:
                mode = stack[-1]
                if mode not in _ROUND_MODES or mode not in stack[-2]["modes"]:
                    raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
            elif op == ROUND_END:
                value = pop()
                mode = pop()
                canon = pop()
                unit = Decimal(canon["unit"])
                push((value / unit).quantize(Decimal(1), rounding=_ROUND_MODES[mode]) * unit)
                access.result_fact_type = None
            elif op == TABLE_BEGIN:
                executed += 1
                access.operations.add(b)
                access.tables.add(a.table_id)
                push(env.canon[b]["spec"])
                push(_table_parameter(a.table_id, env, access))
            elif op == RANGE_LOOKUP_END:
                value = pop()
                key = pop()
                param = pop()
                canon = pop()
                for row in _lookup_rows(param, str(key)):
                    lower = Decimal(row["lower"])
                    upper = None if row.get("upper") is None else Decimal(row["upper"])
                    if _in_band(value, lower, upper, canon["boundary"]):
                        push(_as_decimal(row["value"]))
                        break
                else:
                    if canon["on_miss"] != "zero":
                        raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{a.table_id}[{key}] @ {value}"])
                    push(Decimal(0))
                access.result_fact_type = None
            elif op == BRACKET_FOLD_END:
                value = pop()
                key = pop()
                param = pop()
                pop()
                total = Decimal(0)
                for row in _lookup_rows(param, str(key)):
                    lower = Decimal(row["lower"])
                    upper = None if row.get("upper") is None else Decimal(row["upper"])
                    if value <= lower:
                        continue
                    top = value if upper is None else min(value, upper)
                    total += (top - lower) * Decimal(row["rate"])
                push(total)
                access.result_fact_type = None
            elif op == DATE_COMPARE:
                executed += 1
                left_raw = pop()
                left_date = _parse_iso_date(left_raw)
                if left_date is None:
                    raise EvalBlocked(BLOCK_INVALID, [str(left_raw)])
                right_date = _parse_iso_date(a.date)
                if right_date is None:
                    raise EvalBlocked(BLOCK_INVALID, [str(a.date)])
                push({
                    "eq": left_date == right_date,
                    "ne": left_date != right_date,
                    "gt": left_date > right_date,
                    "gte": left_date >= right_date,
                    "lt": left_date < right_date,
                    "lte": left_date <= right_date,
                }[a.cmp])
                access.result_fact_type = None
            elif op == COLLECT_CATEGORICAL_BEGIN:
                executed += 1
                name = a.name
                declared = _declared_subject_values(name, env, access)
                if declared is not None:
                    rows = declared
                else:
                    access.collects.add(name)
                    rows = env.sources.get(name, [])
                if not rows:
                    raise EvalBlocked(BLOCK_ABSENT, [name])
                push(rows)
            elif op == COLLECT_CATEGORICAL_END:
                expected_domain, expected_val = pop()
                rows = pop()
                enum = env.categorical_domains.get(expected_domain)
                for row in rows:
                    if enum is not None and row not in enum:
                        raise EvalBlocked(BLOCK_INVALID, [row])
                push(all(row == expected_val for row in rows))
                access.result_fact_type = None
            elif op == CATEGORY_OPERAND_INVALID:
                raise EvalBlocked(
                    BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"not a categorical expression: {_citizen(a)}"],
                )
            elif op >= FIRST_LEAF:
                executed += 1
                push(_LEAF_HANDLERS[op - PARAMETER](a, env, access, read))
                access.result_fact_type = None
            elif op == FALLBACK:
                fell_back += 1
                push(tree_evaluate(a, env, access, read=read))
            else:
                raise AssertionError(f"unknown opcode {op}")
    finally:
        _coverage[0] += executed
        _coverage[1] += fell_back
    return pop()


# -- the native VM (Stage 7C-3) ----------------------------------------------
#
# ``vm_compile`` turns a deep program into a Rust ``Program``, or returns None
# when the program holds an instruction the Rust VM does not run. A rule runs
# there whole, or here whole: a shallow program (one with a caller's
# ``read``), a program it cannot compile and an ``any`` that records later
# refs all run on this VM.


class NativeCoverage(NamedTuple):
    """Rules (top-level evaluations of a node) the Rust VM ran, and those it left to this VM.

    A bare literal runs no program and counts as neither.
    """

    native: int
    fallback: int


_native_coverage = [0, 0]


def native_coverage() -> NativeCoverage:
    return NativeCoverage(_native_coverage[0], _native_coverage[1])


def reset_native_coverage() -> None:
    _native_coverage[0] = _native_coverage[1] = 0


_native: Any = None
_NATIVE: dict[int, tuple[Node, Any]] = {}


def _load_native() -> Any:
    """The verified extension module, configured with the helpers it calls."""
    global _native
    if _native is None:
        from packages.kernel import native

        module = native.require("vm")
        module.vm_configure({
            "EvalBlocked": EvalBlocked,
            "BLOCK_ABSENT": BLOCK_ABSENT,
            "BLOCK_INVALID": BLOCK_INVALID,
            "BLOCK_LOOKUP_MISS": BLOCK_LOOKUP_MISS,
            "BLOCK_CATEGORICAL_DOMAIN_MISMATCH": BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
            "Decimal": Decimal,
            "_as_decimal": _as_decimal,
            "_compare": _compare,
            "_flatten": _flatten,
            "_validate_categorical_value": _validate_categorical_value,
            "_validate_ref_categorical_value": _validate_ref_categorical_value,
            "_categorical_ref_operand": _categorical_ref_operand,
            "categorical_domain_key": categorical_domain_key,
            "parameter_unversioned": parameter_unversioned,
            "parameter_version_count": parameter_version_count,
            "_ROUND_MODES": _ROUND_MODES,
            "max": max,
            "leaves": _LEAF_HANDLERS,
        })
        _native = module
    return _native


def native_program(node: Node) -> Any:
    """The cached Rust program for ``node``, or None if the Rust VM cannot run it."""
    entry = _NATIVE.get(id(node))
    if entry is not None and entry[0] is node:
        return entry[1]
    compiled = _load_native().vm_compile(program(node, shallow=False))
    if len(_NATIVE) >= _CACHE_LIMIT:
        _NATIVE.clear()
    _NATIVE[id(node)] = (node, compiled)
    return compiled


def native_evaluate(
    expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
    read: Read | None = None,
) -> Any:
    """``evaluate`` on the Rust VM, or on this VM for a rule the Rust VM cannot run."""
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    if not isinstance(node, Node):
        return vm_evaluate(node, env, access, read=read)
    if read is None:
        compiled = native_program(node)
        if compiled is not None and not (compiled.has_any and env.record_later_any_refs):
            _native_coverage[0] += 1
            return compiled.run(env, access)
    _native_coverage[1] += 1
    return vm_evaluate(node, env, access, read=read)


# -- check mode ----------------------------------------------------------------


class EvalParityError(AssertionError):
    """The VM and the tree walker differ. The message names a position, never a value."""


_LOG_FIELDS: Final = tuple(f.name for f in fields(AccessLog))


def _log_sets(log: AccessLog) -> list[set[Any]]:
    """The distinct set objects ``log``'s fields hold, in field order."""
    found: list[set[Any]] = []
    for name in _LOG_FIELDS:
        value = getattr(log, name)
        if isinstance(value, set) and not any(value is seen for seen in found):
            found.append(value)
    return found


_Pair: TypeAlias = tuple[set[Any], set[Any], frozenset[Any]]


def _copy_log(log: AccessLog) -> tuple[AccessLog, list[_Pair]]:
    """A copy whose sets are new objects, aliased where ``log``'s are.

    Also returns ``(original, copy, contents at copy time)`` for every set,
    which keeps both objects alive.
    """
    pairs = [(original, set(original), frozenset(original)) for original in _log_sets(log)]
    copy = AccessLog()
    for name in _LOG_FIELDS:
        value = getattr(log, name)
        if isinstance(value, set):
            value = next(made for original, made, _start in pairs if original is value)
        setattr(copy, name, value)
    return copy, pairs


def _adopt_log(target: AccessLog, source: AccessLog, pairs: list[_Pair]) -> None:
    """Leave ``target`` as a plain run on it would have: ``source``'s state.

    Each original set takes what the run removed from and added to its copy,
    even one no field holds any more (a caller may still hold it), so a
    change made to the original directly is kept too. A field holding a copy
    gets the original back; a set the run created is taken as it stands.
    """
    for original, made, start in pairs:
        original.difference_update(start - made)
        original.update(made - start)
    for name in _LOG_FIELDS:
        value = getattr(source, name)
        if isinstance(value, set):
            value = next((original for original, made, _start in pairs if made is value), value)
        setattr(target, name, value)


def _aliases(log: AccessLog) -> tuple[int, ...]:
    """For each field, the first field holding the same set object (-1 if not a set)."""
    values = [getattr(log, name) for name in _LOG_FIELDS]
    return tuple(
        next(j for j in range(i + 1) if values[j] is value) if isinstance(value, set) else -1
        for i, value in enumerate(values)
    )


def _snapshot(log: AccessLog) -> tuple[Any, ...]:
    """Every field's contents, then which fields share a set object."""
    return tuple(
        frozenset(value) if isinstance(value, set) else value
        for value in (getattr(log, name) for name in _LOG_FIELDS)
    ) + (_aliases(log),)


@dataclass(frozen=True)
class _LogState:
    """A log after a callback, relative to the set objects it held before.

    ``kept`` is the final contents of each set the log held as the call
    began (``_log_sets`` order), whether or not a field still holds it.
    ``fields`` says what each field holds: ``("kept", i)``, ``("new", g)``
    for a set the callback created (fields with one ``g`` share it) or
    ``("value", v)``. ``new`` is each created set's contents.
    """

    kept: tuple[frozenset[Any], ...]
    fields: tuple[tuple[str, Any], ...]
    new: tuple[frozenset[Any], ...]

    @classmethod
    def after(cls, before: list[set[Any]], log: AccessLog) -> _LogState:
        fields: list[tuple[str, Any]] = []
        created: list[set[Any]] = []
        for name in _LOG_FIELDS:
            value = getattr(log, name)
            if not isinstance(value, set):
                fields.append(("value", value))
                continue
            index = next((i for i, seen in enumerate(before) if seen is value), None)
            if index is not None:
                fields.append(("kept", index))
                continue
            group = next((g for g, made in enumerate(created) if made is value), None)
            if group is None:
                group = len(created)
                created.append(value)
            fields.append(("new", group))
        return cls(
            tuple(frozenset(seen) for seen in before), tuple(fields),
            tuple(frozenset(made) for made in created),
        )

    def apply(self, log: AccessLog) -> None:
        """Bring ``log``, which matched the walker's log as the call began, to this state."""
        before = _log_sets(log)
        for seen, items in zip(before, self.kept):
            seen.intersection_update(items)
            seen.update(items)
        made = [set(items) for items in self.new]
        for name, (kind, ref) in zip(_LOG_FIELDS, self.fields):
            setattr(log, name, before[ref] if kind == "kept" else made[ref] if kind == "new" else ref)


class _Raised:
    __slots__ = ("error",)

    def __init__(self, error: Exception) -> None:
        self.error = error


@dataclass(frozen=True)
class _Call:
    operand: Any
    before: tuple[Any, ...]  # the walker's log as the call began
    outcome: Any  # the value, or _Raised
    change: _LogState


class _Recorder:
    """Wraps a caller's ``read``: calls it once and records what it did."""

    def __init__(self, read: Read) -> None:
        self.read = read
        self.calls: list[_Call] = []

    def __call__(self, operand: Any, env: Environment, access: AccessLog) -> Any:
        sets = _log_sets(access)
        before = _snapshot(access)
        try:
            value = self.read(operand, env, access)
        except Exception as error:
            self.calls.append(_Call(operand, before, _Raised(error), _LogState.after(sets, access)))
            raise
        self.calls.append(_Call(operand, before, value, _LogState.after(sets, access)))
        return value


class _Replay:
    """Stands in for a recorded ``read``: same answers, same log changes, no call."""

    def __init__(self, calls: list[_Call]) -> None:
        self.calls = calls
        self.index = 0
        self.problem: str | None = None

    def __call__(self, operand: Any, env: Environment, access: AccessLog) -> Any:
        index = self.index
        if index >= len(self.calls):
            self.problem = f"read call {index}: the VM read an operand the tree walker did not"
            raise EvalParityError(self.problem)
        call = self.calls[index]
        if operand is not call.operand:
            self.problem = f"read call {index}: the VM read a different operand"
            raise EvalParityError(self.problem)
        # The callback may read the log, so it must see the walker's log.
        for name, expected, actual in zip((*_LOG_FIELDS, "aliases"), call.before, _snapshot(access)):
            difference = first_difference(expected, actual, f"AccessLog.{name}")
            if difference is not None:
                self.problem = f"read call {index}: the log entering the call differs at {difference}"
                raise EvalParityError(self.problem)
        self.index = index + 1
        call.change.apply(access)
        if isinstance(call.outcome, _Raised):
            raise call.outcome.error
        return call.outcome


def check_evaluate(
    expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
    read: Read | None = None,
) -> Any:
    """Evaluate with the walker and the VM, each on its own copy of ``access``.

    Raises :class:`EvalParityError` on the first difference. Otherwise the
    caller sees the walker's outcome and its log, once. A ``read`` callback
    is called only by the walker's run; the VM's run replays each recorded
    call's answer, raised exception and ``AccessLog`` change in its place.

    A callback changes the log through the ``access`` it is handed, as the
    evaluator's own callbacks do. Each run's log is a copy, so a change made
    during the call through some other reference to the caller's sets is
    not seen by that run's log; it reaches the caller's sets unchanged.
    """
    return _check(vm_evaluate, expr, env, access, read)


def native_check_evaluate(
    expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
    read: Read | None = None,
) -> Any:
    """:func:`check_evaluate`, comparing :func:`native_evaluate` with the walker."""
    return _check(native_evaluate, expr, env, access, read)


def _check(
    candidate: Evaluate, expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog,
    read: Read | None,
) -> Any:
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    tree_log, pairs = _copy_log(access)
    vm_log, _vm_pairs = _copy_log(access)
    # The walker runs in the caller's Decimal context and the VM in a copy of
    # it as the walker began, so neither sees the other's flags.
    start = getcontext().copy()
    if read is None:
        tree_outcome = _outcome(lambda: tree_evaluate(node, env, tree_log))
        with localcontext(start) as vm_context:
            vm_outcome = _outcome(lambda: candidate(node, env, vm_log))
    else:
        recorder = _Recorder(read)
        tree_outcome = _outcome(lambda: tree_evaluate(node, env, tree_log, read=recorder))
        replay = _Replay(recorder.calls)
        with localcontext(start) as vm_context:
            vm_outcome = _outcome(lambda: candidate(node, env, vm_log, read=replay))
        if replay.problem is not None:
            raise EvalParityError(f"evaluator check: {replay.problem}")
        if replay.index != len(recorder.calls):
            raise EvalParityError(
                f"evaluator check: the VM made {replay.index} read calls, the walker {len(recorder.calls)}"
            )
    difference = first_difference(tree_outcome, vm_outcome)
    for name in _LOG_FIELDS:
        if difference is not None:
            break
        difference = first_difference(getattr(tree_log, name), getattr(vm_log, name), f"AccessLog.{name}")
    if difference is None and _aliases(tree_log) != _aliases(vm_log):
        difference = "AccessLog: fields share set objects differently"
    # A replayed callback does not repeat its own Decimal work, so flags are
    # compared only without one.
    if difference is None and read is None and dict(getcontext().flags) != dict(vm_context.flags):
        difference = "the Decimal context's flags"
    if difference is not None:
        op = node.op if isinstance(node, Node) else type(node).__name__
        raise EvalParityError(f"evaluator check ({op}): tree and VM differ at {difference}")
    _adopt_log(access, tree_log, pairs)
    if isinstance(tree_outcome, _Raised):
        raise tree_outcome.error
    return tree_outcome


def _outcome(call: Callable[[], Any]) -> Any:
    try:
        return call()
    except EvalParityError:
        raise
    except Exception as error:
        return _Raised(error)


def first_difference(left: Any, right: Any, path: str = "") -> str | None:
    """Where ``left`` and ``right`` first differ, or None.

    Same means the same exact type all the way down; a ``Decimal`` must have
    the same sign, digits and exponent (``1.0`` is not ``1.00``); a float the
    same sign. Exceptions are the same when their types, ``args`` and
    attributes are. The answer names a position and types only, never a
    value.
    """
    here = path or "value"
    if isinstance(left, _Raised) or isinstance(right, _Raised):
        if not (isinstance(left, _Raised) and isinstance(right, _Raised)):
            return f"{here}: {_kind(left)} against {_kind(right)}"
        if left.error is right.error:
            return None
        if type(left.error) is not type(right.error):
            return f"{here}: {_kind(left)} against {_kind(right)}"
        return first_difference(
            (left.error.args, dict(getattr(left.error, "__dict__", {}))),
            (right.error.args, dict(getattr(right.error, "__dict__", {}))),
            f"{path}<raised {type(left.error).__name__}>",
        )
    if left is right:
        return None
    if type(left) is not type(right):
        return f"{here}: {type(left).__name__} against {type(right).__name__}"
    if isinstance(left, Decimal):
        same = left.as_tuple() == right.as_tuple()
        return None if same else f"{here}: Decimal values differ"
    if isinstance(left, float):
        same = left.hex() == right.hex() or (left != left and right != right)
        return None if same else f"{here}: float values differ"
    if isinstance(left, (list, tuple)):
        if len(left) != len(right):
            return f"{here}: length {len(left)} against {len(right)}"
        for index, (a, b) in enumerate(zip(left, right)):
            found = first_difference(a, b, f"{path}[{index}]")
            if found is not None:
                return found
        return None
    if isinstance(left, dict):
        if len(left) != len(right):
            return f"{here}: {len(left)} keys against {len(right)}"
        for index, ((key_a, value_a), (key_b, value_b)) in enumerate(zip(left.items(), right.items())):
            found = first_difference(key_a, key_b, f"{path}<key {index}>")
            if found is None:
                found = first_difference(value_a, value_b, f"{path}<value {index}>")
            if found is not None:
                return found
        return None
    if isinstance(left, (set, frozenset)):
        if len(left) != len(right):
            return f"{here}: {len(left)} members against {len(right)}"
        if left == right and all(map(_plain, left)) and all(map(_plain, right)):
            return None  # the usual log set: equal str or str-tuple members
        unmatched = list(right)
        for item in left:
            match = next((i for i, other in enumerate(unmatched) if first_difference(item, other) is None), None)
            if match is None:
                return f"{here}: set members differ"
            del unmatched[match]
        return None
    try:
        same = bool(left == right)
    except Exception:
        same = False
    return None if same else f"{here}: {type(left).__name__} values differ"


def _plain(item: Any) -> bool:
    return type(item) is str or (type(item) is tuple and all(type(part) is str for part in item))


def _kind(outcome: Any) -> str:
    if isinstance(outcome, _Raised):
        return f"raised {type(outcome.error).__name__}"
    return f"returned {type(outcome).__name__}"
