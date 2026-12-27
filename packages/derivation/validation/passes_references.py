"""Passes on what a rule's expressions name: categorical domains, pins and field refs."""

from __future__ import annotations

from packages.derivation.shapes import is_rule
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import (
    _check_field_ref_pairs,
    _fact_type_for_pin,
    _is_yes_no_domain,
)
from packages.derivation.validation.walkers import _corpus_key


def check_conditional_dependency_domains(ctx: ValidationContext) -> None:
    """Pass 10a: a categorically read conditional_dependency_set member declares {yes, no}."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    resolved = ctx.resolved
    parsed_rules = ctx.parsed_rules
    fact_types_by_key = ctx.fact_types_by_key

    # 10a. Declared-absence CMDN member domain guard (ADR-0038 production
    # condition 1): a conditional_dependency_set member fact type that the
    # *same rule* also reads categorically (a category_literal naming it)
    # must declare the categorical {yes, no} domain, never boolean or an
    # open string domain - the same categorical-domain-pin load-bearing
    # pattern check 10 established for attachment answers, generalized to
    # CMDN's second declared-absence consumer. Scoped to category_literal-
    # referenced members only, never every CMDN member unconditionally:
    # ADR-0037's own generic substrate members are ordinary numeric/other
    # reads with no categorical shape at all, and must stay domain-agnostic
    # (this guard is additive to ADR-0038's own instantiation, not a
    # retroactive constraint on the substrate ADR-0037 already committed
    # and reviewed). A member's symbol name resolves to its fact type id
    # through a package input_binding when one is declared, falling back to
    # the legacy demo-path convention (symbol == fact type id) every other
    # unbound rule-artifact.v3 ref already relies on (see marshal.py).
    binding_fact_types_local = ctx.binding_fact_types = {
        binding["symbol"]: binding["fact_type"]["id"]
        for binding in package.get("input_bindings", [])
    }
    binding_versions = ctx.binding_versions = {
        binding["symbol"]: binding["fact_type"]["version"]
        for binding in package.get("input_bindings", [])
        if isinstance(binding.get("fact_type"), dict)
        and isinstance(binding["fact_type"].get("version"), str)
    }
    for pin, citizen in resolved:
        # v6 is v4's grammar plus multiply/divide/collect_categorical_all_equal
        # (Form 1098-E Student Loan Interest Deduction milestone Tracks
        # 1/6b); the conditional_dependency_set/category_literal domain-match
        # check applies identically. v11 is v10's grammar plus
        # subject/joined/direction; the same when/value shape applies.
        if not is_rule(citizen):
            continue
        parsed = parsed_rules[_corpus_key(pin["id"], pin["version"])]
        member_names = parsed.facts.cds_member_names
        categorical_fact_types = parsed.facts.category_literal_fact_types
        for name in sorted(member_names):
            fact_type_id = binding_fact_types_local.get(name, name)
            if fact_type_id not in categorical_fact_types:
                continue
            fact_type = _fact_type_for_pin(
                fact_type_id,
                binding_versions.get(name),
                {},
                fact_types_by_key,
            )
            if fact_type is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT",
                                          f"conditional_dependency_set member {name!r} names no fact type "
                                          f"in the package fact surface"))
                continue
            if not _is_yes_no_domain(fact_type.get("value_schema", {})):
                issues.append(MemberIssue(pin["id"], pin["version"], "CONDITIONAL_DEPENDENCY_MEMBER_NOT_YES_NO",
                                          f"conditional_dependency_set member fact type {fact_type_id!r} must "
                                          f"declare the categorical {{yes, no}} domain, never boolean or an "
                                          f"open string domain"))


def check_category_literal_pins(ctx: ValidationContext) -> None:
    """Pass 10b: a category_literal's exact fact-type pin is a member of the fact surface."""
    from packages.derivation.package_validation import MemberIssue

    issues = ctx.issues
    resolved = ctx.resolved
    parsed_rules = ctx.parsed_rules
    fact_types_by_key = ctx.fact_types_by_key

    # 10b. category_literal exact-pin fidelity: a category_literal node names
    # a fact type by (id, version) - an exact pin, the same as any other pin
    # in this corpus. If the package's selected fact surface does not
    # actually contain that exact (id, version) as a member, the citizen's
    # own declared bytes claim a dependency the package silently replaced -
    # execution then validates against whatever version the package *does*
    # select, while the artifact still says it depends on the one that is no
    # longer there. This is a version-fidelity check independent of 10a's
    # domain-shape guard: a fact type can satisfy 10a's {yes, no} domain
    # while still not being the exact version the citizen's category_literal
    # names.
    for pin, citizen in resolved:
        parsed = ctx.parsed_rules.get(_corpus_key(pin["id"], pin["version"]))
        if parsed is None:
            continue
        pinned = parsed.facts.category_literal_pins
        for fact_type_id, fact_type_version in sorted(pinned):
            if (fact_type_id, fact_type_version) not in fact_types_by_key:
                issues.append(MemberIssue(pin["id"], pin["version"], "CATEGORY_LITERAL_PIN_STALE",
                                          f"category_literal names {fact_type_id!r} version "
                                          f"{fact_type_version!r}, which is not a member of this "
                                          f"package's fact surface"))


def check_entry_facts(ctx: ValidationContext) -> None:
    """Pass 10d: a fact that starts a family's entry describes that entry and is not itself a member."""
    from packages.derivation.package_validation import MemberIssue

    declared = {fact_type_id: fact_type for (fact_type_id, _), fact_type in ctx.fact_types_by_key.items()}
    families = [citizen for _, citizen in ctx.resolved if citizen["schema"] == "source-family.v1"]
    members = {family["member_predicate"]["fact_type"] for family in families}
    for family in families:
        member = declared.get(family["member_predicate"]["fact_type"], {})
        for fact_type_id in family.get("entry_started_by", ()):
            fact_type = declared.get(fact_type_id)
            if fact_type is None or fact_type_id in members or fact_type["identity_keys"] != member.get("identity_keys"):
                ctx.issues.append(MemberIssue(family["id"], family["version"], "ENTRY_FACT_INVALID",
                                              f"{fact_type_id!r} must be a fact of this package with the identity keys "
                                              f"of the family's member fact, and not a member of any family"))


def check_field_refs(ctx: ValidationContext) -> None:
    """Pass 10c: a ref node's field names a property of its bound fact type (ADR-0067 Decision 4)."""
    issues = ctx.issues
    resolved = ctx.resolved
    parsed_rules = ctx.parsed_rules
    fact_types_by_key = ctx.fact_types_by_key
    binding_fact_types_local = ctx.binding_fact_types
    binding_versions = ctx.binding_versions

    # 10c. Field-ref load-time check (ADR-0067 Decision 4): a `ref` node's
    # optional `field` must name a property on the bound fact type's
    # value_schema.properties. Misspelled fields and field-on-scalar are
    # rejected here, never as a silent None/zero at evaluation.
    for pin, citizen in resolved:
        if not is_rule(citizen):
            continue
        parsed = ctx.parsed_rules[_corpus_key(pin["id"], pin["version"])]
        if not parsed.facts.ref_field_bindings:
            continue
        roots: list[tuple[tuple[str, str], ...]] = [
            tuple((ref.name, ref.field) for ref in parsed.when_facts.refs if ref.field is not None),
            tuple((ref.name, ref.field) for ref in parsed.value_facts.refs if ref.field is not None),
        ]
        if parsed.selection is not None:
            arms = [
                *parsed.selection.paths,
                *([parsed.selection.default] if parsed.selection.default is not None else []),
            ]
            roots.append(tuple(
                (ref.name, ref.field)
                for arm in arms
                for ref in (*arm.when_facts.refs, *arm.value_facts.refs)
                if ref.field is not None
            ))
            for arm in arms:
                roots.append(tuple(
                    (ref.name, ref.field) for ref in arm.when_facts.refs if ref.field is not None
                ))
                roots.append(tuple(
                    (ref.name, ref.field) for ref in arm.value_facts.refs if ref.field is not None
                ))
        for pairs in roots:
            if not pairs:
                continue
            issues.extend(_check_field_ref_pairs(
                str(citizen.get("id", "")),
                str(citizen.get("version", "")),
                pairs,
                {},
                binding_fact_types_local,
                fact_types_by_key=fact_types_by_key,
                binding_versions=binding_versions,
            ))
