"""Expression walkers and structural checks for links, subjects, pairs and basis."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, TYPE_CHECKING, TypeVar

from packages.derivation.shapes import is_rule
from packages.derivation.validation.expressions import _rule_expression_nodes

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


def _iter_source_sets(node: Any) -> Iterable[str]:
    """Every `source_set` named anywhere in an expression tree."""
    if isinstance(node, dict):
        value = node.get("source_set")
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict) and isinstance(value.get("id"), str):
            yield value["id"]
        family = node.get("source_family")
        if isinstance(family, dict) and isinstance(family.get("id"), str):
            yield family["id"]
        for child in node.values():
            yield from _iter_source_sets(child)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_source_sets(item)


def _corpus_key(citizen_id: str, version: str) -> tuple[str, str]:
    return (citizen_id, version)


def _iter_parameter_and_table_refs(expr: Any) -> Iterable[str]:
    """Yield every parameter_id / table_id referenced anywhere in an expression."""
    if isinstance(expr, dict):
        op = expr.get("op")
        if op == "parameter" and isinstance(expr.get("parameter_id"), str):
            yield expr["parameter_id"]
        if op in {"range_lookup", "bracket_fold"} and isinstance(expr.get("table_id"), str):
            yield expr["table_id"]
        for value in expr.values():
            yield from _iter_parameter_and_table_refs(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_parameter_and_table_refs(item)


def _iter_collect_exprs(expr: Any) -> Iterable[dict[str, Any]]:
    """Yield every ``collect`` expression node anywhere in an expression."""
    if isinstance(expr, dict):
        if expr.get("op") == "collect":
            yield expr
        for value in expr.values():
            yield from _iter_collect_exprs(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_collect_exprs(item)


def _iter_collect_source_sets(expr: Any) -> Iterable[str]:
    """Yield the adopted family identities named by ``collect`` expressions."""
    if isinstance(expr, dict):
        if expr.get("op") == "collect" and isinstance(expr.get("source_set"), str):
            yield expr["source_set"]
        for value in expr.values():
            yield from _iter_collect_source_sets(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_collect_source_sets(item)


def _iter_bound_source_names(expr: Any) -> Iterable[str]:
    """Yield ``name`` from every ``bound_sources`` node in an expression.

    Applied to both ``when`` and ``value``, matching ``_iter_ref_names``.
    Yields only for ``op == "bound_sources"`` (ADR-0074 Decision 2d).
    """
    if isinstance(expr, dict):
        if expr.get("op") == "bound_sources" and isinstance(expr.get("name"), str):
            yield expr["name"]
        for value in expr.values():
            yield from _iter_bound_source_names(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_bound_source_names(item)


def _iter_require_closed_source_sets(expr: Any) -> Iterable[str]:
    """Yield every family named by a ``require_closed`` node."""
    if isinstance(expr, dict):
        if expr.get("op") == "require_closed" and isinstance(expr.get("source_set"), str):
            yield expr["source_set"]
        for value in expr.values():
            yield from _iter_require_closed_source_sets(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_require_closed_source_sets(item)


def _iter_ref_names(expr: Any) -> Iterable[str]:
    """Yield declared ref names, including conditional dependency members."""
    if isinstance(expr, dict):
        if expr.get("op") == "ref" and isinstance(expr.get("name"), str):
            yield expr["name"]
        for value in expr.values():
            yield from _iter_ref_names(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_ref_names(item)


def _iter_link_coverage_nodes(expr: Any) -> Iterable[dict[str, Any]]:
    """Yield every ``link_coverage`` node. Its fields are not ``ref`` names."""
    if isinstance(expr, dict):
        if expr.get("op") == "link_coverage":
            yield expr
        for value in expr.values():
            yield from _iter_link_coverage_nodes(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_link_coverage_nodes(item)


def _iter_link_count_nodes(expr: Any) -> Iterable[dict[str, Any]]:
    """Yield every bounded ``link_count`` expression node."""
    if isinstance(expr, dict):
        if expr.get("op") == "link_count":
            yield expr
        for value in expr.values():
            yield from _iter_link_count_nodes(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_link_count_nodes(item)


def _link_coverage_issues(
    _package: Mapping[str, Any],
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_surface: set[tuple[str, str]],
    parameter_keys: set[tuple[str, str]],
    _package_id: str,
) -> list[MemberIssue]:
    """Shape checks for a ``link_coverage`` node.

    Shape failures the contract requires but does not name use
    ``LINK_COVERAGE_INVALID``. A node in ``when`` is one of those.
    Name confinement is not applied (ADR 0075, option B): another member
    may name ``links`` or ``reductions``.
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    fact_ids = {fact_id for fact_id, _version in fact_surface}

    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        value_nodes = list(_iter_link_coverage_nodes(citizen.get("value")))
        when_nodes = list(_iter_link_coverage_nodes(citizen.get("when")))
        if when_nodes:
            issues.append(MemberIssue(
                pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                "link_coverage appears in when",
            ))
        if (value_nodes and len(value_nodes) != 1) or (when_nodes and not value_nodes):
            issues.append(MemberIssue(
                pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                "link_coverage must appear exactly once in value",
            ))
        for node in value_nodes:
            links = node.get("links")
            reductions = node.get("reductions")
            if not isinstance(links, str) or not isinstance(reductions, str) or links == reductions:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                    "links and reductions must be different strings",
                ))
                continue
            if links not in fact_ids:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                    f"links {links!r} is not a fact type on the package fact surface",
                ))
            publishers = [
                other_pin for other_pin, other in resolved
                if is_rule(other)
                and other.get("publishes") == reductions
                and not (other_pin["id"] == pin["id"] and other_pin["version"] == pin["version"])
            ]
            if len(publishers) != 1:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                    f"reductions {reductions!r} is not the publishes value of one other rule",
                ))
            empty = node.get("empty")
            parameter = empty.get("parameter") if isinstance(empty, dict) else None
            parameter_id = parameter.get("id") if isinstance(parameter, dict) else None
            parameter_version = parameter.get("version") if isinstance(parameter, dict) else None
            if (
                not isinstance(parameter_id, str)
                or not isinstance(parameter_version, str)
                or (parameter_id, parameter_version) not in parameter_keys
            ):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                    f"empty.parameter {parameter!r} is not an exact package parameter member",
                ))
    return issues


def _exact_pin_key(pin: Any) -> tuple[str, str] | None:
    """``(id, version)`` for a well-formed exact pin, else ``None``."""
    if (
        isinstance(pin, dict)
        and isinstance(pin.get("id"), str)
        and isinstance(pin.get("version"), str)
    ):
        return (pin["id"], pin["version"])
    return None


_MemberKey = TypeVar("_MemberKey", str, tuple[str, str])


def _citation_name_fact_members(
    members: Iterable[tuple[_MemberKey, Mapping[str, Any]]],
) -> dict[tuple[str, str], set[_MemberKey]]:
    """Index the package members that declare each exact fact-type pin."""
    targets: dict[tuple[str, str], set[_MemberKey]] = {}
    for member_key, citizen in members:
        schema = citizen.get("schema")
        if schema == "bundle.v1":
            facts = citizen.get("fact_types", ())
        elif schema == "fact-type.v1":
            facts = (citizen,)
        else:
            continue
        for fact in facts:
            key = _exact_pin_key(fact)
            if key is not None:
                targets.setdefault(key, set()).add(member_key)
    return targets


def _subject_relationship_issues(
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_types_by_key: Mapping[tuple[str, str], dict[str, Any]],
) -> list[MemberIssue]:
    """ADR 0076 Part 2's static relationship checks for a ``rule-artifact.v11``
    citizen's ``subject``/``joined``/``direction`` declarations.

    The schema-level shape (``subject`` required; ``joined`` and ``direction``
    present together or absent together; ``direction`` an enum of the two
    named relationships) is already enforced by ``rule-artifact.v11``'s own
    grammar and ``dependentRequired``. What is checked here is what the
    schema cannot see: whether the declared pins resolve to fact-type
    members of *this* package, and whether the declared identity-key names
    actually satisfy the declared containment. Values are not read; a row
    that omits a declared key, or the runtime agreement of present values, is
    the presence check inside per-subject dispatch (Track 5b), not this one.
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    fact_ids = {fact_id for fact_id, _version in fact_types_by_key}

    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue

        subject = citizen.get("subject")
        subject_key = _exact_pin_key(subject)
        subject_type = fact_types_by_key.get(subject_key) if subject_key is not None else None
        # rule-artifact.v13 makes ``subject`` optional (ADR 0077): a rule
        # without one is a return-level rule, and its schema already
        # refuses ``joined`` without ``subject``. v11 and v12 require it.
        # v14 (ADR 0078) carries the same optional-subject shape unchanged.
        return_level = (
            is_rule(citizen) and subject is None
        )
        if subject_type is None and not return_level:
            issues.append(MemberIssue(
                pin["id"], pin["version"], "RULE_SUBJECT_UNRESOLVED",
                f"subject {subject!r} does not resolve to a fact-type member of this package",
            ))

        joined = citizen.get("joined")
        direction = citizen.get("direction")
        joined_type = None
        if joined is not None:
            joined_key = _exact_pin_key(joined)
            joined_type = fact_types_by_key.get(joined_key) if joined_key is not None else None
            if joined_type is None:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RULE_JOINED_UNRESOLVED",
                    f"joined {joined!r} does not resolve to a fact-type member of this package",
                ))

        if (
            subject_type is not None
            and joined_type is not None
            and direction in ("joined_contains_subject", "subject_contains_joined")
        ):
            subject_names = {key.get("name") for key in subject_type.get("identity_keys", [])}
            joined_names = {key.get("name") for key in joined_type.get("identity_keys", [])}
            if direction == "joined_contains_subject":
                contained = subject_names <= joined_names
            else:
                contained = joined_names <= subject_names
            if not contained:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RULE_RELATIONSHIP_NOT_CONTAINED",
                    f"{direction} does not hold by identity-key name: subject "
                    f"{sorted(n for n in subject_names if n)!r} joined "
                    f"{sorted(n for n in joined_names if n)!r}",
                ))

        for node in _iter_link_coverage_nodes(citizen.get("value")):
            links = node.get("links")
            joined_id = joined.get("id") if isinstance(joined, dict) else None
            if joined is None or direction != "joined_contains_subject" or joined_id != links:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_RELATIONSHIP_INVALID",
                    "a link_coverage rule must declare joined equal to its links "
                    "fact type and direction joined_contains_subject",
                ))

        if is_rule(citizen):
            count_nodes = list(_iter_link_count_nodes(citizen.get("value")))
            when_count_nodes = list(_iter_link_count_nodes(citizen.get("when")))
            if when_count_nodes or (count_nodes and len(count_nodes) != 1):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COUNT_INVALID",
                    "link_count must appear exactly once in value and never in when",
                ))
            for node in count_nodes:
                links = node.get("links")
                if not isinstance(links, str) or links not in fact_ids:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "LINK_COUNT_INVALID",
                        f"links {links!r} is not a fact type on the package fact surface",
                    ))
                joined_id = joined.get("id") if isinstance(joined, dict) else None
                if joined is None or direction != "joined_contains_subject" or joined_id != links:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "LINK_COUNT_RELATIONSHIP_INVALID",
                        "a link_count rule must declare joined equal to its links fact type "
                        "and direction joined_contains_subject",
                    ))

    return issues


def _iter_shared_key_count_nodes(expr: Any) -> Iterable[dict[str, Any]]:
    """Yield every ``shared_key_count`` node (ADR 0077 Part 1)."""
    if isinstance(expr, dict):
        if expr.get("op") == "shared_key_count":
            yield expr
        for value in expr.values():
            yield from _iter_shared_key_count_nodes(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_shared_key_count_nodes(item)


def _identity_key_names(fact_type: Mapping[str, Any] | None) -> set[str]:
    if not isinstance(fact_type, Mapping):
        return set()
    return {
        str(key["name"])
        for key in fact_type.get("identity_keys", [])
        if isinstance(key, Mapping) and isinstance(key.get("name"), str)
    }


def _shared_key_count_issues(
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_types_by_key: Mapping[tuple[str, str], dict[str, Any]],
) -> list[MemberIssue]:
    """ADR 0077 Part 1, "Validation", on the package fact surface.

    The rule declares a subject. ``key`` is an identity-key name of the
    subject fact type and of every version of ``fact_type`` the package
    declares; only declared names are seen, never values. The operator
    appears exactly once, in ``value``, and never in ``when`` or a
    selection. This is not a containment check (ADR 0076 Part 2).
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        value_nodes = list(_iter_shared_key_count_nodes(citizen.get("value")))
        elsewhere = [
            node
            for expression in _rule_expression_nodes(citizen)
            if expression is not citizen.get("value")
            for node in _iter_shared_key_count_nodes(expression)
        ]
        if not value_nodes and not elsewhere:
            continue

        def issue(detail: str) -> None:
            issues.append(MemberIssue(pin["id"], pin["version"], "SHARED_KEY_COUNT_INVALID", detail))

        subject = citizen.get("subject")
        if not isinstance(subject, dict):
            issue("shared_key_count is not valid on a return-level rule; the rule must declare subject")
        if elsewhere or len(value_nodes) != 1:
            issue("shared_key_count must appear exactly once in value and never in when or a selection")
        subject_key = _exact_pin_key(subject)
        subject_type = fact_types_by_key.get(subject_key) if subject_key is not None else None
        for node in value_nodes:
            counted = node.get("fact_type")
            key = node.get("key")
            counted_types = [
                fact_type for (fact_id, _version), fact_type in sorted(fact_types_by_key.items())
                if fact_id == counted
            ]
            if not counted_types:
                issue(f"fact_type {counted!r} is not a fact type on the package fact surface")
            elif any(key not in _identity_key_names(fact_type) for fact_type in counted_types):
                issue(f"key {key!r} is not an identity-key name of counted fact type {counted!r}")
            if subject_type is not None and key not in _identity_key_names(subject_type):
                issue(f"key {key!r} is not an identity-key name of subject {subject_key!r}")
    return issues


def _iter_require_paired_nodes(expr: Any) -> Iterable[dict[str, Any]]:
    """Yield every ``require_paired`` node."""
    if isinstance(expr, dict):
        if expr.get("op") == "require_paired":
            yield expr
        for value in expr.values():
            yield from _iter_require_paired_nodes(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_require_paired_nodes(item)


def _require_paired_names(node: Mapping[str, Any]) -> list[str]:
    """The withholding fact type, then each income fact type, as named."""
    names: list[str] = []
    withholding = node.get("withholding")
    if isinstance(withholding, str) and withholding:
        names.append(withholding)
    income = node.get("income")
    if isinstance(income, list):
        names.extend(name for name in income if isinstance(name, str) and name)
    return names


def _require_paired_issues(
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_types_by_key: Mapping[tuple[str, str], dict[str, Any]],
) -> list[MemberIssue]:
    """``key`` is an identity-key name of every declared version of each named fact type.

    The withholding fact type and every income fact type are on the package
    fact surface. The operation reads no values. It may appear in ``when``.
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        nodes = [
            node
            for expression in _rule_expression_nodes(citizen)
            for node in _iter_require_paired_nodes(expression)
        ]
        if not nodes:
            continue

        def issue(detail: str) -> None:
            issues.append(MemberIssue(pin["id"], pin["version"], "REQUIRE_PAIRED_INVALID", detail))

        for node in nodes:
            key = node.get("key")
            names = _require_paired_names(node)
            if not isinstance(key, str) or not key or not names or not isinstance(node.get("withholding"), str):
                issue("require_paired must name a key, a withholding fact type, and at least one income fact type")
                continue
            income = node.get("income")
            if not isinstance(income, list) or not income:
                issue("require_paired must name at least one income fact type")
                continue
            for fact_id in names:
                versions = [
                    fact_type for (found_id, _version), fact_type in sorted(fact_types_by_key.items())
                    if found_id == fact_id
                ]
                if not versions:
                    issue(f"fact type {fact_id!r} is not on the package fact surface")
                elif any(key not in _identity_key_names(fact_type) for fact_type in versions):
                    issue(f"key {key!r} is not an identity-key name of fact type {fact_id!r}")
    return issues


# ADR 0077 Part 2: the result whose rule must state its basis.
_PLAIN_CASE_SUPPORTED = "plain-case-supported"


# Operands a comparison only tests. A literal there is compared against,
# never published: a worksheet that checks each statement's conclusion for
# ``plain-case-supported`` does not itself publish that result.
_COMPARED_OPERANDS = {
    "compare": ("left", "right"),
    "categorical_compare": ("left", "right"),
    "collect_categorical_all_equal": ("value",),
}


def _iter_string_literals(expr: Any) -> Iterable[str]:
    """String literals an expression can yield as its result."""
    if isinstance(expr, str):
        yield expr
    elif isinstance(expr, dict):
        compared = _COMPARED_OPERANDS.get(str(expr.get("op")), ())
        for key, value in expr.items():
            if key in compared:
                continue
            yield from _iter_string_literals(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_string_literals(item)


def _basis_issues(resolved: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[MemberIssue]:
    """ADR 0077 Part 2, "Validation".

    The four-group shape is the schema's. Sentences are not judged. A rule
    whose expressions can publish ``plain-case-supported`` must declare
    ``basis`` with non-empty ``assumed`` and ``left_with_person``.
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        claims_plain_case = any(
            literal == _PLAIN_CASE_SUPPORTED
            for expression in _rule_expression_nodes(citizen)
            for literal in _iter_string_literals(expression)
        )
        if not claims_plain_case:
            continue
        basis = citizen.get("basis")
        if (
            not isinstance(basis, dict)
            or not basis.get("assumed")
            or not basis.get("left_with_person")
        ):
            issues.append(MemberIssue(
                pin["id"], pin["version"], "RULE_BASIS_REQUIRED",
                "a rule that can publish plain-case-supported must declare basis "
                "with non-empty assumed and left_with_person",
            ))
    return issues
