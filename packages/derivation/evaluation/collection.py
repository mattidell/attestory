"""Cause collection over a blocked expression tree."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, DecimalException
from typing import Any

from packages.derivation.evaluation.categories import (
    _declared_domain,
    _declared_enum,
)
from packages.derivation.evaluation.core import (
    evaluate,
    operands,
)
from packages.derivation.evaluation.environment import (
    AccessLog,
    BLOCK_ABSENT,
    BLOCK_CLOSURE,
    Environment,
    EvalBlocked,
    _as_decimal,
)
from packages.derivation.rule_ast import Expr, Node, parse_expr
from packages.derivation.rule_ast.nodes import (
    AddExpr,
    AllExpr,
    AnyExpr,
    BracketFoldExpr,
    CategoricalCompareExpr,
    ChooseExpr,
    CompareExpr,
    ConditionalDependencySetExpr,
    DivideExpr,
    MaxExpr,
    MultiplyExpr,
    NotExpr,
    RangeLookupExpr,
    RefExpr,
    RequireClosedExpr,
    RequirePairedExpr,
    SubtractExpr,
)


class _Unsettled:
    """A node the engine blocks on. Never a computed value."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return self.name


# The node blocks and its answer could go either way.
_UNKNOWN = _Unsettled("UNKNOWN")

# The node blocks, but once answered it can only be true: a blocked
# ``require_closed``, ``require_paired`` or ``conditional_dependency_set``, or
# an ``all`` / ``any`` that such an answer settles to true.
_PENDING = _Unsettled("PENDING")

_ONLY_TRUE_NODES = (RequireClosedExpr, RequirePairedExpr)

# Only an absent input or an unclosed family is a cause a blocked row names.
# Other categories still block the node, but their names are not questions.
_COLLECTED_CATEGORIES = frozenset({BLOCK_ABSENT, BLOCK_CLOSURE})


@dataclass(frozen=True)
class CollectedCauses:
    """What :func:`collect_unconditional_causes` found in one expression.

    ``state`` is ``"value"`` when the engine computes ``value``, ``"pending"``
    when the expression blocks with a determined result, and ``"unknown"``
    when a blocked expression has no determined result. The legacy
    collector only recognizes pending true and leaves ``value`` empty for it.
    ``names`` are the absent
    inputs and unclosed families the engine reaches whatever the unanswered
    inputs are, once each, in evaluation order.
    """

    state: str
    value: Any
    names: tuple[str, ...]


def _unsettled(value: Any) -> bool:
    return value is _UNKNOWN or value is _PENDING


def _collect(expr: Expr | Node, env: Environment, access: AccessLog, reached: bool, out: list[str]) -> Any:
    """Evaluate like ``evaluate`` but keep going past every blocking node.

    ``reached`` is true while the engine reaches this node whatever the
    unanswered inputs turn out to be. Only then are its causes named. Leaves
    are evaluated by ``evaluate`` itself, so a computed value is the engine's.
    """
    if not isinstance(expr, Node):
        return expr
    if isinstance(expr, AllExpr):
        uncertain = pending = False
        for arm in expr.args:
            value = _collect(arm, env, access, reached and not uncertain, out)
            if value is _UNKNOWN:
                uncertain = True
            elif value is _PENDING:
                pending = True
            elif not value:
                return _UNKNOWN if (uncertain or pending) else False
        if uncertain:
            return _UNKNOWN
        return _PENDING if pending else True
    if isinstance(expr, AnyExpr):
        # The engine short-circuits at the first arm that blocks. An arm that
        # can only settle to true ends the ``any`` once answered, so the
        # ``any`` can only settle to true too and later arms are never read.
        uncertain = False
        for arm in expr.args:
            value = _collect(arm, env, access, reached and not uncertain, out)
            if value is _UNKNOWN:
                uncertain = True
            elif value is _PENDING:
                return _PENDING
            elif value:
                return _PENDING if uncertain else True
        return _UNKNOWN if uncertain else False
    if isinstance(expr, ChooseExpr):
        condition = _collect(expr.when, env, access, reached, out)
        if condition is _UNKNOWN:
            _collect(expr.then, env, access, False, out)
            _collect(expr.otherwise, env, access, False, out)
            return _UNKNOWN
        if condition is _PENDING:
            _collect(expr.then, env, access, reached, out)
            return _UNKNOWN
        return _collect(expr.then if condition else expr.otherwise, env, access, reached, out)
    if isinstance(expr, ConditionalDependencySetExpr):
        condition = _collect(expr.condition, env, access, reached, out)
        if condition is _UNKNOWN:
            for member in expr.members:
                _collect(member, env, access, False, out)
            return _PENDING
        if condition is not _PENDING and not condition:
            return True
        values = [_collect(member, env, access, reached, out) for member in expr.members]
        if condition is _PENDING or any(_unsettled(value) for value in values):
            return _PENDING
        return True
    unsettled = False
    for child in operands(expr):
        if _unsettled(_collect(child, env, access, reached, out)):
            unsettled = True
    if unsettled:
        return _UNKNOWN
    try:
        return evaluate(expr, env, access)
    except EvalBlocked as exc:
        if reached and exc.category in _COLLECTED_CATEGORIES:
            for name in exc.missing:
                if isinstance(name, str) and name not in out:
                    out.append(name)
        return _PENDING if isinstance(expr, _ONLY_TRUE_NODES) else _UNKNOWN


@dataclass(frozen=True)
class _Deferred:
    """A blocked expression with a fixed value on successful completion."""

    value: Any


# A possible failure cannot be bypassed to infer the result of a parent.
_MAY_FAIL = _Unsettled("MAY_FAIL")

_FAILED = _Unsettled("FAILED")


class _Alternatives(_Unsettled):
    """Known values of an unanswered choice that has no failing branch."""

    def __init__(self, left: Any, right: Any) -> None:
        super().__init__("ALTERNATIVES")
        self.values = (left, right)


def _same_representation(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, Decimal) and isinstance(right, Decimal):
        return left.as_tuple() == right.as_tuple()
    if isinstance(left, float) and isinstance(right, float):
        return left.hex() == right.hex()
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_representation(a, b) for a, b in zip(left, right))
    return left is None or (isinstance(left, (bool, int, str)) and left == right)


def _determined(result: Any) -> Any:
    return result.value if isinstance(result, _Deferred) else result


class _IndeterminateOperand(Exception):
    """Stop the ordinary operator before it uses an unknown operand."""

    def __init__(self, result: _Unsettled) -> None:
        self.result = result


_NUMERIC_LEFT_NODES = (SubtractExpr, MultiplyExpr, DivideExpr, CompareExpr)

# Table operators read both operands before validating either one.
_TABLE_NODES = (RangeLookupExpr, BracketFoldExpr)


def _collect_decided(
    expr: Expr | Node, env: Environment, access: AccessLog, names: list[str] | None,
) -> Any:
    if not isinstance(expr, Node):
        return expr

    if isinstance(expr, AllExpr | AnyExpr):
        stop = isinstance(expr, AnyExpr)
        unknown = deferred = False
        for arm in expr.args:
            result = _collect_decided(arm, env, access, None if unknown else names)
            value = _determined(result)
            if value is _FAILED:
                return _MAY_FAIL if unknown else _FAILED
            if value is _MAY_FAIL:
                return _MAY_FAIL
            if isinstance(value, _Unsettled):
                unknown = True
            elif bool(value) == stop:
                return _Deferred(stop) if unknown or deferred or isinstance(result, _Deferred) else stop
            elif isinstance(result, _Deferred):
                deferred = True
        if unknown:
            return _UNKNOWN
        return _Deferred(not stop) if deferred else not stop

    if isinstance(expr, ChooseExpr):
        condition = _collect_decided(expr.when, env, access, names)
        decision = _determined(condition)
        if decision is _FAILED or decision is _MAY_FAIL:
            return decision
        if isinstance(decision, _Unsettled):
            left = _determined(_collect_decided(expr.then, env, access, None))
            right = _determined(_collect_decided(expr.otherwise, env, access, None))
            if any(value is _FAILED or value is _MAY_FAIL for value in (left, right)):
                return _MAY_FAIL
            if isinstance(left, _Unsettled) or isinstance(right, _Unsettled):
                return _UNKNOWN
            return _Deferred(left) if _same_representation(left, right) else _Alternatives(left, right)
        branch = expr.then if decision else expr.otherwise
        result = _collect_decided(branch, env, access, names)
        if isinstance(condition, _Deferred) and not isinstance(result, _Unsettled):
            return _Deferred(_determined(result))
        return result

    if isinstance(expr, ConditionalDependencySetExpr):
        condition = _collect_decided(expr.condition, env, access, names)
        decision = _determined(condition)
        if decision is _FAILED or decision is _MAY_FAIL:
            return decision
        if isinstance(decision, _Unsettled):
            for member in expr.members:
                result = _collect_decided(member, env, access, None)
                if result is _FAILED or result is _MAY_FAIL:
                    return _MAY_FAIL
            return _Deferred(True)
        deferred = isinstance(condition, _Deferred)
        if decision:
            for member in expr.members:
                result = _collect_decided(member, env, access, names)
                if result is _FAILED or result is _MAY_FAIL:
                    return result
                deferred |= isinstance(result, (_Unsettled, _Deferred))
        return _Deferred(True) if deferred else True

    return _collect_operation(expr, env, access, names)


def _collect_operation(
    expr: Node, env: Environment, access: AccessLog, names: list[str] | None,
) -> Any:
    """Reuse the evaluator's operand order, validation and operation semantics."""
    eager_reads = 1
    if isinstance(expr, AddExpr | MaxExpr):
        eager_reads = len(expr.args)
    elif isinstance(expr, _TABLE_NODES):
        eager_reads = 2
    unknown = deferred = sampled_enum = False
    reads = 0

    def read(operand: Expr, env: Environment, access: AccessLog) -> Any:
        nonlocal reads, unknown, deferred, sampled_enum
        reads += 1
        result = _collect_decided(operand, env, access, names)
        value = _determined(result)
        if value is _FAILED or value is _MAY_FAIL:
            raise _IndeterminateOperand(value)
        if reads == 1 and isinstance(value, _Unsettled):
            if isinstance(expr, _NUMERIC_LEFT_NODES) and isinstance(value, _Alternatives):
                # The ordinary evaluator validates the left before it reads
                # the right. Prove that step for every possible left value.
                try:
                    for alternative in value.values:
                        _as_decimal(alternative)
                except EvalBlocked:
                    raise _IndeterminateOperand(_MAY_FAIL) from None
                _collect_decided(expr.right, env, access, names)
        if isinstance(expr, CategoricalCompareExpr) and value is _UNKNOWN:
            enum = _declared_enum(operand, env) if isinstance(operand, RefExpr) else None
            if enum:
                # Membership and domain checks behave the same for every
                # admitted member. Run those checks with an actual member
                # and discard the resulting comparison.
                sampled_enum = True
                return enum[0]
        unknown |= isinstance(value, _Unsettled)
        if unknown and reads >= eager_reads:
            raise _IndeterminateOperand(_UNKNOWN if isinstance(expr, NotExpr) else _MAY_FAIL)
        deferred |= isinstance(result, _Deferred)
        # Eager reads carry unresolved values only until the last operand.
        # The callback unwinds before the operator can use any of them.
        return value

    try:
        value = evaluate(expr, env, access, read=read)
    except _IndeterminateOperand as exc:
        return exc.result
    except EvalBlocked as exc:
        if exc.category not in _COLLECTED_CATEGORIES:
            return _FAILED
        if names is not None and not deferred:
            for name in exc.missing:
                if isinstance(name, str) and name not in names:
                    names.append(name)
        if exc.from_declaring_block:
            return _FAILED
        if isinstance(expr, _ONLY_TRUE_NODES):
            return _Deferred(True)
        if isinstance(expr, RefExpr) and expr.field is None:
            domain = _declared_domain(expr, env)
            if domain is not None and not all(isinstance(member, str) for member in domain):
                # A non-string member answer fails its own validation.
                return _MAY_FAIL
            return _UNKNOWN
        return _MAY_FAIL
    except DecimalException:
        return _FAILED
    except ValueError:
        if not isinstance(expr, MaxExpr):
            raise
        return _FAILED
    if sampled_enum:
        return _UNKNOWN
    return _Deferred(value) if deferred else value


def collect_decided_causes(expr: Expr | dict[str, Any], env: Environment) -> CollectedCauses:
    """Collect causes through results determined on successful completion.

    A dict, from a caller outside the runner, is parsed first.
    """
    names: list[str] = []
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    result = _collect_decided(node, env, AccessLog(), names)
    if isinstance(result, _Unsettled):
        return CollectedCauses("unknown", None, tuple(names))
    if isinstance(result, _Deferred):
        return CollectedCauses("pending", result.value, tuple(names))
    return CollectedCauses("value", result, tuple(names))


def collect_unconditional_causes(expr: Expr | dict[str, Any], env: Environment) -> CollectedCauses:
    """The causes ``expr`` blocks on that no unanswered input can steer away.

    A collecting evaluation beside :func:`evaluate`, which stops at the first
    cause. This one keeps going and names each absent input and unclosed
    family the engine reaches whatever the unanswered inputs turn out to be.
    A cause behind an unknown guard, an unknown ``choose`` or
    ``conditional_dependency_set`` condition, or a later ``all`` / ``any``
    arm after an unknown arm is not named: it waits for that answer. It reads
    through its own ``AccessLog``, so no caller's pins change. A dict is
    parsed first.
    """
    names: list[str] = []
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    value = _collect(node, env, AccessLog(), True, names)
    if value is _UNKNOWN:
        state = "unknown"
    elif value is _PENDING:
        state = "pending"
    else:
        state = "value"
    return CollectedCauses(state=state, value=None if _unsettled(value) else value, names=tuple(names))
