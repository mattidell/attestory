"""Argument evaluation, comparison, rounding, division, lookups and categorical operands."""

from __future__ import annotations

from dataclasses import fields
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP
from typing import Any, Callable, Sequence

from packages.derivation.evaluation.categories import (
    _categorical_ref_type,
    _validate_categorical_value,
    _validate_ref_categorical_value,
)
from packages.derivation.evaluation.core import (
    tree_evaluate,
)
from packages.derivation.evaluation.dates import (
    _parse_iso_date,
)
from packages.derivation.evaluation.environment import (
    AccessLog,
    BLOCK_ABSENT,
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    BLOCK_INVALID,
    BLOCK_LOOKUP_MISS,
    Environment,
    EvalBlocked,
    _as_decimal,
    _in_band,
    _lookup_rows,
    categorical_domain_key,
    parameter_unversioned,
    parameter_version_count,
)
from packages.derivation.rule_ast import Expr, Node
from packages.derivation.rule_ast.nodes import (
    BlockExpr,
    BracketFoldExpr,
    CategoryLiteralExpr,
    ChooseExpr,
    CollectExpr,
    DateCompareExpr,
    DivideExpr,
    ExactPin,
    LinkCoverageExpr,
    ParameterExpr,
    RangeLookupExpr,
    RefExpr,
    RoundExpr,
)


_ROUND_MODES = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "down": ROUND_DOWN,
    "up": ROUND_UP,
}


def evaluate_args(
    args: Sequence[Expr], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> list[Any]:
    return [read(a, env, access) for a in args]


def _flatten(values: list[Any]) -> list[Any]:
    """collect yields a list of Decimals; add/max fold over a flat operand set."""
    flat: list[Any] = []
    for v in values:
        if isinstance(v, list):
            flat.extend(v)
        else:
            flat.append(v)
    return flat


def _compare(left: Decimal, right: Decimal, cmp: str) -> bool:
    return {
        "eq": left == right,
        "ne": left != right,
        "gt": left > right,
        "gte": left >= right,
        "lt": left < right,
        "lte": left <= right,
    }[cmp]


def _date_compare(
    expr: DateCompareExpr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> bool:
    """ADR 0078: compare one date-valued expression with one fixed ISO date.

    A missing ``left`` value blocks through the underlying ``ref``
    evaluation (``BLOCK_ABSENT``), unchanged. A present ``left`` value that
    is not a well-formed ISO date, or (defensively) a malformed literal
    ``date``, blocks ``DEPENDENCY_INVALID`` naming the offending value — the
    rule language's existing "present but invalid" code (decision 8).
    """
    left_raw = read(expr.left, env, access)
    left_date = _parse_iso_date(left_raw)
    if left_date is None:
        raise EvalBlocked(BLOCK_INVALID, [str(left_raw)])
    right_date = _parse_iso_date(expr.date)
    if right_date is None:
        raise EvalBlocked(BLOCK_INVALID, [str(expr.date)])
    return {
        "eq": left_date == right_date,
        "ne": left_date != right_date,
        "gt": left_date > right_date,
        "gte": left_date >= right_date,
        "lt": left_date < right_date,
        "lte": left_date <= right_date,
    }[expr.cmp]


def _round(
    expr: RoundExpr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> Decimal:
    canon = env.canon["round"]["spec"]
    mode = read(expr.mode, env, access)
    if mode not in _ROUND_MODES or mode not in canon["modes"]:
        raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
    value = _as_decimal(read(expr.value, env, access))
    unit = Decimal(canon["unit"])
    return (value / unit).quantize(Decimal(1), rounding=_ROUND_MODES[mode]) * unit


def _divide(
    expr: DivideExpr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> Decimal:
    """left / right, floored to at least `min_decimal_places` decimal digits.

    This is a precision floor on the ratio's own decimal representation,
    evaluated once immediately after division, categorically distinct from
    the `round` op's whole-dollar `rounding.convention` unit (T0-4/T0-9). A
    zero divisor blocks rather than raising ZeroDivisionError or producing
    Infinity, so the op is safe for any future consumer even though this
    milestone's divisor is always a fixed nonzero parameter.
    """
    left = _as_decimal(read(expr.left, env, access))
    right = _as_decimal(read(expr.right, env, access))
    if right == 0:
        raise EvalBlocked(BLOCK_INVALID, ["division by zero"])
    mode = expr.rounding
    if mode not in _ROUND_MODES:
        raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
    min_decimal_places = expr.min_decimal_places
    quantum = Decimal(1).scaleb(-min_decimal_places)
    return (left / right).quantize(quantum, rounding=_ROUND_MODES[mode])


def _range_lookup(
    expr: RangeLookupExpr | BracketFoldExpr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> Decimal:
    canon = env.canon["range_lookup"]["spec"]
    param = parameter_unversioned(env.parameters, expr.table_id, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, expr.table_id, env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [expr.table_id])
        raise EvalBlocked(BLOCK_ABSENT, [expr.table_id])
    access.parameter_versions.add((expr.table_id, str(param["version"])))
    key = read(expr.key, env, access)
    value = _as_decimal(read(expr.value, env, access))
    for row in _lookup_rows(param, str(key)):
        lower = Decimal(row["lower"])
        upper = None if row.get("upper") is None else Decimal(row["upper"])
        if _in_band(value, lower, upper, canon["boundary"]):
            return _as_decimal(row["value"])
    if canon["on_miss"] == "zero":
        return Decimal(0)
    raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{expr.table_id}[{key}] @ {value}"])


def _bracket_fold(
    expr: RangeLookupExpr | BracketFoldExpr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> Decimal:
    canon = env.canon["bracket_fold"]["spec"]
    param = parameter_unversioned(env.parameters, expr.table_id, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, expr.table_id, env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [expr.table_id])
        raise EvalBlocked(BLOCK_ABSENT, [expr.table_id])
    access.parameter_versions.add((expr.table_id, str(param["version"])))
    key = read(expr.key, env, access)
    value = _as_decimal(read(expr.value, env, access))
    total = Decimal(0)
    for row in _lookup_rows(param, str(key)):
        lower = Decimal(row["lower"])
        upper = None if row.get("upper") is None else Decimal(row["upper"])
        if value <= lower:
            continue
        top = value if upper is None else min(value, upper)
        total += (top - lower) * Decimal(row["rate"])
    return total


def _eval_categorical_operand(
    expr: Expr, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = tree_evaluate,
) -> tuple[str, str]:
    if isinstance(expr, CategoryLiteralExpr):
        val = expr.value
        return _validate_categorical_value(expr.fact_type.id, val, env, expr.fact_type.version), val
    if isinstance(expr, RefExpr):
        val = read(expr, env, access)
        if expr.field is not None:
            # A field projection has no category declaration of its own.
            # Do not borrow the enclosing symbol's type in a categorical
            # comparison.
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
                [f"not a categorical expression: {_citizen(expr)}"],
            )
        fact_type_id, version = _categorical_ref_type(expr, env)
        versions = env.fact_type_versions.get(fact_type_id, frozenset())
        if (
            version is not None
            and version in versions
            and categorical_domain_key(fact_type_id, version) not in env.categorical_domains
            and len(versions) > 1
        ):
            # This ref's exact definition exists and is noncategorical. It
            # has no enum membership check, but its identity must not collapse
            # onto a categorical sibling that shares the id.
            return categorical_domain_key(fact_type_id, version), str(val)
        return _validate_ref_categorical_value(fact_type_id, str(val), env, version), str(val)
    raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"not a categorical expression: {_citizen(expr)}"])


def _citizen(value: Any) -> Any:
    """An operand as the citizen dict it parses from, keys sorted as content stores them.

    A categorical mismatch names its operand; the record keeps the citizen's
    form, not the node's. A value the parser normalized prints normalized
    (an integral ``min_decimal_places`` of ``2.0`` prints as ``2``).
    """
    if isinstance(value, ExactPin):
        return {"id": value.id, "version": value.version}
    if isinstance(value, tuple):
        return [_citizen(item) for item in value]
    if not isinstance(value, Node):
        return value
    out: dict[str, Any] = {"op": value.op}
    for field in fields(value):  # type: ignore[arg-type]
        name, item = field.name, getattr(value, field.name)
        if name == "has_key" or (name == "key" and isinstance(value, ParameterExpr) and not value.has_key):
            continue
        if item is None and (isinstance(value, RefExpr | CollectExpr)):
            continue  # an absent ``field`` / ``source_set``
        if name == "missing" and isinstance(value, BlockExpr) and not item:
            continue
        if isinstance(value, ChooseExpr) and name == "otherwise":
            name = "else"
        if isinstance(value, LinkCoverageExpr) and name == "empty_parameter":
            name, item = "empty", {"parameter": _citizen(item)}
        out[name] = _citizen(item)
    return dict(sorted(out.items()))
