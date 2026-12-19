"""Selection declarations, dependencies and reader roles."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, TYPE_CHECKING

from packages.derivation.shapes import is_rule, takes_subject_selection
from packages.derivation.validation.walkers import (
    _exact_pin_key,
    _iter_link_count_nodes,
    _iter_link_coverage_nodes,
)

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


def v13_selection_declarations(citizen: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The paths and the default of a v13 (or v14) ``selection``, in declared order."""
    if not takes_subject_selection(citizen):
        return []
    selection = citizen.get("selection")
    if not isinstance(selection, Mapping):
        return []
    paths = selection.get("paths")
    declarations = [path for path in paths if isinstance(path, Mapping)] if isinstance(paths, list) else []
    default = selection.get("default")
    if isinstance(default, Mapping):
        declarations.append(default)
    return declarations


def _eligibility_answer_arm(expression: Any) -> bool:
    if not isinstance(expression, Mapping):
        return False
    if expression.get("op") == "all":
        return bool(expression.get("args")) and all(_eligibility_answer_arm(arm) for arm in expression["args"])
    left, right = expression.get("left"), expression.get("right")
    return (
        expression.get("op") == "categorical_compare" and expression.get("cmp") == "eq"
        and isinstance(left, Mapping) and left == {"op": "ref", "name": left.get("name")}
        and isinstance(right, Mapping) and right.get("op") == "category_literal" and right.get("value") == "yes"
        and isinstance(right.get("fact_type"), Mapping) and right["fact_type"].get("id") == left.get("name")
    )


def _guarded_column_sum(declaration: Mapping[str, Any], total: Any) -> bool:
    """The legacy eligibility test exempts zero and short-circuits its answer arms."""
    value = declaration.get("value")
    if not isinstance(value, Mapping) or value.get("op") != "choose":
        return False
    condition = value.get("when")
    if not isinstance(condition, Mapping) or condition.get("op") != "any":
        return False
    arms = condition.get("args")
    return (
        isinstance(arms, list) and len(arms) >= 2
        and arms[0] == {"op": "compare", "cmp": "eq", "left": total, "right": 0}
        and all(_eligibility_answer_arm(arm) for arm in arms[1:])
        and value.get("then") == total and value.get("else") == {"op": "block", "code": "DEPENDENCY_ABSENT"}
    )


def _derived_attachment_authority_matches(
    part: Mapping[str, Any],
    row_set: Mapping[str, Any],
    family: Mapping[str, Any],
    publishers: Mapping[str, list[dict[str, Any]]],
    fact_types: Mapping[tuple[str, str], Any],
    closure_members: set[tuple[tuple[str, str] | None, tuple[str, str] | None]],
    bound_symbols: set[str],
) -> bool:
    """A derived column reads exactly one closed subject family."""
    rows = row_set["rows"]
    subject, family_pin = rows["subject"], rows["source_family"]
    symbol, subtotal = rows["symbol"], row_set["subtotal_symbol"]
    subject_key = _exact_pin_key(subject)
    if (
        subject_key not in fact_types
        or subject["id"] != family["member_predicate"]["fact_type"]
        or (_exact_pin_key(family_pin), subject_key) not in closure_members
        or part["authority"] != {"kind": "single_family", "source_family": family_pin}
        or len(part["row_sets"]) != 1
        or part["adjustment_rows"]
        or part["tie_out"]["line_symbol"] != subtotal
        or symbol in bound_symbols
        or subtotal in bound_symbols
    ):
        return False
    members, totals = publishers.get(symbol, []), publishers.get(subtotal, [])
    if len(members) != 1 or len(totals) != 1:
        return False
    member, total = members[0], totals[0]
    if (
        _exact_pin_key(member) != _exact_pin_key(rows["publisher"])
        or member.get("subject") != subject
        or not is_rule(member)
        or member.get("role") != "computation"
        or not takes_subject_selection(total)
    ):
        return False
    declarations = v13_selection_declarations(total)
    if len(declarations) != 2:
        return False
    active, empty = declarations
    activity = active.get("activity", {})
    closed = {"op": "require_closed", "source_set": family_pin["id"]}
    collect = {"op": "collect", "name": symbol, "source_set": family_pin["id"]}
    result = {"op": "add", "args": [collect]}
    return (
        activity.get("kind") == "source_nonempty"
        and activity.get("source_family") == family_pin
        and selection_activity_fact_pins(activity) == [subject]
        and active.get("reads_subject_results") == [{"symbol": symbol, "subject": subject}]
        and active.get("when") == closed
        and (active.get("value") == result or _guarded_column_sum(active, result))
        and empty.get("reads_subject_results", []) == []
        and empty.get("when") == closed
        and type(empty.get("value")) is int and empty["value"] == 0
    )


def selection_activity_fact_pins(activity: Any) -> list[Mapping[str, Any]]:
    """Every fact-type pin one activity names (ADR 0077 Part 4, "Shape")."""
    if not isinstance(activity, Mapping):
        return []
    kind = activity.get("kind")
    if kind == "source_nonempty":
        listed = activity.get("member_fact_types")
        if isinstance(listed, list):
            return [pin for pin in listed if isinstance(pin, Mapping)]
        single = activity.get("member_fact_type")
        return [single] if isinstance(single, Mapping) else []
    if kind == "derived_activity":
        fact = activity.get("fact_type")
        return [fact] if isinstance(fact, Mapping) else []
    return []


def subject_result_read_symbols(declaration: Mapping[str, Any]) -> list[str]:
    """The unsuffixed symbols one path or default reads (ADR 0077 Part 3)."""
    reads = declaration.get("reads_subject_results")
    if not isinstance(reads, list):
        return []
    return [
        str(read["symbol"]) for read in reads
        if isinstance(read, Mapping) and isinstance(read.get("symbol"), str)
    ]


_COLLECT_FAMILY_OPS = frozenset({"collect", "count", "collect_categorical_all_equal"})


def _activity_satisfied_collects(activity: Any) -> frozenset[tuple[str, str]]:
    """Collect (name, source_set) pairs a path's activity already names."""
    if not isinstance(activity, Mapping) or activity.get("kind") != "source_nonempty":
        return frozenset()
    family = activity.get("source_family")
    family_id = family.get("id") if isinstance(family, Mapping) else None
    if not isinstance(family_id, str):
        return frozenset()
    pairs: list[tuple[str, str]] = []
    for pin in selection_activity_fact_pins(activity):
        fact_id = pin.get("id")
        if isinstance(fact_id, str):
            pairs.append((fact_id, family_id))
    return frozenset(pairs)


def _iter_selection_dependency_names(
    expr: Any, family_members: Mapping[str, str],
    satisfied_collects: frozenset[tuple[str, str]] = frozenset(),
) -> Iterable[str]:
    """``ref`` names and collect-family names, as Part 4 counts them.

    A name that is only a ``conditional_dependency_set`` member is not
    yielded (its condition is). A ``count`` whose ``source_set`` is an
    adopted family and whose ``name`` is that family's member is a
    closed-family count, not a dependency. When ``satisfied_collects`` is
    supplied, a ``collect`` (not a ``count`` or categorical read) of a
    family the path's activity already names is also not a dependency
    (ADR 0085).
    """
    if isinstance(expr, dict):
        op = expr.get("op")
        if op == "ref" and isinstance(expr.get("name"), str):
            yield expr["name"]
        if op in _COLLECT_FAMILY_OPS and isinstance(expr.get("name"), str):
            source_set = expr.get("source_set")
            closed_family_count = (
                op == "count"
                and family_members.get(str(source_set)) == expr["name"]
            )
            activity_collect = (
                op == "collect"
                and isinstance(source_set, str)
                and (expr["name"], source_set) in satisfied_collects
            )
            if not closed_family_count and not activity_collect:
                yield expr["name"]
        for key, value in expr.items():
            if op == "conditional_dependency_set" and key == "members":
                continue
            yield from _iter_selection_dependency_names(value, family_members, satisfied_collects)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_selection_dependency_names(item, family_members, satisfied_collects)


def _v13_selection_issues(
    package: Mapping[str, Any],
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
) -> list[MemberIssue]:
    """ADR 0077 Part 4 "Validation" and Part 3 "Validation" for a v13 selection.

    There is no list of authorized rule ids. The schema already fixes the
    mode, the conflict, the default id, and the refusal shape; this checks
    what the schema cannot see.
    """
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    publishers: dict[str, list[Mapping[str, Any]]] = {}
    for _pin, candidate in resolved:
        if is_rule(candidate) and isinstance(candidate.get("publishes"), str):
            publishers.setdefault(candidate["publishes"], []).append(candidate)
    fact_surface = {
        (str(c.get("id")), str(c.get("version")))
        for _p, c in resolved if c.get("schema") == "fact-type.v1"
    }
    fact_surface.update(
        (str(f.get("id")), str(f.get("version")))
        for _p, c in resolved if c.get("schema") == "bundle.v1"
        for f in c.get("fact_types", []) if isinstance(f, Mapping)
    )
    families = {
        (str(c.get("id")), str(c.get("version"))): c
        for _p, c in resolved if c.get("schema") == "source-family.v1"
    }
    family_members = {
        family_id: str(family.get("member_predicate", {}).get("fact_type"))
        for (family_id, _version), family in families.items()
        if isinstance(family.get("member_predicate"), Mapping)
    }

    for pin, citizen in resolved:
        if not takes_subject_selection(citizen) or "selection" not in citizen:
            continue

        def issue(code: str, detail: str) -> None:
            issues.append(MemberIssue(pin["id"], pin["version"], code, detail))

        selection = citizen.get("selection")
        if not isinstance(selection, Mapping):
            issue("RULE_SELECTION_SHAPE_INVALID", "selection must be an object")
            continue
        if citizen.get("subject") is not None:
            issue("RULE_SELECTION_SUBJECT_INVALID",
                  "a selection rule is return-level; it may not declare subject")
        if citizen.get("when") is not True or citizen.get("requires") != [] or citizen.get("pins") != []:
            issue("RULE_DECLARATIVE_TOP_LEVEL_INVALID",
                  "a v13 selection keeps top-level when=true, requires=[] and pins=[]")
        raw_paths = selection.get("paths")
        paths = [path for path in raw_paths if isinstance(path, Mapping)] if isinstance(raw_paths, list) else []
        path_ids = [path.get("id") for path in paths]
        default = selection.get("default")
        default_id = default.get("id") if isinstance(default, Mapping) else None
        if len(path_ids) != len(set(path_ids)) or default_id != "neither" or default_id in path_ids:
            issue("RULE_SELECTION_PATH_IDS_NOT_UNIQUE",
                  "path ids must be unique, and the default id neither is not also a path id")

        for declaration in v13_selection_declarations(citizen):
            label = str(declaration.get("id"))
            if declaration is not default:
                activity = declaration.get("activity")
                fact_pins = selection_activity_fact_pins(activity)
                if not fact_pins or any(
                    (fact.get("id"), fact.get("version")) not in fact_surface for fact in fact_pins
                ):
                    issue("RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                          f"path {label!r} activity fact types must resolve on the package fact surface")
                family_pin = activity.get("source_family") if isinstance(activity, Mapping) else None
                if family_pin is not None and (
                    not isinstance(family_pin, Mapping)
                    or (family_pin.get("id"), family_pin.get("version")) not in families
                ):
                    issue("RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                          f"path {label!r} activity source_family must resolve to a package family")

            reads = declaration.get("reads_subject_results")
            for read in reads if isinstance(reads, list) else []:
                symbol = read.get("symbol") if isinstance(read, Mapping) else None
                subject = read.get("subject") if isinstance(read, Mapping) else None
                subject_key = _exact_pin_key(subject)
                if subject_key is None or subject_key not in fact_surface:
                    issue("RULE_SUBJECT_RESULTS_INVALID",
                          f"{label!r} reads {symbol!r} for a subject that does not resolve on the fact surface")
                    continue
                if not any(
                    _exact_pin_key(candidate.get("subject")) == subject_key
                    for candidate in publishers.get(str(symbol), [])
                ):
                    issue("RULE_SUBJECT_RESULTS_INVALID",
                          f"{label!r} reads {symbol!r}, which no package rule publishes for subject {subject_key!r}")

            declared = set(subject_result_read_symbols(declaration))
            expected: list[str] = []
            satisfied: frozenset[tuple[str, str]] = frozenset()
            if declaration is not default:
                satisfied = _activity_satisfied_collects(declaration.get("activity"))
            value = declaration.get("value")
            reads = declaration.get("reads_subject_results")
            activity = declaration.get("activity")
            family = activity.get("source_family") if isinstance(activity, Mapping) else None
            if isinstance(family, Mapping) and isinstance(reads, list) and len(reads) == 1:
                total = {"op": "add", "args": [{
                    "op": "collect", "name": reads[0]["symbol"], "source_set": family.get("id"),
                }]}
                if _guarded_column_sum(declaration, total):
                    # The answer arms are lazy. Eager waits would reject an
                    # allowed sibling arm or the legacy zero exemption.
                    value = total
            for expression in (declaration.get("when"), value):
                for name in _iter_selection_dependency_names(expression, family_members, satisfied):
                    if name not in declared and name not in expected:
                        expected.append(name)
            requires = declaration.get("requires")
            requires = list(requires) if isinstance(requires, list) else []
            if set(requires) != set(expected):
                issue("RULE_SELECTION_DEPENDENCIES_INVALID",
                      f"{label!r} requires must be its refs and undeclared collect-family names; "
                      f"expected {sorted(expected)!r}")

            pins = declaration.get("pins")
            pins_valid = isinstance(pins, list) and len(pins) == len(requires)
            if pins_valid:
                assert isinstance(pins, list)
                for name, path_pin in zip(requires, pins):
                    if not isinstance(path_pin, Mapping) or path_pin.get("id") != name or path_pin.get("version") != "v1":
                        pins_valid = False
                    elif path_pin.get("role") == "choice":
                        pins_valid = pins_valid and "origin" not in path_pin
                    elif path_pin.get("role") != "input" or path_pin.get("origin") != "assertion":
                        pins_valid = False
            if not pins_valid:
                issue("RULE_SELECTION_PINS_INVALID",
                      f"{label!r} pins must be one per requires entry, same ids, same order: "
                      "choice v1 without origin, otherwise input v1 assertion")
    return issues


def _reader_role_issues(
    package: Mapping[str, Any],
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
) -> list[MemberIssue]:
    """Validate the closed roles and their declared rule dependencies in v34."""
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    role_rules = [
        (pin, rule) for pin, rule in resolved
        if is_rule(rule)
        and isinstance(rule.get("reader_role"), str)
    ]
    for pin, rule in resolved:
        if is_rule(rule) and "lineNote" in rule and rule.get("reader_role") != "bare-statement-conclusion":
            issues.append(MemberIssue(
                pin["id"], pin["version"], "READER_ROLE_TEXT_INVALID",
                "lineNote is only valid on a bare-statement-conclusion rule",
            ))
    by_symbol: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for pin, rule in role_rules:
        publishes = rule.get("publishes")
        if isinstance(publishes, str):
            by_symbol.setdefault(publishes, []).append((pin, rule))

    # These roles are singular for a subject. The key is the exact pinned
    # fact type, never a rule id, text, or position in `requires`.
    exclusive = {"statement-amount", "link-count", "statement-scope-disqualifier-count"}
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for pin, rule in role_rules:
        role = rule.get("reader_role")
        subject = rule.get("subject")
        if role in exclusive and isinstance(subject, dict):
            grouped.setdefault((str(role), str(subject.get("id")), str(subject.get("version"))), []).append(pin)
    for (role, subject_id, subject_version), pins in grouped.items():
        if len(pins) > 1:
            for pin in pins:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "READER_ROLE_DUPLICATE",
                    f"role {role!r} is declared more than once for subject {subject_id}@{subject_version}",
                ))

    def producers_for(symbol: Any, role: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        if not isinstance(symbol, str):
            return []
        return [pair for pair in by_symbol.get(symbol, []) if pair[1].get("reader_role") == role]

    for pin, rule in role_rules:
        role = rule.get("reader_role")
        if role == "link-count":
            nodes = list(_iter_link_count_nodes(rule.get("value")))
            value = rule.get("value")
            if len(nodes) != 1 or not isinstance(value, dict) or value.get("op") != "link_count" or set(value) != {"op", "links"}:
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_INVALID", "link-count value must be the direct link_count expression"))
        elif role == "statement-scope-classifier":
            def valid_outcomes(expr: Any) -> bool:
                if expr in (0, 1) and not isinstance(expr, bool):
                    return True
                if isinstance(expr, dict) and expr.get("op") == "block":
                    return True
                return (
                    isinstance(expr, dict) and expr.get("op") == "choose"
                    and valid_outcomes(expr.get("then"))
                    and valid_outcomes(expr.get("else"))
                )
            if not valid_outcomes(rule.get("value")):
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_INVALID", "statement-scope-classifier outcomes must be literal 1, literal 0, or block"))
        elif role == "statement-scope-disqualifier-count":
            nodes = list(_iter_link_coverage_nodes(rule.get("value")))
            value = rule.get("value")
            if len(nodes) != 1 or not isinstance(value, dict) or value.get("op") != "link_coverage" or set(value) != {"op", "links", "reductions", "empty"}:
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_INVALID", "statement-scope-disqualifier-count value must be the direct link_coverage expression"))
            elif not producers_for(nodes[0].get("reductions"), "statement-scope-classifier"):
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_DEPENDENCY_MISSING", "reductions must name a statement-scope-classifier publisher"))
            else:
                _classifier_pin, classifier = producers_for(nodes[0].get("reductions"), "statement-scope-classifier")[0]
                links = nodes[0].get("links")
                classifier_subject = classifier.get("subject")
                joined = rule.get("joined")
                if links != (classifier_subject.get("id") if isinstance(classifier_subject, dict) else None) or not isinstance(joined, dict) or joined.get("id") != links or joined.get("version") != (classifier_subject.get("version") if isinstance(classifier_subject, dict) else None):
                    issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_SUBJECT_MISMATCH", "disqualifier-count links must match the classifier's exact subject pin"))
        elif role == "bare-statement-conclusion":
            required_roles = ("link-count", "statement-scope-disqualifier-count")
            for dependency_role in required_roles:
                found = [req for req in rule.get("requires", []) if producers_for(req, dependency_role)]
                if len(found) != 1:
                    issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_DEPENDENCY_MISSING", f"requires must name exactly one {dependency_role} publisher"))
            required_symbols = {
                dependency_role: [req for req in rule.get("requires", []) if producers_for(req, dependency_role)]
                for dependency_role in required_roles
            }
            if all(len(symbols) == 1 for symbols in required_symbols.values()):
                producer_pairs = [producers_for(required_symbols[dependency_role][0], dependency_role)[0] for dependency_role in required_roles]
                subjects = [
                    (producer_rule["subject"].get("id"), producer_rule["subject"].get("version"))
                    for _producer_pin, producer_rule in producer_pairs
                    if isinstance(producer_rule.get("subject"), dict)
                ]
                consumer_subject = rule.get("subject")
                if isinstance(consumer_subject, dict):
                    subjects.append((consumer_subject.get("id"), consumer_subject.get("version")))
                if len(subjects) != len(required_roles) + 1 or len(set(subjects)) != 1:
                    issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_SUBJECT_MISMATCH", "bare conclusion and its producers must share the exact statement subject pin"))
            def is_zero_ref_compare(expr: Any, symbol: Any) -> bool:
                if not isinstance(expr, dict) or expr.get("op") != "compare" or expr.get("cmp") != "eq":
                    return False
                left, right = expr.get("left"), expr.get("right")
                return (left == {"op": "ref", "name": symbol} and type(right) in (int, float) and right == 0) or (right == {"op": "ref", "name": symbol} and type(left) in (int, float) and left == 0)
            guard = rule.get("when")
            expected_symbols = {symbols[0] for symbols in required_symbols.values() if len(symbols) == 1}
            guard_args = guard.get("args") if isinstance(guard, dict) and guard.get("op") == "all" else None
            valid_guard = (
                isinstance(guard_args, list) and len(guard_args) == 2
                and len(expected_symbols) == 2
                and all(any(is_zero_ref_compare(arg, symbol) for symbol in expected_symbols) for arg in guard_args)
                and all(any(is_zero_ref_compare(arg, symbol) for arg in guard_args) for symbol in expected_symbols)
            )
            if not valid_guard:
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_GUARD_INVALID", "bare-statement-conclusion guard must be all(count == 0, disqualifier_count == 0) using its required publishers"))
        elif role == "responsibility":
            found_conclusions = [req for req in rule.get("requires", []) if producers_for(req, "bare-statement-conclusion")]
            found_amounts = [req for req in rule.get("requires", []) if producers_for(req, "statement-amount")]
            if len(found_conclusions) != 1 or len(found_amounts) != 1:
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_DEPENDENCY_MISSING", "responsibility requires exactly one bare-statement-conclusion and one statement-amount publisher"))
            elif len({
                (producer_rule["subject"].get("id"), producer_rule["subject"].get("version"))
                for dependency_role, symbol in (("bare-statement-conclusion", found_conclusions[0]), ("statement-amount", found_amounts[0]))
                for _producer_pin, producer_rule in producers_for(symbol, dependency_role)
                if isinstance(producer_rule.get("subject"), dict)
            } | {
                (rule["subject"].get("id"), rule["subject"].get("version"))
            } if isinstance(rule.get("subject"), dict) else set()) != 1:
                issues.append(MemberIssue(pin["id"], pin["version"], "READER_ROLE_SUBJECT_MISMATCH", "responsibility and its conclusion and amount producers must share the exact statement subject pin"))
    return issues
