"""Structural checks for links, subjects, pairs and basis (reading parsed AST facts)."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, TYPE_CHECKING, TypeVar

from packages.derivation.rule_ast import ParsedRuleArtifact, parsed_rule
from packages.derivation.shapes import is_rule

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


def _corpus_key(citizen_id: str, version: str) -> tuple[str, str]:
    return (citizen_id, version)


def _parsed_rule(
    pin: Mapping[str, Any],
    citizen: dict[str, Any],
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None,
) -> ParsedRuleArtifact:
    if parsed_rules is not None:
        cached = parsed_rules.get(_corpus_key(pin["id"], pin["version"]))
        if cached is not None:
            return cached
    return parsed_rule(citizen)


def _link_coverage_issues(
    _package: Mapping[str, Any],
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_surface: set[tuple[str, str]],
    parameter_keys: set[tuple[str, str]],
    _package_id: str,
    *,
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None = None,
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
        parsed = _parsed_rule(pin, citizen, parsed_rules)
        value_nodes = parsed.value_facts.link_coverage_nodes
        when_nodes = parsed.when_facts.link_coverage_nodes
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
            links = node.links
            reductions = node.reductions
            if links == reductions:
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
            param_pin = node.empty_parameter
            if (param_pin.id, param_pin.version) not in parameter_keys:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_INVALID",
                    f"empty.parameter {{'id': {param_pin.id!r}, 'version': {param_pin.version!r}}} "
                    "is not an exact package parameter member",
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
    *,
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None = None,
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
        parsed = _parsed_rule(pin, citizen, parsed_rules)

        subject = citizen.get("subject")
        subject_key = _exact_pin_key(subject)
        subject_type = fact_types_by_key.get(subject_key) if subject_key is not None else None
        return_level = subject is None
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

        for cov_node in parsed.value_facts.link_coverage_nodes:
            joined_id = joined.get("id") if isinstance(joined, dict) else None
            if joined is None or direction != "joined_contains_subject" or joined_id != cov_node.links:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COVERAGE_RELATIONSHIP_INVALID",
                    "a link_coverage rule must declare joined equal to its links "
                    "fact type and direction joined_contains_subject",
                ))

        count_nodes = parsed.value_facts.link_count_nodes
        when_count_nodes = parsed.when_facts.link_count_nodes
        if when_count_nodes or (joined is not None and len(count_nodes) > 1):
            issues.append(MemberIssue(
                pin["id"], pin["version"], "LINK_COUNT_INVALID",
                "link_count must appear in value, once when the rule declares joined, and never in when",
            ))
        for count_node in count_nodes:
            links = count_node.links
            if links not in fact_ids:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COUNT_INVALID",
                    f"links {links!r} is not a fact type on the package fact surface",
                ))
            if joined is None and _identities_nest(citizen.get("subject"), links, fact_types_by_key):
                continue
            joined_id = joined.get("id") if isinstance(joined, dict) else None
            if joined is None or direction != "joined_contains_subject" or joined_id != links:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "LINK_COUNT_RELATIONSHIP_INVALID",
                    "a link_count rule must declare joined equal to its links fact type "
                    "and direction joined_contains_subject, or count a type whose entity "
                    "keys contain the subject's or are contained in them",
                ))

    return issues


def _entity_key_names(fact_type: Mapping[str, Any]) -> set[str]:
    return {str(key["name"]) for key in fact_type.get("identity_keys", []) if key.get("kind") == "entity"}


def _identities_nest(
    subject: Any, links: str, fact_types_by_key: Mapping[tuple[str, str], dict[str, Any]],
) -> bool:
    """Whether every version of ``links`` names the subject's entities, or a
    nonempty part of them, so a counted row cannot belong to another subject."""
    subject_key = _exact_pin_key(subject)
    subject_type = fact_types_by_key.get(subject_key) if subject_key is not None else None
    counted = [fact_type for (fact_id, _), fact_type in fact_types_by_key.items() if fact_id == links]
    if subject_type is None or not counted:
        return False
    own = _entity_key_names(subject_type)
    return all(
        own and names and (own <= names or names <= own)
        for names in (_entity_key_names(fact_type) for fact_type in counted)
    )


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
    *,
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None = None,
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
        parsed = _parsed_rule(pin, citizen, parsed_rules)
        value_nodes = parsed.value_facts.shared_key_count_nodes
        elsewhere = len(parsed.facts.shared_key_count_nodes) > len(value_nodes)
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
            counted = node.fact_type
            key = node.key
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


def _require_paired_issues(
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    fact_types_by_key: Mapping[tuple[str, str], dict[str, Any]],
    *,
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None = None,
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
        parsed = _parsed_rule(pin, citizen, parsed_rules)
        nodes = parsed.facts.require_paired_nodes
        if not nodes:
            continue

        def issue(detail: str) -> None:
            issues.append(MemberIssue(pin["id"], pin["version"], "REQUIRE_PAIRED_INVALID", detail))

        for node in nodes:
            key = node.key
            names = [name for name in (node.withholding, *node.income) if name]
            if not key or not names:
                issue("require_paired must name a key, a withholding fact type, and at least one income fact type")
                continue
            if not node.income:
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


def _basis_issues(
    resolved: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    parsed_rules: Mapping[tuple[str, str], ParsedRuleArtifact] | None = None,
) -> list[MemberIssue]:
    """ADR 0077 Part 2, "Validation".

    The four-group shape is the schema's. Sentences are not judged. A rule
    whose expressions can publish ``plain-case-supported`` must declare
    ``basis`` with non-empty ``assumed`` and ``left_with_person``, or share
    its subject with a layered rule whose node description and
    ``left_with_person`` state the same two things.
    """
    from packages.derivation.package_validation import MemberIssue

    declared_subjects = {
        citizen["subject"]["id"]
        for _, citizen in resolved
        if is_rule(citizen) and "subject" in citizen and "layered" in citizen
        and citizen["layered"]["node"].get("description") and citizen["layered"].get("left_with_person")
    }
    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        parsed = _parsed_rule(pin, citizen, parsed_rules)
        if _PLAIN_CASE_SUPPORTED not in parsed.string_literals:
            continue
        if citizen.get("subject", {}).get("id") in declared_subjects:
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
                "with non-empty assumed and left_with_person, or a layered declaration for its subject",
            ))
    return issues
