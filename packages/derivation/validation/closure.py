"""Family reach, constrained closure and package admission constants."""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from packages.derivation.shapes import in_validation_graph


def _is_constrained(family: Mapping[str, Any]) -> bool:
    return bool(
        family.get("member_constraints")
        or family.get("identity_exclusivity")
        or family.get("itemizations")
        or family.get("completeness")
    )


def _constrained_closure(
    reached: Iterable[tuple[str, str]], families_by_id: Mapping[str, Mapping[str, Any]]
) -> set[tuple[str, str, str]]:
    """Widen along the published direct `projects_from` pin, preserving
    relationship, then keep only constrained families.

    `projects_from` is the exact `{id, version}` pin `source-family.v2`
    publishes (never a nested prototype shape). A pin resolves only when both
    its id and version match a family this closure already knows about;
    a missing id or a version mismatch does not resolve, and is never
    silently accepted by id alone. Rather than raising, the projecting
    (scalar) family itself is kept in the result regardless of its own
    `_is_constrained` verdict, so a consumer that reached it still declares a
    `.member-validation` prerequisite - one `check_validation_graph` cannot
    satisfy with a compiled producer, so `VALIDATION_PRODUCER_MISSING` fails
    the package deterministically through existing vocabulary instead of
    silently dropping the requirement.

    A genuine projection cycle - a self-pin, or a chain that loops back onto
    a family this same originating `reached` pair already walked through -
    gets the identical fail-closed treatment: the *originating*
    family/relationship pair, never whichever cycle member happened to close
    the loop, is added to the unresolved set. Ordinary reconvergence, where a
    later `reached` pair walks into a family an earlier pair already
    resolved, is not a cycle and is left untouched - each pair's own walk is
    tracked in a path local to that pair, distinct from the cross-pair `seen`
    memo that only prevents reprocessing.

    Traversal order over `reached` is sorted, never the ambient (hash-seed
    dependent) set order, and cycle membership is itself memoized in `cyclic`
    - not just each pair's own cycle verdict in `unresolved_projection` - so
    that a second, independently reached origin whose own chain later walks
    into a node already known to belong to a detected cycle also fails closed
    for its own originating pair, rather than exiting through the plain
    cross-pair `seen` memo hit silently. Without that second memo, which
    origin gets to complete its own walk and register the cycle - and which
    instead exits early through the plain `seen` hit - would depend on which
    pair this function happens to process first, reintroducing the same order
    dependency one level up.
    """
    seen: set[tuple[str, str]] = set()
    cyclic: set[tuple[str, str]] = set()
    unresolved_projection: set[str] = set()

    for start_family_id, start_relationship in sorted(reached):
        path: set[str] = set()
        family_id = start_family_id
        while True:
            node = (family_id, start_relationship)
            if family_id in path or node in cyclic:
                unresolved_projection.add(start_family_id)
                seen.add((start_family_id, start_relationship))
                cyclic.add(node)
                cyclic.update((visited, start_relationship) for visited in path)
                break
            if node in seen:
                break
            path.add(family_id)
            seen.add(node)
            family = families_by_id.get(family_id)
            if family is None:
                break
            projects = family.get("projects_from")
            if not isinstance(projects, dict):
                break
            target_id = projects.get("id")
            target_version = projects.get("version")
            target = families_by_id.get(target_id) if isinstance(target_id, str) else None
            if isinstance(target_id, str) and target is not None and target.get("version", "v1") == target_version:
                family_id = target_id
                continue
            unresolved_projection.add(family_id)
            break

    return {
        (family_id, families_by_id[family_id].get("version", "v1"), relationship)
        for family_id, relationship in seen
        if family_id in families_by_id
        and (family_id in unresolved_projection or _is_constrained(families_by_id[family_id]))
    }


def _validation_reach(
    member: Mapping[str, Any],
    families_by_id: Mapping[str, Mapping[str, Any]],
    families_by_subtotal: Mapping[str, str],
    derived_row_families: Mapping[str, set[str]],
) -> set[tuple[str, str, str]]:
    from packages.derivation.package_validation import _families_reached

    reached = (
        _families_reached(member, families_by_subtotal)
        if in_validation_graph(member) else set()
    )
    reached.update(
        (family, "itemizes_members") for family in derived_row_families.get(member["id"], set())
    )
    return _constrained_closure(reached, families_by_id)


def _predicate_depth(node: Any) -> int:
    if not isinstance(node, dict):
        return 0
    args = node.get("args")
    if isinstance(args, list) and args:
        return 1 + max(_predicate_depth(arg) for arg in args)
    return 1


_RULE_ROLES = frozenset({"computation", "applicability", "field-mapping", "cross-form-bridge"})
_SCOPE_KEYS = ("tax_year", "jurisdiction", "family")

# ADR-0061 Decision 5 non-confusion invariant (Finding 4 repair): Schedule D's
# own line 1a/8a producers may read only the direct `covered-st`/`covered-lt`
# symbols, never a `covered-w-*` (Form 8949 wash-sale) symbol - mirroring
# ADR-0059 Decision 7's non-confusion invariant for inbound carryovers. This
# is a structural package-validation kill-test, not an ad hoc string test on
# one file's raw text.
_LINE_1A_8A_NON_CONFUSION_IDS = frozenset({
    "tax.us.2025.rule.schedule-d-line1a-gain",
    "tax.us.2025.rule.schedule-d-line8a-gain",
})

# attachment-rule.v6 keeps the class authority in the source-family pin.  The
# terminal family token is the bounded class marker shared by the synthetic
# gate and the later class-specific families; it is not inferred from labels.
_V3_ADJUSTMENT_BINDINGS = {
    "nominee_distribution": ("Nominee Distribution", "nominee"),
    "accrued_interest": ("Accrued Interest", "accrued-interest"),
    "abp_adjustment": ("ABP Adjustment", "abp-adjustment"),
}

_V11_ADJUSTMENT_SLOTS = (
    ("tax.us.2025.scheduleb.adjustment.nominee", "tax.us.2025.interest.scheduleb-nominee-subtotal"),
    ("tax.us.2025.scheduleb.adjustment.accrued-interest", "tax.us.2025.interest.scheduleb-accrued-interest-subtotal"),
    ("tax.us.2025.scheduleb.adjustment.abp-adjustment", "tax.us.2025.interest.scheduleb-abp-adjustment-subtotal"),
)

# v6 migrated successor route: the legacy accrued-interest slot is dropped
# (the legacy input surface is retired for new obligations); nominee and
# abp-adjustment are unaffected, unrelated adjustment classes and remain.
_V6_ADJUSTMENT_SLOTS = (
    ("tax.us.2025.scheduleb.adjustment.nominee", "tax.us.2025.interest.scheduleb-nominee-subtotal"),
    ("tax.us.2025.scheduleb.adjustment.abp-adjustment", "tax.us.2025.interest.scheduleb-abp-adjustment-subtotal"),
)

# Bounded nominee-return successor route: legacy and dispatcher-B nominee
# subtotals are declared as an exclusive runtime union.  The derived subtotal
# has no source-family closure read; only the legacy and ABP families remain
# closure-backed slots.
_V7_ADJUSTMENT_SUBTOTALS = (
    "tax.us.2025.interest.scheduleb-nominee-subtotal",
    "tax.us.2025.interest.derived-nominee-subtotal",
    "tax.us.2025.interest.scheduleb-abp-adjustment-subtotal",
)
_V7_ADJUSTMENT_FAMILIES = (
    "tax.us.2025.scheduleb.adjustment.nominee",
    "tax.us.2025.scheduleb.adjustment.abp-adjustment",
)

# The v9 contract is deliberately recognized by exact identity rather than by
# a generic schema-version test.  General syntax remains schema-valid, but it
# does not acquire a runtime binding path merely by copying these fields.
_DECLARED_LINE2B_ID = "tax.us.2025.rule.form1040-line2b"
_DECLARED_LINE2B_VERSION = "v8"
_NOMINEE_AGGREGATE_ID = "tax.us.2025.rule.interest.derived-nominee-subtotal"
_NOMINEE_AGGREGATE_VERSION = "v1"
_NOMINEE_REDUCTION_ID = "tax.us.2025.rule.interest.nominee-reduction"
_NOMINEE_REDUCTION_VERSION = "v1"
_NOMINEE_REDUCTION_FACT_TYPE = "tax.us.2025.interest.nominee-reduction"
_NOMINEE_REDUCTION_SYMBOL_PREFIX = _NOMINEE_REDUCTION_FACT_TYPE + "|"
_DECLARED_LINE2B_BASE_REQUIRES = frozenset({
    "tax.us.2025.interest.b1-subtotal",
    "tax.us.2025.interest.b3-subtotal",
    "tax.us.2025.interest.oid-subtotal",
    "tax.us.2025.interest.non-form-subtotal",
    "tax.us.2025.interest.form1065-k1-box5-subtotal",
    "tax.us.2025.interest.b10-market-discount-subtotal",
    "tax.us.2025.interest.oid-b5-market-discount-subtotal",
    "tax.us.2025.interest.scheduleb-abp-adjustment-subtotal",
    "tax.us.2025.interest.current-year-adjustment-subtotal",
})
_DECLARED_LINE2B_LEGACY_SUBTOTAL = "tax.us.2025.interest.scheduleb-nominee-subtotal"
_DECLARED_LINE2B_DERIVED_SUBTOTAL = "tax.us.2025.interest.derived-nominee-subtotal"
_DECLARED_LINE2B_LEGACY_FAMILY = "tax.us.2025.scheduleb.adjustment.nominee"
_DECLARED_LINE2B_LEGACY_MEMBER = "tax.us.2025.scheduleb.adjustment.nominee.amount"

# Pairing-scoped current-year-adjustment subtotal consumed by line-2b v5
# (coexistence) and v6 (the migrated, single-subtractand successor).
# Derived, not a source-family slot: no require_closed / family pin.
_PAIRING_SCOPED_LINE2B_SUBTOTALS = (
    "tax.us.2025.interest.current-year-adjustment-subtotal",
)

# E14.2 (extended by ADR-0032): record-kind and contribution citizens are never
# permissible rule/package dependencies. Runs consume facts, not process accounts
# or contribution events.
_NON_INPUT_SCHEMAS = frozenset({"contribution.v1", "contribution-record.v1", "derivation-record.v1"})

# The closure-mapping schemas a package may carry. v3 adds the declared
# closure question; every admission point reads this one set (never a literal).
CLOSURE_MAPPING_SCHEMAS = frozenset({
    "source-closure-mapping.v1",
})

# The declared question for one missing filer-supplied fact (artifact-package.v39).
# Every admission point reads this one set (never a literal).
INPUT_QUESTION_SCHEMAS = frozenset({"input-question.v1"})
# ADR 0088: plain explanations and optional fixing fact types per (family_id, block_code).
FAMILY_BLOCK_EXPLANATION_SCHEMAS = frozenset({"family-block-explanation.v1"})
# ADR 0091: a plain explanation for one recorded answer value of one fact type
# whose declared question holds up a line.
ANSWER_EXPLANATION_SCHEMAS = frozenset({"answer-explanation.v1"})
CITATION_NAME_SCHEMAS = frozenset({"citation-name.v1"})

# ADR-0066 Decision 7: closed supported-semantic-schema set. A registry-valid
# member whose schema is absent here is rejected with MEMBER_SCHEMA_UNSUPPORTED
# rather than becoming an inert graph node. Membership is an explicit constant
# set, never inferred from artifact ids, tax-name substrings, or numeric
# version parsing. Includes only schemas the validator currently handles
# semantically, plus every schema accepted by the ratified package corpus.
# Registry-known predecessors without a handler (fact-type.v1,
# source-closure-mapping.v1) are intentionally excluded so they fail loud.
_SUPPORTED_SEMANTIC_SCHEMAS = frozenset({
    "bundle.v1",
    "checked-conclusion-binding.v1",
    "citation.v1",
    "dividend-universe.v1",
    "fact-type.v1",
    "form-field.v1",
    "migration-artifact.v1",
    *sorted(INPUT_QUESTION_SCHEMAS),
    *sorted(FAMILY_BLOCK_EXPLANATION_SCHEMAS),
    *sorted(ANSWER_EXPLANATION_SCHEMAS),
    *sorted(CITATION_NAME_SCHEMAS),
    "operation-semantics.v1",
    "parameter-declaration.v1",
    "quantity-vocabulary.v1",
    "role-canon.v1",
    *sorted(CLOSURE_MAPPING_SCHEMAS),
    "source-family.v1",
    "taxable-interest-composition.v1",
    "rule-artifact.v1",
    "attachment-rule.v1",
}) | _NON_INPUT_SCHEMAS
