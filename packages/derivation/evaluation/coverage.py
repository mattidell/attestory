"""Link coverage, link count, shared-key count and pairing."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Sequence

from packages.derivation.evaluation.environment import (
    AccessLog,
    BLOCK_ABSENT,
    BLOCK_INVALID,
    Environment,
    EvalBlocked,
    KEYS_UNAVAILABLE,
    LINK_COVERAGE_KEYS_UNAVAILABLE,
    LINK_COVERAGE_SCOPE_UNBOUND,
    PairedSourceRow,
    _as_decimal,
    parameter_exact,
    parameter_version_count,
)
from packages.derivation.rule_ast.nodes import (
    LinkCountExpr,
    LinkCoverageExpr,
    RequirePairedExpr,
    SharedKeyCountExpr,
)


def _coverage_key_map(row: Any) -> dict[str, str] | None:
    """Name-to-value map of one source's structured keys, or None.

    Tuple order is not the comparison. ``fact_id`` is not read.
    """
    keys = getattr(row, "keys", None)
    if keys is None:
        return None
    return {str(name): str(value) for name, value in keys}


def _coverage_decimal(value: Any) -> Decimal | None:
    """A numeric reduction, or None. Booleans are not numbers."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int | float):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value)
        except Exception:
            return None
    return None


def _coverage_rows(slot: Any) -> list[tuple[Any, dict[str, str]]]:
    if slot == KEYS_UNAVAILABLE or not isinstance(slot, list):
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
    rows: list[tuple[Any, dict[str, str]]] = []
    for row in slot:
        key_map = _coverage_key_map(row)
        if key_map is None:
            raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
        rows.append((row, key_map))
    return rows


def _empty_coverage_parameter(expr: LinkCoverageExpr, env: Environment, access: AccessLog) -> Decimal:
    param_id = expr.empty_parameter.id
    param_version = expr.empty_parameter.version
    param = parameter_exact(env.parameters, param_id, param_version, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, param_id, env.parameter_index) > 0:
            raise EvalBlocked(BLOCK_INVALID, [param_id])
        raise EvalBlocked(BLOCK_ABSENT, [param_id])
    access.parameters.add(param_id)
    access.parameter_versions.add((param_id, str(param["version"])))
    return _as_decimal(param["values"])


def _link_coverage(expr: LinkCoverageExpr, env: Environment, access: AccessLog) -> Decimal:
    """One statement's reduction total, or a contained block.

    Fail-closed checks run in contract table order, before the three
    outcomes. The match is key-map equality. Rows are not dropped, not
    treated as zero, and not paired by ``fact_id``.
    """
    links_name = expr.links
    reductions_name = expr.reductions
    keyed = env.keyed_sources
    if links_name not in keyed or reductions_name not in keyed:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    links_slot = keyed[links_name]
    reductions_slot = keyed[reductions_name]
    if links_slot == KEYS_UNAVAILABLE or reductions_slot == KEYS_UNAVAILABLE:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])

    links = _coverage_rows(links_slot)
    reductions = _coverage_rows(reductions_slot)
    link_maps = [key_map for _row, key_map in links]

    orphan_ids = [
        str(row.finding_id)
        for row, key_map in reductions
        if key_map not in link_maps
    ]
    if orphan_ids:
        raise EvalBlocked(BLOCK_INVALID, sorted(orphan_ids))

    grouped: dict[frozenset[tuple[str, str]], list[str]] = {}
    for row, key_map in links:
        grouped.setdefault(frozenset(key_map.items()), []).append(str(row.finding_id))
    duplicate_ids = [
        finding_id
        for finding_ids in grouped.values()
        if len(finding_ids) > 1
        for finding_id in finding_ids
    ]
    if duplicate_ids:
        raise EvalBlocked(BLOCK_INVALID, sorted(duplicate_ids))

    multi_link_ids = [
        str(row.finding_id)
        for row, key_map in links
        if sum(1 for _reduction, reduction_map in reductions if reduction_map == key_map) >= 2
    ]
    if multi_link_ids:
        raise EvalBlocked(BLOCK_INVALID, sorted(multi_link_ids))

    uncovered: list[str] = []
    non_numeric: list[str] = []
    total = Decimal(0)
    covered_ids: list[str] = []
    for row, key_map in links:
        matches = [reduction for reduction, reduction_map in reductions if reduction_map == key_map]
        if not matches:
            uncovered.append(str(row.finding_id))
            continue
        number = _coverage_decimal(matches[0].value)
        if number is None:
            non_numeric.append(str(row.finding_id))
            continue
        total += number
        covered_ids.append(str(row.finding_id))
        covered_ids.append(str(matches[0].finding_id))
    if non_numeric:
        raise EvalBlocked(BLOCK_INVALID, sorted(non_numeric))
    if not links:
        return _empty_coverage_parameter(expr, env, access)
    if uncovered:
        access.link_coverage_findings.update(uncovered)
        raise EvalBlocked(BLOCK_INVALID, sorted(uncovered))
    access.link_coverage_findings.update(covered_ids)
    return total


def _link_count(expr: LinkCountExpr, env: Environment, access: AccessLog) -> Decimal:
    """Count the current joined link rows for this subject, or block."""
    links_name = expr.links
    keyed = env.keyed_sources
    if links_name not in keyed:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    slot = keyed[links_name]
    if slot == KEYS_UNAVAILABLE:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
    rows = _coverage_rows(slot)
    access.link_count_findings.update(str(row.finding_id) for row, _keys in rows)
    return Decimal(len(rows))


def _shared_key_count(expr: SharedKeyCountExpr, env: Environment, access: AccessLog) -> Decimal:
    """Count current rows of ``fact_type`` that agree with the subject on ``key``.

    ADR 0077 Part 1. Reads no values. The result is a number, a block on a
    bad counted row (``missing`` names that row's finding id, and the row is
    pinned), or a block on a bad subject (``link-coverage-keys-unavailable``,
    no counted row named or pinned). None falls through to another. A bad
    subject is checked first: without the subject's own key there is
    nothing to agree with.
    """
    fact_type = expr.fact_type
    key = expr.key
    scope = env.shared_key_scope
    if scope is None or fact_type not in scope.rows:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    if scope.subject_keys is None:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
    subject_map = {str(name): str(value) for name, value in scope.subject_keys}
    if key not in subject_map:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
    wanted = subject_map[key]
    bad: list[str] = []
    agreed: list[str] = []
    for row in scope.rows[fact_type]:
        row_map = _coverage_key_map(row)
        if row_map is None or key not in row_map:
            bad.append(str(row.finding_id))
            continue
        if row_map[key] == wanted:
            agreed.append(str(row.finding_id))
    if bad:
        access.shared_key_count_findings.update(bad)
        raise EvalBlocked(BLOCK_INVALID, sorted(set(bad)))
    access.shared_key_count_findings.update(agreed)
    return Decimal(len(agreed))


def _require_paired(expr: RequirePairedExpr, env: Environment, access: AccessLog) -> bool:
    """Every income row has a withholding row on the same named key.

    Reads keys only. A withholding row with no income row is not a failure.
    A null or missing key blocks ``DEPENDENCY_INVALID`` and names that
    finding. An income key with no withholding row blocks
    ``DEPENDENCY_ABSENT`` and names the withholding fact type. An
    uninstalled slot blocks ``link-coverage-scope-unbound``.

    ``income_required`` turns the test around: every withholding row has a row
    of at least one income fact type, and a block names the first of them.
    """
    needed = expr.income[0] if expr.income_required else expr.withholding
    rows_by_name = env.paired_sources
    if rows_by_name is None:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    coverage = paired_coverage(expr, rows_by_name)
    if coverage.bad:
        access.require_paired_findings.update(coverage.bad)
        raise EvalBlocked(BLOCK_INVALID, sorted(set(coverage.bad)))
    access.require_paired_findings.update(coverage.examined)
    if coverage.uncovered:
        default = None if env.paired_default is None else env.paired_default(needed)
        if default is None:
            raise EvalBlocked(BLOCK_ABSENT, [needed])
        # The result rests on the default, so it pins it.
        access.default_pins.add(default)
    return True


@dataclass(frozen=True)
class PairedCoverage:
    """What one ``require_paired`` node finds in the rows it reads.

    ``bad`` are rows with no structured keys or without the node's key;
    ``examined`` the rows read; ``uncovered`` the income key values, in the
    order first read and without repeats, that no withholding row covers, or
    with ``income_required`` the withholding key values no income row covers.
    """

    bad: tuple[str, ...]
    examined: tuple[str, ...]
    uncovered: tuple[str, ...]


def paired_coverage(
    expr: RequirePairedExpr | Mapping[str, Any], rows_by_name: Mapping[str, Sequence[PairedSourceRow]],
) -> PairedCoverage:
    """The ``require_paired`` test, shared by the evaluator and the presentation projection (ADR 0089).

    Reads keys only. ``rows_by_name`` maps a fact type id to its rows. The
    presentation passes the node's citizen dict; the evaluator, the parsed node.
    """
    if isinstance(expr, RequirePairedExpr):
        key, withholding, income_names = expr.key, expr.withholding, list(expr.income)
        income_required = expr.income_required
    else:
        key = str(expr["key"])
        withholding = str(expr["withholding"])
        income_names = [str(name) for name in expr["income"]]
        income_required = expr.get("income_required") is True

    bad: list[str] = []
    examined: list[str] = []
    needing: list[str] = []
    covered: set[str] = set()

    def take(name: str, *, covers: bool) -> None:
        for row in rows_by_name.get(name, ()):
            row_map = _coverage_key_map(row)
            if row_map is None or key not in row_map:
                bad.append(str(row.finding_id))
                continue
            examined.append(str(row.finding_id))
            if covers:
                covered.add(row_map[key])
            else:
                needing.append(row_map[key])

    for name in income_names:
        take(name, covers=income_required)
    take(withholding, covers=not income_required)
    uncovered = tuple(dict.fromkeys(value for value in needing if value not in covered))
    return PairedCoverage(bad=tuple(bad), examined=tuple(examined), uncovered=uncovered)
