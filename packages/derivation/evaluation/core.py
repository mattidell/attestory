"""The expression evaluator entry point and its dispatch on node type."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Iterator, Mapping

from packages.derivation.evaluation.categories import (
    _validate_categorical_value,
    _validate_ref_categorical_value,
)
from packages.derivation.evaluation.coverage import (
    _link_count,
    _link_coverage,
    _require_paired,
    _shared_key_count,
)
from packages.derivation.evaluation.environment import (
    AccessLog,
    BLOCK_ABSENT,
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    BLOCK_CLOSURE,
    BLOCK_INVALID,
    BLOCK_LOOKUP_MISS,
    Environment,
    EvalBlocked,
    _as_decimal,
    _declared_subject_values,
    categorical_domain_key,
    parameter_unversioned,
    parameter_version_count,
)
from packages.derivation.rule_ast import Expr, Node, parse_expr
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
    CompareExpr,
    ConditionalDependencySetExpr,
    CountExpr,
    DateCompareExpr,
    DivideExpr,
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
from packages.derivation.rule_ast.symbols import children

# How an operation reads one operand. The ordinary reader is ``evaluate``;
# the decided-cause collector passes its own.
Read = Callable[[Expr, Environment, AccessLog], Any]


def operands(node: Node) -> Iterator[Node]:
    """Child nodes in the order the evaluator reads them.

    That is field order, except that ``round`` reads ``mode`` before
    ``value``. It is also the citizens' sorted key order, which the dict
    walkers this replaced followed.
    """
    if isinstance(node, RoundExpr):
        yield from (child for child in (node.mode, node.value) if isinstance(child, Node))
    else:
        yield from children(node)


def _walk_unconditional(node: Expr | Node) -> Iterator[Node]:
    """Walk an expression, not entering ``choose`` or ``conditional_dependency_set``."""
    if not isinstance(node, Node) or isinstance(node, ChooseExpr | ConditionalDependencySetExpr):
        return
    yield node
    for child in operands(node):
        yield from _walk_unconditional(child)


def _compared_set_has_member(arm: Expr, env: Environment) -> bool:
    return any(
        isinstance(node, CountExpr) and bool(env.sources.get(node.name))
        for node in _walk_unconditional(arm)
    )


def _unconditional_ref_names(nodes: tuple[Expr, ...]) -> list[str]:
    names: list[str] = []
    for root in nodes:
        for node in _walk_unconditional(root):
            if isinstance(node, RefExpr) and node.name not in names:
                names.append(node.name)
    return names


def _any_recording_later_refs(expr: AnyExpr, env: Environment, access: AccessLog) -> bool:
    """``any``, and when a count blocks with a member present, keep later-arm refs.

    The boolean result matches the short-circuiting ``any``. The exception's
    missing list also names the later refs. ``later_refs`` is only those
    additions, so a caller can tell them from the count's own family.
    """
    args = expr.args
    for index, arm in enumerate(args):
        try:
            if bool(tree_evaluate(arm, env, access)):
                return True
        except EvalBlocked as exc:
            if exc.category == BLOCK_CLOSURE and exc.from_count and _compared_set_has_member(arm, env):
                later = _unconditional_ref_names(args[index + 1 :])
                if later or exc.later_refs:
                    merged_missing = list(exc.missing)
                    merged_later = list(exc.later_refs)
                    for name in later:
                        if name not in merged_later:
                            merged_later.append(name)
                        if name not in merged_missing:
                            merged_missing.append(name)
                    raised = EvalBlocked(exc.category, merged_missing)
                    raised.from_count = True
                    raised.from_declaring_block = exc.from_declaring_block
                    raised.later_refs = merged_later
                    raise raised from None
            raise
    return False


def tree_evaluate(
    expr: Expr | Node | dict[str, Any], env: Environment, access: AccessLog, *,
    read: Read | None = None,
) -> Any:
    """Evaluate while retaining the exact type of a category-producing node.

    The runner passes parsed nodes. A dict, from a caller outside the runner,
    is parsed first. This tree walk is the reference semantics; ``evaluate``
    is this function unless ``ATTESTORY_EVAL`` selects the bytecode VM
    (``vm.py``).
    """
    node = parse_expr(expr) if isinstance(expr, dict) else expr
    if not isinstance(node, Node):
        access.result_fact_type = None
        return node  # string/number/bool/null literal
    value = _HANDLERS[type(node)](node, env, access, tree_evaluate if read is None else read)
    result_type: tuple[str, str] | None = None
    if isinstance(node, CategoryLiteralExpr):
        pin = node.fact_type
        result_type = (pin.id, pin.version)
        _validate_categorical_value(pin.id, node.value, env, pin.version)
    elif isinstance(node, RefExpr):
        # A field projection is a new scalar value, not the category of
        # the enclosing finding. Direct refs to supplied inputs and
        # defaults use their exact binding type when no derived result
        # type has been recorded.
        if node.field is None:
            name = node.name
            result_type = env.symbol_result_fact_types.get(name)
            if result_type is None:
                fact_type_id = env.symbol_fact_types.get(name)
                fact_type_version = env.symbol_fact_versions.get(name)
                if (
                    fact_type_id is not None
                    and fact_type_version is not None
                    and categorical_domain_key(fact_type_id, fact_type_version)
                    in env.categorical_domains
                ):
                    result_type = (fact_type_id, fact_type_version)
    elif isinstance(node, ChooseExpr):
        result_type = access.result_fact_type
    access.result_fact_type = result_type
    return value


def _ref(expr: RefExpr, env: Environment, access: AccessLog, read: Read) -> Any:
    access.refs.add(expr.name)
    if expr.name not in env.symbols:
        raise EvalBlocked(BLOCK_ABSENT, [expr.name])
    val = env.symbols[expr.name]
    field = expr.field
    if field is not None:
        # ADR-0067 Decision 2: a `field` selector resolves to
        # finding.value[field] off the currently bound finding, then
        # flows through the existing scalar path. Fail closed — never a
        # silent None/zero — if the bound value is not an object or the
        # named property is absent at runtime.
        if not isinstance(val, dict) or field not in val:
            raise EvalBlocked(BLOCK_INVALID, [f"{expr.name}.{field}"])
        return val[field]
    fact_type_id = env.symbol_fact_types.get(expr.name)
    if fact_type_id is not None:
        produced_type = env.symbol_result_fact_types.get(expr.name)
        version: str | None
        if produced_type is not None:
            fact_type_id = produced_type[0]
            version = produced_type[1]
        else:
            version = env.symbol_fact_versions.get(expr.name)
        _validate_ref_categorical_value(
            fact_type_id, str(val), env, version,
        )
    return val


def _collect(expr: CollectExpr, env: Environment, access: AccessLog, read: Read) -> list[Decimal]:
    name = expr.name
    declared = _declared_subject_values(name, env, access)
    if declared is not None:
        return [_as_decimal(value) for value in declared]
    access.collects.add(name)
    rows = env.sources.get(name, [])
    if not rows:
        # Two-layer source-set closure (ADR-0006 decision 8, Track 4 note):
        # an empty set is zero only if the artifact declared a source set
        # AND that set is asserted complete. Otherwise, block.
        source_set = expr.source_set
        if source_set is None or source_set not in env.closed_sets:
            raise EvalBlocked(BLOCK_CLOSURE, [source_set or name])
        access.closure_reads.add(source_set)
        return []
    return [_as_decimal(v) for v in rows]


def _bound_sources(expr: BoundSourcesExpr, env: Environment, access: AccessLog, read: Read) -> list[Decimal]:
    # ADR-0074 Decision 2f/2g: read only env.bound_sources; never
    # env.sources; never access.collects. Missing or empty raises
    # DEPENDENCY_ABSENT (not a manufactured zero, not SOURCE_SET_UNCLOSED).
    name = expr.name
    access.bound_source_names.add(name)
    rows = env.bound_sources.get(name, [])
    if not rows:
        raise EvalBlocked(BLOCK_ABSENT, [name])
    return [_as_decimal(v) for v in rows]


def _count(expr: CountExpr, env: Environment, access: AccessLog, read: Read) -> int:
    name = expr.name
    declared = _declared_subject_values(name, env, access)
    if declared is not None:
        return len(declared)
    access.collects.add(name)
    rows = env.sources.get(name, [])
    source_set = expr.source_set
    if source_set not in env.closed_sets:
        blocked = EvalBlocked(BLOCK_CLOSURE, [source_set])
        blocked.from_count = True
        raise blocked
    access.closure_reads.add(source_set)
    return len(rows)


def _block(expr: BlockExpr, env: Environment, access: AccessLog, read: Read) -> Any:
    blocked = EvalBlocked(expr.code, list(expr.missing))
    blocked.from_declaring_block = True
    raise blocked


def _parameter(expr: ParameterExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    param_id = expr.parameter_id
    access.parameters.add(param_id)
    param = parameter_unversioned(env.parameters, param_id, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, param_id, env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [param_id])
        raise EvalBlocked(BLOCK_ABSENT, [param_id])
    access.parameter_versions.add((param_id, str(param["version"])))
    values = param["values"]
    if expr.has_key:
        key = read(expr.key, env, access)
        if not isinstance(values, dict) or key not in values:
            raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{expr.parameter_id}[{key!r}]"])
        return _as_decimal(values[key])
    return _as_decimal(values)


def _add(expr: AddExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return sum((_as_decimal(v) for v in _flatten(evaluate_args(expr.args, env, access, read))), Decimal(0))


def _subtract(expr: SubtractExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return _as_decimal(read(expr.left, env, access)) - _as_decimal(read(expr.right, env, access))


def _multiply(expr: MultiplyExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return _as_decimal(read(expr.left, env, access)) * _as_decimal(read(expr.right, env, access))


def _max(expr: MaxExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return max(_as_decimal(v) for v in _flatten(evaluate_args(expr.args, env, access, read)))


def _compare_op(expr: CompareExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    left = _as_decimal(read(expr.left, env, access))
    right = _as_decimal(read(expr.right, env, access))
    return _compare(left, right, expr.cmp)


def _all(expr: AllExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    return all(bool(read(a, env, access)) for a in expr.args)


def _any(expr: AnyExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    if env.record_later_any_refs:
        return _any_recording_later_refs(expr, env, access)
    return any(bool(read(a, env, access)) for a in expr.args)


def _not(expr: NotExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    return not bool(read(expr.value, env, access))


def _choose(expr: ChooseExpr, env: Environment, access: AccessLog, read: Read) -> Any:
    branch = expr.then if bool(read(expr.when, env, access)) else expr.otherwise
    return read(branch, env, access)


def _round_op(expr: RoundExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    access.operations.add("round")
    return _round(expr, env, access, read)


def _range_lookup_op(expr: RangeLookupExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    access.operations.add("range_lookup")
    access.tables.add(expr.table_id)
    return _range_lookup(expr, env, access, read)


def _bracket_fold_op(expr: BracketFoldExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    access.operations.add("bracket_fold")
    access.tables.add(expr.table_id)
    return _bracket_fold(expr, env, access, read)


def _require_closed(expr: RequireClosedExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    source_set = expr.source_set
    if source_set not in env.closed_sets:
        raise EvalBlocked(BLOCK_CLOSURE, [source_set])
    access.closure_reads.add(source_set)
    return True


def _categorical_compare(
    expr: CategoricalCompareExpr, env: Environment, access: AccessLog, read: Read,
) -> bool:
    left_domain, left_val = _eval_categorical_operand(expr.left, env, access, read)
    right_domain, right_val = _eval_categorical_operand(expr.right, env, access, read)
    if left_domain != right_domain:
        raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{left_domain} != {right_domain}"])
    return left_val == right_val if expr.cmp == "eq" else left_val != right_val


def _category_literal(expr: CategoryLiteralExpr, env: Environment, access: AccessLog, read: Read) -> str:
    return expr.value


def _collect_categorical_all_equal(
    expr: CollectCategoricalAllEqualExpr, env: Environment, access: AccessLog, read: Read,
) -> bool:
    # Additive (Form 1098-E Student Loan Interest Deduction milestone
    # Track 6b repair): the corpus's `collect` op force-coerces every
    # row to Decimal (`_as_decimal`), so it cannot read a categorical
    # "yes"/"no" per-member witness. This op mirrors `collect`'s own
    # raw-row read of ``env.sources`` (never `env.symbols` -- an
    # unkeyed multi-member fact type has no single symbol value to
    # read) but keeps rows as plain strings and tests every row against
    # one expected category, rather than summing. A universal
    # per-statement witness (e.g. "no member answers 'no'") is
    # expressed as one node instead of an unkeyed `ref` that
    # `packages/derivation/marshal.py` would otherwise have to pick a
    # single arbitrary current finding for.
    name = expr.name
    declared = _declared_subject_values(name, env, access)
    if declared is not None:
        rows = declared
    else:
        access.collects.add(name)
        rows = env.sources.get(name, [])
    if not rows:
        raise EvalBlocked(BLOCK_ABSENT, [name])
    expected_domain, expected_val = _eval_categorical_operand(expr.value, env, access, read)
    enum = env.categorical_domains.get(expected_domain)
    for row in rows:
        if enum is not None and row not in enum:
            raise EvalBlocked(BLOCK_INVALID, [row])
    return all(row == expected_val for row in rows)


def _conditional_dependency_set(
    expr: ConditionalDependencySetExpr, env: Environment, access: AccessLog, read: Read,
) -> bool:
    # ADR-0037: the condition is an ordinary evaluated input.  Only a
    # true condition activates members; inactive members are not read and
    # therefore cannot be named or pinned.  Evaluate every active member
    # so one dependency-absence disposition can honestly name the complete
    # declared list, while retaining the ordinary propagation of every
    # non-absence evaluator failure.
    if not bool(read(expr.condition, env, access)):
        return True
    absent: list[str] = []
    for member in expr.members:
        try:
            read(member, env, access)
        except EvalBlocked as exc:
            if exc.category != BLOCK_ABSENT:
                raise
            absent.extend(exc.missing)
    if absent:
        raise EvalBlocked(BLOCK_ABSENT, absent)
    return True


def _link_coverage_op(expr: LinkCoverageExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return _link_coverage(expr, env, access)


def _link_count_op(expr: LinkCountExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return _link_count(expr, env, access)


def _shared_key_count_op(expr: SharedKeyCountExpr, env: Environment, access: AccessLog, read: Read) -> Decimal:
    return _shared_key_count(expr, env, access)


def _require_paired_op(expr: RequirePairedExpr, env: Environment, access: AccessLog, read: Read) -> bool:
    return _require_paired(expr, env, access)


from packages.derivation.evaluation.operands import (  # noqa: E402
    _bracket_fold,
    _compare,
    _date_compare,
    _divide,
    _eval_categorical_operand,
    _flatten,
    _range_lookup,
    _round,
    evaluate_args,
)

# One handler per expression node type (the closed union in ``rule_ast``).
_HANDLERS: Mapping[type[Node], Callable[[Any, Environment, AccessLog, Read], Any]] = {
    RefExpr: _ref,
    CollectExpr: _collect,
    BoundSourcesExpr: _bound_sources,
    CountExpr: _count,
    BlockExpr: _block,
    ParameterExpr: _parameter,
    AddExpr: _add,
    SubtractExpr: _subtract,
    MultiplyExpr: _multiply,
    DivideExpr: _divide,
    MaxExpr: _max,
    CompareExpr: _compare_op,
    DateCompareExpr: _date_compare,
    AllExpr: _all,
    AnyExpr: _any,
    NotExpr: _not,
    ChooseExpr: _choose,
    RoundExpr: _round_op,
    RangeLookupExpr: _range_lookup_op,
    BracketFoldExpr: _bracket_fold_op,
    RequireClosedExpr: _require_closed,
    CategoricalCompareExpr: _categorical_compare,
    CategoryLiteralExpr: _category_literal,
    CollectCategoricalAllEqualExpr: _collect_categorical_all_equal,
    ConditionalDependencySetExpr: _conditional_dependency_set,
    LinkCoverageExpr: _link_coverage_op,
    LinkCountExpr: _link_count_op,
    SharedKeyCountExpr: _shared_key_count_op,
    RequirePairedExpr: _require_paired_op,
}

# ``ATTESTORY_EVAL`` is read once, here. Unset, ``evaluate`` is the walker
# itself, so the default path carries no switch.
from packages.derivation.evaluation.vm import Evaluate, selected_evaluate  # noqa: E402
from packages.derivation.evaluation_switch import eval_mode  # noqa: E402

evaluate: Evaluate = selected_evaluate(eval_mode())
