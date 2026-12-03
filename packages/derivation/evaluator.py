"""Expression evaluation over the closed operation vocabulary.

The evaluator executes the ADR-0006 expression tree against an environment,
deferring the meaning of the three data operations to the operation-semantics
canon (decision 4) rather than baking arithmetic conventions in here. Every
read is recorded in an AccessLog so the runner can build publication pins
from what was actually consumed, never from invented constants (ADR-0007
decision 4).

Blocking is a typed, contained signal (decision 8), not an exception that
escapes the run: an absent dependency, a present-but-invalid value, and an
unclosed empty source set are distinct codes the runner records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, DecimalException, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP
from typing import Any, Callable, Mapping, Sequence

from packages.derivation.authorization import AuthorizationResolution

# Blocking categories (ADR-0006 decision 8). The vocabulary distinguishes a
# dependency that is absent from one that is present but invalid, and an
# unclosed source set from either.
BLOCK_ABSENT = "DEPENDENCY_ABSENT"
BLOCK_INVALID = "DEPENDENCY_INVALID"
BLOCK_CLOSURE = "SOURCE_SET_UNCLOSED"
BLOCK_LOOKUP_MISS = "LOOKUP_MISS"
BLOCK_CATEGORICAL_DOMAIN_MISMATCH = "CATEGORICAL_DOMAIN_MISMATCH"

# Slot value per-subject dispatch writes when ``_scope`` returns None for
# a name ``link_coverage`` declares. Not a row, and not an empty join.
KEYS_UNAVAILABLE = "keys_unavailable"
LINK_COVERAGE_SCOPE_UNBOUND = "link-coverage-scope-unbound"
LINK_COVERAGE_KEYS_UNAVAILABLE = "link-coverage-keys-unavailable"

_ROUND_MODES = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "down": ROUND_DOWN,
    "up": ROUND_UP,
}


class EvalBlocked(Exception):
    """Evaluation cannot proceed for a contained, categorized reason."""

    def __init__(self, category: str, missing: list[str]) -> None:
        self.category = category
        self.missing = missing
        # Set by count, and copied when any records later-arm refs. Callers
        # that only read category and missing are unchanged.
        self.from_count = False
        self.later_refs: list[str] = []
        # True only for ``op == "block"``. A when-guard collect or ref block
        # is not a declaring block.missing.
        self.from_declaring_block = False
        super().__init__(f"{category}: {', '.join(missing)}")


_CATEGORICAL_VERSION_SEP = "\x1f"


def categorical_domain_key(fact_type_id: str, version: str) -> str:
    """Domain-map key for one fact-type version. Not an id-only key."""
    return f"{fact_type_id}{_CATEGORICAL_VERSION_SEP}{version}"


def _indexed_versions(
    index: Mapping[str, Mapping[str, Any]] | None, param_id: str,
) -> Mapping[str, Any] | None:
    """Versions of ``param_id`` in the exact index, or None when it does not list that id.

    An empty index lists nothing, so a hand-built context keeps the id-keyed
    citizen. An id the index does list is never answered by a sibling.
    """
    if not index:
        return None
    versions = index.get(param_id)
    return versions if isinstance(versions, dict) else None


def parameter_exact(
    parameters: Mapping[str, Any],
    param_id: str,
    version: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The citizen named by ``(id, version)``, or None. Never a sibling."""
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        found = versions.get(version)
        return found if isinstance(found, dict) else None
    citizen = parameters.get(param_id)
    if not isinstance(citizen, dict) or "values" not in citizen:
        return None
    # A hand-built citizen may omit version. A citizen that names one is
    # that version only, never a stand-in for a different pin.
    citizen_version = citizen.get("version")
    if citizen_version is None or citizen_version == version:
        return citizen
    return None


def parameter_version_count(
    parameters: Mapping[str, Any],
    param_id: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> int:
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        return len(versions)
    citizen = parameters.get(param_id)
    if isinstance(citizen, dict) and isinstance(citizen.get("version"), str) and "values" in citizen:
        return 1
    return 0


def parameter_unversioned(
    parameters: Mapping[str, Any],
    param_id: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The only version of ``param_id``, or None when it is missing or ambiguous."""
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        if len(versions) != 1:
            return None
        found = next(iter(versions.values()))
        return found if isinstance(found, dict) else None
    citizen = parameters.get(param_id)
    if isinstance(citizen, dict) and isinstance(citizen.get("version"), str) and "values" in citizen:
        return citizen
    return None


@dataclass
class AccessLog:
    """What an evaluation actually read, for truthful pinning."""

    refs: set[str] = field(default_factory=set)
    collects: set[str] = field(default_factory=set)
    parameters: set[str] = field(default_factory=set)
    tables: set[str] = field(default_factory=set)
    # ``(id, version)`` actually read. Pinning uses this rather than whichever
    # citizen an id-keyed map happens to hold.
    parameter_versions: set[tuple[str, str]] = field(default_factory=set)
    operations: set[str] = field(default_factory=set)
    # Families whose closure authority an empty collect actually stood on;
    # a closure-backed zero pins these, present-source aggregation never
    # populates it (ADR-0014 decision 5).
    closure_reads: set[str] = field(default_factory=set)
    # ADR-0074: names read through bound_sources. Never merged into
    # ``collects`` — dependency_pins_for_access pins every source_fids
    # entry for collects, which is the run-wide pin leak.
    bound_source_names: set[str] = field(default_factory=set)
    # Coverage contract: finding ids this operation matched or left
    # uncovered. Not merged into ``collects`` — that channel pins every
    # row of the source name, including other statements.
    link_coverage_findings: set[str] = field(default_factory=set)
    link_count_findings: set[str] = field(default_factory=set)
    # ADR 0077 Part 1: counted rows ``shared_key_count`` agreed on, or the
    # bad counted rows it blocked on. Not merged into ``collects``.
    shared_key_count_findings: set[str] = field(default_factory=set)
    # Rows whose keys ``require_paired`` read, or the bad rows it blocked on.
    # Not merged into ``collects``: that channel pins every source of the
    # name and its companions, and this operation reads keys only.
    require_paired_findings: set[str] = field(default_factory=set)
    # ADR 0077 Part 3: ``(finding id, version)`` of each per-subject
    # publication read through a selection path's ``reads_subject_results``.
    # Pinned role input, origin derived. Not merged into ``collects``: that
    # channel pins live same-run sources as asserted inputs.
    subject_result_findings: set[tuple[str, str]] = field(default_factory=set)
    # Exact categorical type of the expression's result, when the expression
    # itself produces a category. Runtime-only metadata; never serialized.
    result_fact_type: tuple[str, str] | None = None


@dataclass(frozen=True)
class SharedKeyScope:
    """What ``shared_key_count`` reads for one subject (ADR 0077 Part 1).

    ``subject_keys`` is the subject's structured identity, or None when it
    is unavailable. ``rows`` maps each counted fact-type id the rule names
    to that type's current rows. Values are never read.
    """

    subject_keys: tuple[tuple[str, str], ...] | None
    rows: Mapping[str, tuple[Any, ...]]


@dataclass(frozen=True)
class PairedSourceRow:
    """One current row ``require_paired`` may read. It carries no value."""

    finding_id: str
    keys: tuple[tuple[str, str], ...] | None


@dataclass(frozen=True)
class Environment:
    """Everything a rule may read, plus the canon that gives ops meaning."""

    symbols: dict[str, Any]                 # published/input symbol -> value
    sources: dict[str, list[str]]           # collectable raw fact name -> decimal-strings
    closed_sets: frozenset[str]             # source sets asserted complete (layer 2)
    parameters: dict[str, dict[str, Any]]   # parameter id -> parameter citizen
    canon: dict[str, dict[str, Any]]        # operation -> operation-semantics citizen
    symbol_fact_types: dict[str, str] = field(default_factory=dict)
    categorical_domains: dict[str, list[str]] = field(default_factory=dict)
    # ADR-0069: resolved standing-authorization disposition for this
    # composition. Evaluation of expression trees does not consult it (tax
    # arithmetic stays independent of currentness). Callers that need
    # currentness read ``authorization`` and pin it via
    # ``authorization_provenance`` / ``explain(..., authorization=...)``.
    authorization: AuthorizationResolution | None = None
    # ADR-0074: coordinator-selected nonempty groups, keyed by fact type.
    # Defaulted so the committed five-positional Environment construction
    # at pairing_consequences.py keeps working. Ordinary _Run.env() leaves
    # this empty; the operator then fail-closes.
    bound_sources: dict[str, list[Any]] = field(default_factory=dict)
    # Coverage contract. Defaulted like bound_sources so an ordinary
    # Environment leaves the slot unbound and the operation fail-closes.
    # Per-subject dispatch installs one entry per declared name: a list
    # of rows, or the keys_unavailable sentinel. The operation does not
    # read ``sources``.
    keyed_sources: dict[str, Any] = field(default_factory=dict)
    # Symbol name -> fact-type version the binding or declaration pinned.
    # Absent means the symbol named no version (a derived symbol's fallback).
    symbol_fact_versions: dict[str, str] = field(default_factory=dict)
    # Parameter id -> version -> citizen. Empty for a hand-built environment;
    # an id listed here is read by exact version and is not borrowed from
    # ``parameters``.
    parameter_index: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # Fact-type id -> every resolved definition version, including
    # noncategorical definitions. Categorical domains alone cannot establish
    # whether a pinned scalar definition exists beside an enum sibling.
    fact_type_versions: dict[str, frozenset[str]] = field(default_factory=dict)
    symbol_result_fact_types: dict[str, tuple[str, str]] = field(default_factory=dict)
    # ADR 0077 Part 1. Installed by per-subject dispatch only; an ordinary
    # Environment leaves it None and ``shared_key_count`` fail-closes.
    shared_key_scope: SharedKeyScope | None = None
    # ADR 0077 Part 3. Installed by the runner only while it evaluates the
    # selected path of a v13 selection, one entry per declared symbol. An
    # ordinary Environment leaves it empty and every collect is unchanged.
    subject_results: dict[str, "SubjectResults"] = field(default_factory=dict)
    # Core v76. Default false so an existing Environment keeps the
    # short-circuiting any, and a blocked count names only its own set.
    record_later_any_refs: bool = False
    # Current rows keyed by fact-type id, for ``require_paired``. None means
    # the slot was not installed and the operation fail-closes. An installed
    # map with no entry for a name means zero rows of that name.
    paired_sources: Mapping[str, tuple[PairedSourceRow, ...]] | None = None
    # A collector can reason about valid answers before the symbol is bound.
    declared_input_types: Mapping[str, tuple[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class SubjectResults:
    """The entries one declared symbol exposes: one per current subject.

    ``uncovered`` names subjects with no result or with more than one.
    ``blocked`` names subjects whose result is a block. ``published`` holds
    ``(finding id, version, value)`` for every other subject. All three are
    sorted by subject fact id.
    """

    uncovered: tuple[str, ...]
    blocked: tuple[str, ...]
    published: tuple[tuple[str, str, str], ...]


def _declared_subject_values(name: str, env: Environment, access: AccessLog) -> list[str] | None:
    """Read a declared symbol's entries, or None when ``name`` is not declared.

    Refuses ``DEPENDENCY_INVALID``: first on a coverage gap, naming those
    subjects, then on any block, naming the blocked subjects. A block is
    never skipped and never read as an empty or favorable value.
    """
    entries = env.subject_results.get(name)
    if entries is None:
        return None
    if entries.uncovered:
        raise EvalBlocked(BLOCK_INVALID, list(entries.uncovered))
    if entries.blocked:
        raise EvalBlocked(BLOCK_INVALID, list(entries.blocked))
    access.subject_result_findings.update((fid, version) for fid, version, _value in entries.published)
    return [value for _fid, _version, value in entries.published]


def _as_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):  # guard against bool-as-int surprises
        raise EvalBlocked(BLOCK_INVALID, [f"expected number, got boolean {value}"])
    try:
        return Decimal(str(value))
    except Exception as exc:  # noqa: BLE001 - contained as a block, not a crash
        raise EvalBlocked(BLOCK_INVALID, [f"not a number: {value!r}"]) from exc


def _lookup_rows(param: dict[str, Any], key: str) -> list[dict[str, Any]]:
    values = param["values"]
    if isinstance(values, dict) and key in values:
        rows = values[key]
        if isinstance(rows, list):
            return rows
    raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"no rows for key {key!r} in {param['id']}"])


def _in_band(x: Decimal, lower: Decimal, upper: Decimal | None, boundary: str) -> bool:
    if boundary == "lower_inclusive_upper_exclusive":
        return x >= lower and (upper is None or x < upper)
    return x > lower and (upper is None or x <= upper)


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
_ONLY_TRUE_OPS = frozenset({"require_closed", "require_paired"})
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


def _expr_children(expr: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for value in expr.values():
        if isinstance(value, dict) and isinstance(value.get("op"), str):
            found.append(value)
        elif isinstance(value, list):
            found.extend(
                item for item in value if isinstance(item, dict) and isinstance(item.get("op"), str)
            )
    return found


def _unsettled(value: Any) -> bool:
    return value is _UNKNOWN or value is _PENDING


def _collect(expr: Any, env: Environment, access: AccessLog, reached: bool, out: list[str]) -> Any:
    """Evaluate like ``evaluate`` but keep going past every blocking node.

    ``reached`` is true while the engine reaches this node whatever the
    unanswered inputs turn out to be. Only then are its causes named. Leaves
    are evaluated by ``evaluate`` itself, so a computed value is the engine's.
    """
    if not isinstance(expr, dict) or not isinstance(expr.get("op"), str):
        return expr
    op = expr["op"]
    if op == "all":
        uncertain = pending = False
        for arm in expr["args"]:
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
    if op == "any":
        # The engine short-circuits at the first arm that blocks. An arm that
        # can only settle to true ends the ``any`` once answered, so the
        # ``any`` can only settle to true too and later arms are never read.
        uncertain = False
        for arm in expr["args"]:
            value = _collect(arm, env, access, reached and not uncertain, out)
            if value is _UNKNOWN:
                uncertain = True
            elif value is _PENDING:
                return _PENDING
            elif value:
                return _PENDING if uncertain else True
        return _UNKNOWN if uncertain else False
    if op == "choose":
        condition = _collect(expr["when"], env, access, reached, out)
        if condition is _UNKNOWN:
            _collect(expr["then"], env, access, False, out)
            _collect(expr["else"], env, access, False, out)
            return _UNKNOWN
        if condition is _PENDING:
            _collect(expr["then"], env, access, reached, out)
            return _UNKNOWN
        return _collect(expr["then"] if condition else expr["else"], env, access, reached, out)
    if op == "conditional_dependency_set":
        condition = _collect(expr["condition"], env, access, reached, out)
        if condition is _UNKNOWN:
            for member in expr["members"]:
                _collect(member, env, access, False, out)
            return _PENDING
        if condition is not _PENDING and not condition:
            return True
        values = [_collect(member, env, access, reached, out) for member in expr["members"]]
        if condition is _PENDING or any(_unsettled(value) for value in values):
            return _PENDING
        return True
    unsettled = False
    for child in _expr_children(expr):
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
        return _PENDING if op in _ONLY_TRUE_OPS else _UNKNOWN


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


_NUMERIC_LEFT_OPS = frozenset({"subtract", "multiply", "divide", "compare"})
# Table operators read both operands before validating either one.
_TABLE_OPS = frozenset({"range_lookup", "bracket_fold"})


def _collect_decided(
    expr: Any, env: Environment, access: AccessLog, names: list[str] | None,
) -> Any:
    if not isinstance(expr, dict):
        return expr
    op = expr["op"]

    if op in {"all", "any"}:
        stop = op == "any"
        unknown = deferred = False
        for arm in expr["args"]:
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

    if op == "choose":
        condition = _collect_decided(expr["when"], env, access, names)
        decision = _determined(condition)
        if decision is _FAILED or decision is _MAY_FAIL:
            return decision
        if isinstance(decision, _Unsettled):
            left = _determined(_collect_decided(expr["then"], env, access, None))
            right = _determined(_collect_decided(expr["else"], env, access, None))
            if any(value is _FAILED or value is _MAY_FAIL for value in (left, right)):
                return _MAY_FAIL
            if isinstance(left, _Unsettled) or isinstance(right, _Unsettled):
                return _UNKNOWN
            return _Deferred(left) if _same_representation(left, right) else _Alternatives(left, right)
        branch = "then" if decision else "else"
        result = _collect_decided(expr[branch], env, access, names)
        if isinstance(condition, _Deferred) and not isinstance(result, _Unsettled):
            return _Deferred(_determined(result))
        return result

    if op == "conditional_dependency_set":
        condition = _collect_decided(expr["condition"], env, access, names)
        decision = _determined(condition)
        if decision is _FAILED or decision is _MAY_FAIL:
            return decision
        if isinstance(decision, _Unsettled):
            for member in expr["members"]:
                result = _collect_decided(member, env, access, None)
                if result is _FAILED or result is _MAY_FAIL:
                    return _MAY_FAIL
            return _Deferred(True)
        deferred = isinstance(condition, _Deferred)
        if decision:
            for member in expr["members"]:
                result = _collect_decided(member, env, access, names)
                if result is _FAILED or result is _MAY_FAIL:
                    return result
                deferred |= isinstance(result, (_Unsettled, _Deferred))
        return _Deferred(True) if deferred else True

    return _collect_operation(expr, env, access, names)


def _collect_operation(
    expr: dict[str, Any], env: Environment, access: AccessLog, names: list[str] | None,
) -> Any:
    """Reuse the evaluator's operand order, validation and operation semantics."""
    op = expr["op"]
    eager_reads = 1
    if op in {"add", "max"}:
        eager_reads = len(expr["args"])
    elif op in _TABLE_OPS:
        eager_reads = 2
    unknown = deferred = sampled_enum = False
    reads = 0

    def read(operand: Any, env: Environment, access: AccessLog) -> Any:
        nonlocal reads, unknown, deferred, sampled_enum
        reads += 1
        result = _collect_decided(operand, env, access, names)
        value = _determined(result)
        if value is _FAILED or value is _MAY_FAIL:
            raise _IndeterminateOperand(value)
        if reads == 1 and isinstance(value, _Unsettled):
            if op in _NUMERIC_LEFT_OPS and isinstance(value, _Alternatives):
                # The ordinary evaluator validates the left before it reads
                # the right. Prove that step for every possible left value.
                try:
                    for alternative in value.values:
                        _as_decimal(alternative)
                except EvalBlocked:
                    raise _IndeterminateOperand(_MAY_FAIL) from None
                _collect_decided(expr["right"], env, access, names)
        if op == "categorical_compare" and value is _UNKNOWN:
            enum = _declared_enum(operand, env)
            if enum:
                # Membership and domain checks behave the same for every
                # admitted member. Run those checks with an actual member
                # and discard the resulting comparison.
                sampled_enum = True
                return enum[0]
        unknown |= isinstance(value, _Unsettled)
        if unknown and reads >= eager_reads:
            raise _IndeterminateOperand(_UNKNOWN if op == "not" else _MAY_FAIL)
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
        if op in _ONLY_TRUE_OPS:
            return _Deferred(True)
        if op == "ref" and expr.get("field") is None:
            domain = _declared_domain(expr, env)
            if domain is not None and not all(isinstance(member, str) for member in domain):
                # A non-string member answer fails its own validation.
                return _MAY_FAIL
            return _UNKNOWN
        return _MAY_FAIL
    except DecimalException:
        return _FAILED
    except ValueError:
        if op != "max":
            raise
        return _FAILED
    if sampled_enum:
        return _UNKNOWN
    return _Deferred(value) if deferred else value


def collect_decided_causes(expr: Any, env: Environment) -> CollectedCauses:
    """Collect causes through results determined on successful completion."""
    names: list[str] = []
    result = _collect_decided(expr, env, AccessLog(), names)
    if isinstance(result, _Unsettled):
        return CollectedCauses("unknown", None, tuple(names))
    if isinstance(result, _Deferred):
        return CollectedCauses("pending", result.value, tuple(names))
    return CollectedCauses("value", result, tuple(names))


def collect_unconditional_causes(expr: Any, env: Environment) -> CollectedCauses:
    """The causes ``expr`` blocks on that no unanswered input can steer away.

    A collecting evaluation beside :func:`evaluate`, which stops at the first
    cause. This one keeps going and names each absent input and unclosed
    family the engine reaches whatever the unanswered inputs turn out to be.
    A cause behind an unknown guard, an unknown ``choose`` or
    ``conditional_dependency_set`` condition, or a later ``all`` / ``any``
    arm after an unknown arm is not named: it waits for that answer. It reads
    through its own ``AccessLog``, so no caller's pins change.
    """
    names: list[str] = []
    value = _collect(expr, env, AccessLog(), True, names)
    if value is _UNKNOWN:
        state = "unknown"
    elif value is _PENDING:
        state = "pending"
    else:
        state = "value"
    return CollectedCauses(state=state, value=None if _unsettled(value) else value, names=tuple(names))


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


def _empty_coverage_parameter(expr: dict[str, Any], env: Environment, access: AccessLog) -> Decimal:
    parameter = expr["empty"]["parameter"]
    param_id = str(parameter["id"])
    param_version = str(parameter["version"])
    param = parameter_exact(env.parameters, param_id, param_version, env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, param_id, env.parameter_index) > 0:
            raise EvalBlocked(BLOCK_INVALID, [param_id])
        raise EvalBlocked(BLOCK_ABSENT, [param_id])
    access.parameters.add(param_id)
    access.parameter_versions.add((param_id, str(param["version"])))
    return _as_decimal(param["values"])


def _link_coverage(expr: dict[str, Any], env: Environment, access: AccessLog) -> Decimal:
    """One statement's reduction total, or a contained block.

    Fail-closed checks run in contract table order, before the three
    outcomes. The match is key-map equality. Rows are not dropped, not
    treated as zero, and not paired by ``fact_id``.
    """
    links_name = expr["links"]
    reductions_name = expr["reductions"]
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


def _link_count(expr: dict[str, Any], env: Environment, access: AccessLog) -> Decimal:
    """Count the current joined link rows for this subject, or block."""
    links_name = expr["links"]
    keyed = env.keyed_sources
    if links_name not in keyed:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    slot = keyed[links_name]
    if slot == KEYS_UNAVAILABLE:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_KEYS_UNAVAILABLE])
    rows = _coverage_rows(slot)
    access.link_count_findings.update(str(row.finding_id) for row, _keys in rows)
    return Decimal(len(rows))


def _shared_key_count(expr: dict[str, Any], env: Environment, access: AccessLog) -> Decimal:
    """Count current rows of ``fact_type`` that agree with the subject on ``key``.

    ADR 0077 Part 1. Reads no values. The result is a number, a block on a
    bad counted row (``missing`` names that row's finding id, and the row is
    pinned), or a block on a bad subject (``link-coverage-keys-unavailable``,
    no counted row named or pinned). None falls through to another. A bad
    subject is checked first: without the subject's own key there is
    nothing to agree with.
    """
    fact_type = str(expr["fact_type"])
    key = str(expr["key"])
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


def _require_paired(expr: dict[str, Any], env: Environment, access: AccessLog) -> bool:
    """Every income row has a withholding row on the same named key.

    Reads keys only. A withholding row with no income row is not a failure.
    A null or missing key blocks ``DEPENDENCY_INVALID`` and names that
    finding. An income key with no withholding row blocks
    ``DEPENDENCY_ABSENT`` and names the withholding fact type. An
    uninstalled slot blocks ``link-coverage-scope-unbound``.
    """
    withholding = str(expr["withholding"])
    rows_by_name = env.paired_sources
    if rows_by_name is None:
        raise EvalBlocked(BLOCK_INVALID, [LINK_COVERAGE_SCOPE_UNBOUND])
    coverage = paired_coverage(expr, rows_by_name)
    if coverage.bad:
        access.require_paired_findings.update(coverage.bad)
        raise EvalBlocked(BLOCK_INVALID, sorted(set(coverage.bad)))
    access.require_paired_findings.update(coverage.examined)
    if coverage.uncovered:
        raise EvalBlocked(BLOCK_ABSENT, [withholding])
    return True


@dataclass(frozen=True)
class PairedCoverage:
    """What one ``require_paired`` node finds in the rows it reads.

    ``bad`` are rows with no structured keys or without the node's key;
    ``examined`` the rows read; ``uncovered`` the income key values, in the
    order first read and without repeats, that no withholding row covers.
    """

    bad: tuple[str, ...]
    examined: tuple[str, ...]
    uncovered: tuple[str, ...]


def paired_coverage(
    expr: Mapping[str, Any], rows_by_name: Mapping[str, Sequence[PairedSourceRow]],
) -> PairedCoverage:
    """The ``require_paired`` test, shared by the evaluator and the presentation projection (ADR 0089).

    Reads keys only. ``rows_by_name`` maps a fact type id to its rows.
    """
    key = str(expr["key"])
    withholding = str(expr["withholding"])
    income_names = [str(name) for name in expr["income"]]

    bad: list[str] = []
    examined: list[str] = []
    income_keys: list[str] = []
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
                income_keys.append(row_map[key])

    for name in income_names:
        take(name, covers=False)
    take(withholding, covers=True)
    uncovered = tuple(dict.fromkeys(value for value in income_keys if value not in covered))
    return PairedCoverage(bad=tuple(bad), examined=tuple(examined), uncovered=uncovered)


def evaluate_args(
    args: list[Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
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


_ISO_DATE_PATTERN_LENGTH = len("YYYY-MM-DD")
_ASCII_DIGITS = frozenset("0123456789")
_DAYS_IN_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _is_ascii_digits(segment: str) -> bool:
    return len(segment) > 0 and all(char in _ASCII_DIGITS for char in segment)


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _parse_iso_date(value: Any) -> tuple[int, int, int] | None:
    """A strict ``YYYY-MM-DD`` calendar date as ``(year, month, day)``, or
    ``None`` if ``value`` is not one.

    Hand-rolled rather than ``datetime.date.fromisoformat``: the evaluator
    is sealed against ambient-state imports
    (``tests/derivation/test_portability.py::SealedExecution``), and this
    comparison needs nothing a plain integer triple does not already give
    it — the triple orders chronologically the same way a real date object
    would. This is also narrower than ``fromisoformat``, which in current
    Python also accepts a bare ``YYYYMMDD`` and other ISO 8601 variants the
    ``date`` JSON-Schema format this operator's inputs are drawn from never
    produces; rejecting those keeps "malformed" and "non-date" the same
    failure as a value this corpus never writes.
    """
    if not isinstance(value, str) or len(value) != _ISO_DATE_PATTERN_LENGTH:
        return None
    if value[4] != "-" or value[7] != "-":
        return None
    year_s, month_s, day_s = value[0:4], value[5:7], value[8:10]
    if not (_is_ascii_digits(year_s) and _is_ascii_digits(month_s) and _is_ascii_digits(day_s)):
        return None
    year, month, day = int(year_s), int(month_s), int(day_s)
    if year < 1:
        # RFC 3339 full-date (and Python's own calendar.date, MINYEAR=1)
        # excludes year 0000; a four-digit zero year is not a calendar date.
        return None
    if not (1 <= month <= 12):
        return None
    max_day = 29 if month == 2 and _is_leap_year(year) else _DAYS_IN_MONTH[month - 1]
    if not (1 <= day <= max_day):
        return None
    return (year, month, day)


def _date_compare(
    expr: dict[str, Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> bool:
    """ADR 0078: compare one date-valued expression with one fixed ISO date.

    A missing ``left`` value blocks through the underlying ``ref``
    evaluation (``BLOCK_ABSENT``), unchanged. A present ``left`` value that
    is not a well-formed ISO date, or (defensively) a malformed literal
    ``date``, blocks ``DEPENDENCY_INVALID`` naming the offending value — the
    rule language's existing "present but invalid" code (decision 8).
    """
    left_raw = read(expr["left"], env, access)
    left_date = _parse_iso_date(left_raw)
    if left_date is None:
        raise EvalBlocked(BLOCK_INVALID, [str(left_raw)])
    right_date = _parse_iso_date(expr["date"])
    if right_date is None:
        raise EvalBlocked(BLOCK_INVALID, [str(expr["date"])])
    return {
        "eq": left_date == right_date,
        "ne": left_date != right_date,
        "gt": left_date > right_date,
        "gte": left_date >= right_date,
        "lt": left_date < right_date,
        "lte": left_date <= right_date,
    }[expr["cmp"]]


def _round(
    expr: dict[str, Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> Decimal:
    canon = env.canon["round"]["spec"]
    mode = read(expr["mode"], env, access)
    if mode not in _ROUND_MODES or mode not in canon["modes"]:
        raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
    value = _as_decimal(read(expr["value"], env, access))
    unit = Decimal(canon["unit"])
    return (value / unit).quantize(Decimal(1), rounding=_ROUND_MODES[mode]) * unit


def _divide(
    expr: dict[str, Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> Decimal:
    """left / right, floored to at least `min_decimal_places` decimal digits.

    This is a precision floor on the ratio's own decimal representation,
    evaluated once immediately after division, categorically distinct from
    the `round` op's whole-dollar `rounding.convention` unit (T0-4/T0-9). A
    zero divisor blocks rather than raising ZeroDivisionError or producing
    Infinity, so the op is safe for any future consumer even though this
    milestone's divisor is always a fixed nonzero parameter.
    """
    left = _as_decimal(read(expr["left"], env, access))
    right = _as_decimal(read(expr["right"], env, access))
    if right == 0:
        raise EvalBlocked(BLOCK_INVALID, ["division by zero"])
    mode = expr["rounding"]
    if mode not in _ROUND_MODES:
        raise EvalBlocked(BLOCK_INVALID, [f"unknown rounding mode: {mode!r}"])
    min_decimal_places = expr["min_decimal_places"]
    quantum = Decimal(1).scaleb(-min_decimal_places)
    return (left / right).quantize(quantum, rounding=_ROUND_MODES[mode])


def _range_lookup(
    expr: dict[str, Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> Decimal:
    canon = env.canon["range_lookup"]["spec"]
    param = parameter_unversioned(env.parameters, expr["table_id"], env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, expr["table_id"], env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [expr["table_id"]])
        raise EvalBlocked(BLOCK_ABSENT, [expr["table_id"]])
    access.parameter_versions.add((expr["table_id"], str(param["version"])))
    key = read(expr["key"], env, access)
    value = _as_decimal(read(expr["value"], env, access))
    for row in _lookup_rows(param, str(key)):
        lower = Decimal(row["lower"])
        upper = None if row.get("upper") is None else Decimal(row["upper"])
        if _in_band(value, lower, upper, canon["boundary"]):
            return _as_decimal(row["value"])
    if canon["on_miss"] == "zero":
        return Decimal(0)
    raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"{expr['table_id']}[{key}] @ {value}"])


def _bracket_fold(
    expr: dict[str, Any], env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> Decimal:
    canon = env.canon["bracket_fold"]["spec"]
    param = parameter_unversioned(env.parameters, expr["table_id"], env.parameter_index)
    if param is None:
        if parameter_version_count(env.parameters, expr["table_id"], env.parameter_index) > 1:
            raise EvalBlocked(BLOCK_INVALID, [expr["table_id"]])
        raise EvalBlocked(BLOCK_ABSENT, [expr["table_id"]])
    access.parameter_versions.add((expr["table_id"], str(param["version"])))
    key = read(expr["key"], env, access)
    value = _as_decimal(read(expr["value"], env, access))
    total = Decimal(0)
    for row in _lookup_rows(param, str(key)):
        lower = Decimal(row["lower"])
        upper = None if row.get("upper") is None else Decimal(row["upper"])
        if value <= lower:
            continue
        top = value if upper is None else min(value, upper)
        total += (top - lower) * Decimal(row["rate"])
    return total


def _domain_versions(env: Environment, fact_type_id: str) -> list[str]:
    prefix = fact_type_id + _CATEGORICAL_VERSION_SEP
    return [key[len(prefix):] for key in env.categorical_domains if key.startswith(prefix)]


def _resolve_categorical_domain(
    env: Environment, fact_type_id: str, version: str | None,
) -> tuple[str, list[str]] | None:
    """The exact domain, or None when this id is not categorical.

    A named version that is absent while a sibling version is present blocks.
    Several versions and no named version block. One version keeps the bare
    id as its identity so a comparison against today's id-keyed domain still
    agrees. Two versions are different domains: their identities differ.
    """
    present = _domain_versions(env, fact_type_id)
    if version is not None:
        exact_key = categorical_domain_key(fact_type_id, version)
        enum = env.categorical_domains.get(exact_key)
        if enum is not None:
            known_versions = env.fact_type_versions.get(fact_type_id)
            version_count = len(known_versions) if known_versions else len(present)
            identity = exact_key if version_count > 1 else fact_type_id
            return identity, enum
        known_versions = env.fact_type_versions.get(fact_type_id)
        if known_versions and version not in known_versions:
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{fact_type_id}@{version}"],
            )
        if present:
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"{fact_type_id}@{version}"],
            )
        legacy = env.categorical_domains.get(fact_type_id)
        if legacy is not None:
            return fact_type_id, legacy
        return None
    known_versions = env.fact_type_versions.get(fact_type_id)
    if len(present) > 1 or (version is None and known_versions and len(known_versions) > 1):
        raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [fact_type_id])
    if len(present) == 1:
        only = present[0]
        return fact_type_id, env.categorical_domains[categorical_domain_key(fact_type_id, only)]
    legacy = env.categorical_domains.get(fact_type_id)
    if legacy is not None:
        return fact_type_id, legacy
    return None


def _categorical_ref_type(expr: dict[str, Any], env: Environment) -> tuple[str, str | None]:
    name = expr["name"]
    produced_type = env.symbol_result_fact_types.get(name)
    if produced_type is not None:
        return produced_type
    declared_type = env.declared_input_types.get(name)
    if name not in env.symbols and declared_type is not None:
        return declared_type
    return str(env.symbol_fact_types.get(name, name)), env.symbol_fact_versions.get(name)


def _declared_enum(expr: dict[str, Any], env: Environment) -> list[str] | None:
    """The declared enum when every member validates as itself.

    Validation checks ``str(value)`` against the enum, so an admitted
    non-string member such as ``None`` or ``0`` fails it. Only an all-string
    enum lets the collector read past an unanswered operand.
    """
    domain = _declared_domain(expr, env)
    if domain is None or not all(isinstance(member, str) for member in domain):
        return None
    return domain


def _declared_domain(expr: dict[str, Any], env: Environment) -> list[Any] | None:
    if expr.get("field") is not None:
        return None
    fact_type_id, version = _categorical_ref_type(expr, env)
    if (
        version is not None
        and version in env.fact_type_versions.get(fact_type_id, frozenset())
        and categorical_domain_key(fact_type_id, version) not in env.categorical_domains
    ):
        return None
    try:
        domain = _resolve_categorical_domain(env, fact_type_id, version)
    except EvalBlocked:
        return None
    return None if domain is None else domain[1]


def _eval_categorical_operand(
    expr: Any, env: Environment, access: AccessLog,
    read: Callable[[Any, Environment, AccessLog], Any] = evaluate,
) -> tuple[str, str]:
    if not isinstance(expr, dict):
        raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"not a categorical expression: {expr}"])
    op = expr.get("op")
    if op == "category_literal":
        fact_type = expr["fact_type"]
        if isinstance(fact_type, dict):
            fact_type_id = str(fact_type["id"])
            raw_version = fact_type.get("version")
            version = str(raw_version) if isinstance(raw_version, str) else None
        else:
            fact_type_id = str(fact_type)
            version = None
        val = str(expr["value"])
        return _validate_categorical_value(fact_type_id, val, env, version), val
    if op == "ref":
        val = read(expr, env, access)
        if expr.get("field") is not None:
            # A field projection has no category declaration of its own.
            # Do not borrow the enclosing symbol's type in a categorical
            # comparison.
            raise EvalBlocked(
                BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
                [f"not a categorical expression: {expr}"],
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
    raise EvalBlocked(BLOCK_CATEGORICAL_DOMAIN_MISMATCH, [f"not a categorical expression: {expr}"])


def _validate_categorical_value(
    fact_type_id: str, val: str, env: Environment, version: str | None = None,
) -> str:
    """Check ``val`` against the exact domain. Return the domain identity.

    The identity is what ``categorical_compare`` treats as the domain. An
    unknown non-categorical id returns ``fact_type_id`` and checks nothing,
    matching a value that was never declared categorical.
    """
    resolved = _resolve_categorical_domain(env, fact_type_id, version)
    if resolved is None:
        return fact_type_id
    identity, enum = resolved
    if val not in enum:
        raise EvalBlocked(BLOCK_INVALID, [val])
    return identity


def _validate_ref_categorical_value(
    fact_type_id: str, val: str, env: Environment, version: str | None,
) -> str:
    """Validate an input ref against its exact enum, if that definition has one."""
    known_versions = env.fact_type_versions.get(fact_type_id, frozenset())
    if version is not None and version in known_versions:
        exact_key = categorical_domain_key(fact_type_id, version)
        if exact_key not in env.categorical_domains:
            # Existing noncategorical definitions have no value membership
            # rule, but their identity remains version-specific beside another
            # definition of the same id.
            return exact_key if len(known_versions) > 1 else fact_type_id
    return _validate_categorical_value(fact_type_id, val, env, version)
