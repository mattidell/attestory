"""The expression evaluator entry point and its dispatch."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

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


_LATER_REF_SKIP_OPS = frozenset({"choose", "conditional_dependency_set"})


def _walk_unconditional(node: Any, visit: Any) -> None:
    """Walk an expression, not entering ``choose`` or ``conditional_dependency_set``."""
    if isinstance(node, list):
        for item in node:
            _walk_unconditional(item, visit)
        return
    if not isinstance(node, dict):
        return
    op = node.get("op")
    if isinstance(op, str) and op in _LATER_REF_SKIP_OPS:
        return
    visit(node)
    for value in node.values():
        if isinstance(value, (dict, list)):
            _walk_unconditional(value, visit)


def _compared_set_has_member(arm: Any, env: Environment) -> bool:
    found = False

    def visit(node: dict[str, Any]) -> None:
        nonlocal found
        if found or node.get("op") != "count":
            return
        name = node.get("name")
        if isinstance(name, str) and env.sources.get(name):
            found = True

    _walk_unconditional(arm, visit)
    return found


def _unconditional_ref_names(nodes: list[Any]) -> list[str]:
    names: list[str] = []

    def visit(node: dict[str, Any]) -> None:
        name = node.get("name")
        if node.get("op") == "ref" and isinstance(name, str) and name not in names:
            names.append(name)

    for node in nodes:
        _walk_unconditional(node, visit)
    return names


def _any_recording_later_refs(expr: dict[str, Any], env: Environment, access: AccessLog) -> bool:
    """``any``, and when a count blocks with a member present, keep later-arm refs.

    The boolean result matches the short-circuiting ``any``. The exception's
    missing list also names the later refs. ``later_refs`` is only those
    additions, so a caller can tell them from the count's own family.
    """
    args = expr["args"]
    for index, arm in enumerate(args):
        try:
            if bool(evaluate(arm, env, access)):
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


def evaluate(
    expr: Any, env: Environment, access: AccessLog, *,
    read: Callable[[Any, Environment, AccessLog], Any] | None = None,
) -> Any:
    """Evaluate while retaining the exact type of a category-producing node."""
    value = _evaluate(expr, env, access, evaluate if read is None else read)
    result_type: tuple[str, str] | None = None
    if isinstance(expr, dict):
        op = expr.get("op")
        if op == "category_literal":
            pin = expr.get("fact_type")
            if isinstance(pin, dict) and isinstance(pin.get("id"), str) and isinstance(pin.get("version"), str):
                result_type = (pin["id"], pin["version"])
                _validate_categorical_value(pin["id"], str(expr.get("value")), env, pin["version"])
        elif op == "ref":
            # A field projection is a new scalar value, not the category of
            # the enclosing finding. Direct refs to supplied inputs and
            # defaults use their exact binding type when no derived result
            # type has been recorded.
            if expr.get("field") is None:
                name = str(expr.get("name"))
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
        elif op == "choose":
            result_type = access.result_fact_type
    access.result_fact_type = result_type
    return value


def _evaluate(
    expr: Any, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any],
) -> Any:
    """Evaluate one expression node. Scalars are literals; objects are ops."""
    if not isinstance(expr, dict):
        return expr  # string/number/bool/null literal

    op = expr["op"]

    if op == "ref":
        access.refs.add(expr["name"])
        if expr["name"] not in env.symbols:
            raise EvalBlocked(BLOCK_ABSENT, [expr["name"]])
        val = env.symbols[expr["name"]]
        field = expr.get("field")
        if field is not None:
            # ADR-0067 Decision 2: a `field` selector resolves to
            # finding.value[field] off the currently bound finding, then
            # flows through the existing scalar path. Fail closed — never a
            # silent None/zero — if the bound value is not an object or the
            # named property is absent at runtime.
            if not isinstance(val, dict) or field not in val:
                raise EvalBlocked(BLOCK_INVALID, [f"{expr['name']}.{field}"])
            return val[field]
        fact_type_id = env.symbol_fact_types.get(expr["name"])
        if fact_type_id is not None:
            produced_type = env.symbol_result_fact_types.get(expr["name"])
            version: str | None
            if produced_type is not None:
                fact_type_id = produced_type[0]
                version = produced_type[1]
            else:
                version = env.symbol_fact_versions.get(expr["name"])
            _validate_ref_categorical_value(
                fact_type_id, str(val), env, version,
            )
        return val

    if op == "collect":
        name = expr["name"]
        declared = _declared_subject_values(name, env, access)
        if declared is not None:
            return [_as_decimal(value) for value in declared]
        access.collects.add(name)
        rows = env.sources.get(name, [])
        if not rows:
            # Two-layer source-set closure (ADR-0006 decision 8, Track 4 note):
            # an empty set is zero only if the artifact declared a source set
            # AND that set is asserted complete. Otherwise, block.
            source_set = expr.get("source_set")
            if source_set is None or source_set not in env.closed_sets:
                raise EvalBlocked(BLOCK_CLOSURE, [source_set or name])
            access.closure_reads.add(source_set)
            return []
        return [_as_decimal(v) for v in rows]

    if op == "bound_sources":
        # ADR-0074 Decision 2f/2g: read only env.bound_sources; never
        # env.sources; never access.collects. Missing or empty raises
        # DEPENDENCY_ABSENT (not a manufactured zero, not SOURCE_SET_UNCLOSED).
        name = expr["name"]
        access.bound_source_names.add(name)
        rows = env.bound_sources.get(name, [])
        if not rows:
            raise EvalBlocked(BLOCK_ABSENT, [name])
        return [_as_decimal(v) for v in rows]

    if op == "count":
        name = expr["name"]
        declared = _declared_subject_values(name, env, access)
        if declared is not None:
            return len(declared)
        access.collects.add(name)
        rows = env.sources.get(name, [])
        source_set = expr["source_set"]
        if source_set not in env.closed_sets:
            blocked = EvalBlocked(BLOCK_CLOSURE, [source_set])
            blocked.from_count = True
            raise blocked
        access.closure_reads.add(source_set)
        return len(rows)

    if op == "block":
        blocked = EvalBlocked(expr["code"], list(expr.get("missing", [])))
        blocked.from_declaring_block = True
        raise blocked

    if op == "parameter":
        param_id = expr["parameter_id"]
        access.parameters.add(param_id)
        param = parameter_unversioned(env.parameters, param_id, env.parameter_index)
        if param is None:
            if parameter_version_count(env.parameters, param_id, env.parameter_index) > 1:
                raise EvalBlocked(BLOCK_INVALID, [param_id])
            raise EvalBlocked(BLOCK_ABSENT, [param_id])
        access.parameter_versions.add((param_id, str(param["version"])))
        values = param["values"]
        if "key" in expr:
            key = read(expr["key"], env, access)
            if not isinstance(values, dict) or key not in values:
                raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{expr['parameter_id']}[{key!r}]"])
            return _as_decimal(values[key])
        return _as_decimal(values)

    if op == "add":
        return sum((_as_decimal(v) for v in _flatten(evaluate_args(expr["args"], env, access, read))), Decimal(0))

    if op == "subtract":
        return _as_decimal(read(expr["left"], env, access)) - _as_decimal(read(expr["right"], env, access))

    if op == "multiply":
        return _as_decimal(read(expr["left"], env, access)) * _as_decimal(read(expr["right"], env, access))

    if op == "divide":
        return _divide(expr, env, access, read)

    if op == "max":
        return max(_as_decimal(v) for v in _flatten(evaluate_args(expr["args"], env, access, read)))

    if op == "compare":
        left = _as_decimal(read(expr["left"], env, access))
        right = _as_decimal(read(expr["right"], env, access))
        return _compare(left, right, expr["cmp"])

    if op == "date_compare":
        return _date_compare(expr, env, access, read)

    if op == "all":
        return all(bool(read(a, env, access)) for a in expr["args"])

    if op == "any":
        if env.record_later_any_refs:
            return _any_recording_later_refs(expr, env, access)
        return any(bool(read(a, env, access)) for a in expr["args"])

    if op == "not":
        return not bool(read(expr["value"], env, access))

    if op == "choose":
        branch = "then" if bool(read(expr["when"], env, access)) else "else"
        return read(expr[branch], env, access)

    if op == "round":
        access.operations.add("round")
        return _round(expr, env, access, read)

    if op == "range_lookup":
        access.operations.add("range_lookup")
        access.tables.add(expr["table_id"])
        return _range_lookup(expr, env, access, read)

    if op == "bracket_fold":
        access.operations.add("bracket_fold")
        access.tables.add(expr["table_id"])
        return _bracket_fold(expr, env, access, read)

    if op == "require_closed":
        source_set = expr["source_set"]
        if source_set not in env.closed_sets:
            raise EvalBlocked(BLOCK_CLOSURE, [source_set])
        access.closure_reads.add(source_set)
        return True

    if op == "categorical_compare":
        left_domain, left_val = _eval_categorical_operand(expr["left"], env, access, read)
        right_domain, right_val = _eval_categorical_operand(expr["right"], env, access, read)
        if left_domain != right_domain:
            raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{left_domain} != {right_domain}"])
        return left_val == right_val if expr["cmp"] == "eq" else left_val != right_val

    if op == "category_literal":
        return expr["value"]

    if op == "collect_categorical_all_equal":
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
        name = expr["name"]
        declared = _declared_subject_values(name, env, access)
        if declared is not None:
            rows = declared
        else:
            access.collects.add(name)
            rows = env.sources.get(name, [])
        if not rows:
            raise EvalBlocked(BLOCK_ABSENT, [name])
        expected_domain, expected_val = _eval_categorical_operand(expr["value"], env, access, read)
        enum = env.categorical_domains.get(expected_domain)
        for row in rows:
            if enum is not None and row not in enum:
                raise EvalBlocked(BLOCK_INVALID, [row])
        return all(row == expected_val for row in rows)

    if op == "conditional_dependency_set":
        # ADR-0037: the condition is an ordinary evaluated input.  Only a
        # true condition activates members; inactive members are not read and
        # therefore cannot be named or pinned.  Evaluate every active member
        # so one dependency-absence disposition can honestly name the complete
        # declared list, while retaining the ordinary propagation of every
        # non-absence evaluator failure.
        if not bool(read(expr["condition"], env, access)):
            return True
        absent: list[str] = []
        for member in expr["members"]:
            try:
                read(member, env, access)
            except EvalBlocked as exc:
                if exc.category != BLOCK_ABSENT:
                    raise
                absent.extend(exc.missing)
        if absent:
            raise EvalBlocked(BLOCK_ABSENT, absent)
        return True

    if op == "link_coverage":
        return _link_coverage(expr, env, access)
    if op == "link_count":
        return _link_count(expr, env, access)
    if op == "shared_key_count":
        return _shared_key_count(expr, env, access)
    if op == "require_paired":
        return _require_paired(expr, env, access)

    raise EvalBlocked(BLOCK_INVALID, [f"unknown op survived schema: {op}"])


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
