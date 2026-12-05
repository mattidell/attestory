"""Closed-package validation as a contained, recorded outcome.

ADR-0006 decisions 6 and 7. A package is a closed manifest: exact member
versions, scope cross-checked per member as content (year/jurisdiction never
in ids), closure in both directions, and unique output ownership. This
validator wires those checks to the *published* schemas and, crucially,
never lets one bad member abort the whole run (decision 3): a schema-invalid
or absent member becomes a recorded issue while the rest of the package is
still checked. The result is data the derivation record can carry.

The it2 attack corpus is the acceptance bar (round-2 adversary parity):
- parity 1 (blast radius): one invalid member is contained, not fatal.
- parity 3 (duplicate output): two members publishing one symbol is rejected.
- parity 6 (package closure): a referenced parameter/table not in the
  package is rejected.
- attack 5 (year identity): a member whose scope disagrees with the package
  scope is rejected; identity never rides in the id.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, TypeVar

from packages.kernel.schema_registry import SchemaValidationError
from packages.derivation.loader import DerivationSchemas, PACKAGE_SCHEMA
from packages.derivation.schema_capabilities import (
    ALL_EXECUTABLE_RULE_AND_ATTACHMENT_SCHEMAS,
    ALL_VALIDATION_GRAPH_SCHEMAS,
    ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS,
    ATTACHMENT_BFS_SCHEMAS,
    ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS,
    ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS,
    ATTACHMENT_EXECUTABLE_SCHEMAS,
    ATTACHMENT_ROW_SET_SCHEMAS,
    PACKAGE_EXACT_ENTRYPOINT_SCHEMAS,
    PACKAGE_READER_ROLE_SCHEMAS,
    PACKAGE_UNIVERSE_GUARD_SCHEMAS,
    RULE_ARTIFACT_SCHEMAS,
    RULE_DECLARED_REFS_OUTSIDE_REQUIRES,
    RULE_FIELD_REF_SCHEMAS,
    RULE_FIELD_REF_TOP_LEVEL_SCHEMAS,
    RULE_LINE2B_V9_SCHEMAS,
    RULE_LINK_COUNT_SCHEMAS,
    RULE_LINK_COVERAGE_SCHEMAS,
    RULE_READER_ROLE_SCHEMAS,
    RULE_REQUIRE_PAIRED_SCHEMAS,
    RULE_SHARED_KEY_COUNT_SCHEMAS,
    RULE_SUBJECT_OPTIONAL_SCHEMAS,
    RULE_SUBJECT_SCHEMAS,
    RULE_V13_SELECTION_SCHEMAS,
)
from packages.tax.schedule1_adjustments_succession import (
    MIGRATION_ID,
    NO_RRB_ID,
    NON_SCHEDULE1_SCOPE_IDS,
    PREDECESSOR_IDS,
    SUCCESSOR_BUNDLE_ID,
    SUCCESSOR_IDS,
)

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


def _families_reached(
    citizen: Mapping[str, Any], families_by_subtotal: Mapping[str, str]
) -> set[tuple[str, str]]:
    """(family_id, relationship) pairs this citizen structurally touches."""
    reached: set[tuple[str, str]] = set()
    schema = citizen.get("schema")

    if schema in RULE_ARTIFACT_SCHEMAS:
        for symbol in citizen.get("requires", []):
            if symbol in families_by_subtotal:
                reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for expression in _rule_expression_nodes(citizen):
            for family_id in _iter_source_sets(expression):
                reached.add((family_id, "itemizes_members"))

    elif schema in ATTACHMENT_EXECUTABLE_SCHEMAS:
        requirement = citizen.get("requirement", {})
        for symbol in requirement.get("subtotals", []):
            if symbol in families_by_subtotal:
                reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for trigger in requirement.get("triggers", []):
            if not isinstance(trigger, dict):
                continue
            for symbol in trigger.get("subtotals", []):
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for item in citizen.get("itemizations", []):
            for family_id in _iter_source_sets(item):
                reached.add((family_id, "itemizes_members"))
            for row_set in item.get("row_sets", []):
                symbol = row_set.get("subtotal_symbol")
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))
            tie = item.get("tie_out", {})
            for symbol in [tie.get("line_symbol")] + list(tie.get("positive_subtotals", [])):
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))

    return reached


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
    reached = (
        _families_reached(member, families_by_subtotal)
        if member.get("schema") in ALL_VALIDATION_GRAPH_SCHEMAS else set()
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
_RULE_ARTIFACT_SCHEMAS = RULE_ARTIFACT_SCHEMAS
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
_NON_INPUT_SCHEMAS = frozenset({
    "contribution.v1",
    "contribution-record.v1",
    "derivation-record.v1",
    "derivation-record.v2",
    "derivation-record.v3",
    "derivation-record.v4",
    "derivation-record.v5",
    "derivation-record.v6",
    "derivation-record.v7",
    "derivation-record.v8",
    "derivation-record.v9",
    "derivation-record.v10",
    "derivation-record.v11",
})

# The closure-mapping schemas a package may carry. v3 adds the declared
# closure question; every admission point reads this one set (never a literal).
CLOSURE_MAPPING_SCHEMAS = frozenset({
    "source-closure-mapping.v2",
    "source-closure-mapping.v3",
    "source-closure-mapping.v4",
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
    "bundle.v2",
    "checked-conclusion-binding.v1",
    "citation.v1",
    "dividend-universe.v1",
    "dividend-universe.v2",
    "dividend-universe.v3",
    "dividend-universe.v4",
    "fact-type.v2",
    "form-field.v1",
    "form-field.v2",
    "form-field.v3",
    "migration-artifact.v1",
    *sorted(INPUT_QUESTION_SCHEMAS),
    *sorted(FAMILY_BLOCK_EXPLANATION_SCHEMAS),
    *sorted(ANSWER_EXPLANATION_SCHEMAS),
    *sorted(CITATION_NAME_SCHEMAS),
    "operation-semantics.v1",
    "operation-semantics.v2",
    "parameter-declaration.v1",
    "quantity-vocabulary.v1",
    "quantity-vocabulary.v2",
    "quantity-vocabulary.v3",
    "quantity-vocabulary.v4",
    "quantity-vocabulary.v5",
    "quantity-vocabulary.v6",
    "quantity-vocabulary.v7",
    "quantity-vocabulary.v8",
    "quantity-vocabulary.v9",
    "quantity-vocabulary.v10",
    "quantity-vocabulary.v11",
    "quantity-vocabulary.v12",
    "role-canon.v1",
    *sorted(CLOSURE_MAPPING_SCHEMAS),
    "source-family.v1",
    "source-family.v2",
    "taxable-interest-composition.v1",
}) | ALL_EXECUTABLE_RULE_AND_ATTACHMENT_SCHEMAS | _NON_INPUT_SCHEMAS


@dataclass(frozen=True)
class MemberIssue:
    """One thing wrong with one member, named so a record can carry it."""

    member_id: str
    version: str
    code: str
    detail: str


@dataclass(frozen=True)
class CitationResolution:
    """One exact package citation resolved without external legal claims."""

    citation_id: str
    version: str
    status: str = "statically_resolved"


@dataclass(frozen=True)
class PackageValidation:
    """A contained validation outcome for one package against a corpus."""

    package_id: str
    ok: bool
    issues: tuple[MemberIssue, ...]
    output_owners: dict[str, str]
    citation_resolutions: tuple[CitationResolution, ...]
    resolved_members: tuple[dict[str, Any], ...] = ()


class PackageIntegrityError(ValueError):
    """An offered package is not the immutable published instance."""


def package_instance_checksum(package: Mapping[str, Any]) -> str:
    """Return the SHA-256 of canonical package bytes, excluding its checksum.

    ``package_checksum`` records the checksum rather than participating in its
    own digest. The published-package registry pins that same digest by exact
    package id/version, so recomputing the field after an in-place edit cannot
    rewrite an already published package version.
    """
    body = {key: value for key, value in package.items() if key != "package_checksum"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def citizen_checksum(citizen: dict[str, Any]) -> str:
    """Return the SHA-256 of canonical citizen bytes."""
    canonical = json.dumps(citizen, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_published_package_checksums(path: Path) -> dict[tuple[str, str], str]:
    """Load the small publication registry for immutable package instances."""
    document: dict[str, Any] = json.loads(path.read_text("utf-8"))
    entries = document.get("packages")
    if not isinstance(entries, list):
        raise PackageIntegrityError(f"{path}: packages must be an array")
    registry: dict[tuple[str, str], str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise PackageIntegrityError(f"{path}: package entry must be an object")
        package_id = entry.get("id")
        version = entry.get("version")
        checksum = entry.get("checksum")
        if not isinstance(package_id, str) or not isinstance(version, str):
            raise PackageIntegrityError(f"{path}: package entry needs string id and version")
        if not isinstance(checksum, str) or len(checksum) != 64:
            raise PackageIntegrityError(f"{path}: package entry {package_id}@{version} has invalid checksum")
        key = (package_id, version)
        if key in registry:
            raise PackageIntegrityError(f"{path}: duplicate package entry {package_id}@{version}")
        registry[key] = checksum
    return registry


def load_published_citizen_checksums(path: Path) -> dict[tuple[str, str], str]:
    """Load the publication registry for immutable citizen bytes."""
    document: dict[str, Any] = json.loads(path.read_text("utf-8"))
    entries = document.get("citizens", [])
    if not isinstance(entries, list):
        raise PackageIntegrityError(f"{path}: citizens must be an array")
    registry: dict[tuple[str, str], str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise PackageIntegrityError(f"{path}: citizen entry must be an object")
        citizen_id = entry.get("id")
        version = entry.get("version")
        checksum = entry.get("checksum")
        if not isinstance(citizen_id, str) or not isinstance(version, str):
            raise PackageIntegrityError(f"{path}: citizen entry needs string id and version")
        if not isinstance(checksum, str) or len(checksum) != 64:
            raise PackageIntegrityError(f"{path}: citizen entry {citizen_id}@{version} has invalid checksum")
        key = (citizen_id, version)
        if key in registry:
            raise PackageIntegrityError(f"{path}: duplicate citizen entry {citizen_id}@{version}")
        registry[key] = checksum
    return registry


def verify_published_package(
    package: Mapping[str, Any], published_checksums: Mapping[tuple[str, str], str]
) -> None:
    """Reject an unpublished, corrupted, or rewritten package instance."""
    package_id = package.get("id")
    version = package.get("version")
    recorded = package.get("package_checksum")
    if not isinstance(package_id, str) or not isinstance(version, str):
        raise PackageIntegrityError("package needs string id and version")
    if not isinstance(recorded, str):
        raise PackageIntegrityError(f"{package_id}@{version}: package_checksum is missing")
    actual = package_instance_checksum(package)
    if recorded != actual:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_CHECKSUM_MISMATCH")
    published = published_checksums.get((package_id, version))
    if published is None:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_UNPUBLISHED")
    if actual != published:
        raise PackageIntegrityError(f"{package_id}@{version}: PACKAGE_VERSION_REWRITE")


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
    issues: list[MemberIssue] = []
    fact_ids = {fact_id for fact_id, _version in fact_surface}

    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_LINK_COVERAGE_SCHEMAS:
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
                if other.get("schema") in _RULE_ARTIFACT_SCHEMAS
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


def _core_calculations_version_number(package: Mapping[str, Any]) -> int | None:
    """The numeric version of a core-calculations package, else ``None``."""
    version = package.get("version")
    if package.get("id") != "tax.us.2025.package.core-calculations" or not isinstance(version, str):
        return None
    if not version.startswith("v") or not version[1:].isdigit():
        return None
    return int(version[1:])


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
        if schema in {"bundle.v1", "bundle.v2"}:
            facts = citizen.get("fact_types", ())
        elif schema == "fact-type.v2":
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
    issues: list[MemberIssue] = []
    fact_ids = {fact_id for fact_id, _version in fact_types_by_key}

    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_SUBJECT_SCHEMAS:
            continue

        subject = citizen.get("subject")
        subject_key = _exact_pin_key(subject)
        subject_type = fact_types_by_key.get(subject_key) if subject_key is not None else None
        # rule-artifact.v13 makes ``subject`` optional (ADR 0077): a rule
        # without one is a return-level rule, and its schema already
        # refuses ``joined`` without ``subject``. v11 and v12 require it.
        # v14 (ADR 0078) carries the same optional-subject shape unchanged.
        return_level = (
            citizen.get("schema") in RULE_SUBJECT_OPTIONAL_SCHEMAS and subject is None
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

        if citizen.get("schema") in RULE_LINK_COUNT_SCHEMAS:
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
    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_SHARED_KEY_COUNT_SCHEMAS:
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
    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_REQUIRE_PAIRED_SCHEMAS:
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
    issues: list[MemberIssue] = []
    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_ARTIFACT_SCHEMAS:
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


def v13_selection_declarations(citizen: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The paths and the default of a v13 (or v14) ``selection``, in declared order."""
    if citizen.get("schema") not in RULE_V13_SELECTION_SCHEMAS:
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
        or member.get("schema") not in RULE_SUBJECT_SCHEMAS
        or member.get("role") != "computation"
        or total.get("schema") not in RULE_V13_SELECTION_SCHEMAS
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
    issues: list[MemberIssue] = []
    publishers: dict[str, list[Mapping[str, Any]]] = {}
    for _pin, candidate in resolved:
        if candidate.get("schema") in RULE_ARTIFACT_SCHEMAS and isinstance(candidate.get("publishes"), str):
            publishers.setdefault(candidate["publishes"], []).append(candidate)
    fact_surface = {
        (str(c.get("id")), str(c.get("version")))
        for _p, c in resolved if c.get("schema") == "fact-type.v2"
    }
    fact_surface.update(
        (str(f.get("id")), str(f.get("version")))
        for _p, c in resolved if c.get("schema") in ("bundle.v1", "bundle.v2")
        for f in c.get("fact_types", []) if isinstance(f, Mapping)
    )
    families = {
        (str(c.get("id")), str(c.get("version"))): c
        for _p, c in resolved if c.get("schema") in ("source-family.v1", "source-family.v2")
    }
    family_members = {
        family_id: str(family.get("member_predicate", {}).get("fact_type"))
        for (family_id, _version), family in families.items()
        if isinstance(family.get("member_predicate"), Mapping)
    }

    from packages.tax.loader import selection_collect_satisfied_by_family
    collect_by_family = selection_collect_satisfied_by_family(
        str(package.get("id") or ""), str(package.get("version") or ""),
    )

    for pin, citizen in resolved:
        if citizen.get("schema") not in RULE_V13_SELECTION_SCHEMAS or "selection" not in citizen:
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
            if collect_by_family and declaration is not default:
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
    if package.get("schema") not in PACKAGE_READER_ROLE_SCHEMAS:
        return []
    issues: list[MemberIssue] = []
    role_rules = [
        (pin, rule) for pin, rule in resolved
        if rule.get("schema") in RULE_READER_ROLE_SCHEMAS
        and isinstance(rule.get("reader_role"), str)
    ]
    for pin, rule in resolved:
        if rule.get("schema") in RULE_READER_ROLE_SCHEMAS and "lineNote" in rule and rule.get("reader_role") != "bare-statement-conclusion":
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


_BOUNDED_SELECTION_DYNAMIC_OPS = frozenset({
    "bound_sources",
    "bracket_fold",
    "category_literal",
    "categorical_compare",
    "collect",
    "collect_categorical_all_equal",
    "conditional_dependency_set",
    "count",
    "parameter",
    "range_lookup",
    "require_closed",
    "round",
})


def _iter_bounded_selection_dynamic_ops(expr: Any) -> Iterable[str]:
    """Yield dynamic evaluator nodes outside the bounded path contract.

    The v9 expression grammar is intentionally broader than the selected
    nominee path.  A path/default may use ordinary refs and arithmetic, but a
    source-set, parameter, table, categorical, rounding, or conditional
    dependency node would need its own declaration and provenance surface.
    Reject every such node here rather than letting one of the older walkers
    miss a newly-added operation (for example ``count`` or
    ``conditional_dependency_set``).
    """
    if isinstance(expr, dict):
        op = expr.get("op")
        if isinstance(op, str) and op in _BOUNDED_SELECTION_DYNAMIC_OPS:
            yield op
        for value in expr.values():
            yield from _iter_bounded_selection_dynamic_ops(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_bounded_selection_dynamic_ops(item)


def _rule_expression_nodes(citizen: Mapping[str, Any]) -> tuple[Any, ...]:
    """Return every expression declared by an ordinary or v9 rule.

    v9 keeps the evaluator grammar unchanged but moves the selected line-2b
    expressions under ``selection``.  The aggregate producer has no value
    expression.  Centralizing this walk keeps package reachability,
    parameter closure, and the structural guards honest without inventing a
    second expression language.
    """
    nodes: list[Any] = [citizen.get("when"), citizen.get("value")]
    selection = citizen.get("selection")
    if isinstance(selection, Mapping):
        nodes.append(selection)
        for path in selection.get("paths", []):
            if isinstance(path, Mapping):
                nodes.extend((path.get("when"), path.get("value")))
        default = selection.get("default")
        if isinstance(default, Mapping):
            nodes.extend((default.get("when"), default.get("value")))
    return tuple(nodes)


def _iter_ref_field_bindings(expr: Any) -> Iterable[tuple[str, str]]:
    """Yield ``(name, field)`` for every ``ref`` node that names a field."""
    if isinstance(expr, dict):
        if (
            expr.get("op") == "ref"
            and isinstance(expr.get("name"), str)
            and isinstance(expr.get("field"), str)
        ):
            yield expr["name"], expr["field"]
        for value in expr.values():
            yield from _iter_ref_field_bindings(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_ref_field_bindings(item)


FIELD_REF_UNKNOWN_FIELD = "FIELD_REF_UNKNOWN_FIELD"
FIELD_REF_NOT_OBJECT = "FIELD_REF_NOT_OBJECT"


def _fact_type_for_pin(
    fact_type_id: str,
    version: str | None,
    fact_types_by_id: Mapping[str, Mapping[str, Any]],
    fact_types_by_key: Mapping[tuple[str, str], Mapping[str, Any]] | None,
) -> Mapping[str, Any] | None:
    """The fact type a binding names. Several versions and no pin do not collapse."""
    if fact_types_by_key is not None and version is not None:
        return fact_types_by_key.get((fact_type_id, version))
    if fact_types_by_key is not None:
        matches = [fact for (fact_id, _fact_version), fact in fact_types_by_key.items() if fact_id == fact_type_id]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            return None
    return fact_types_by_id.get(fact_type_id)


def check_field_ref_bindings(
    citizen: Mapping[str, Any],
    fact_types_by_id: Mapping[str, Mapping[str, Any]],
    binding_fact_types: Mapping[str, str],
    *,
    fact_types_by_key: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    binding_versions: Mapping[str, str] | None = None,
) -> list[MemberIssue]:
    """Reject ``field`` selectors the bound fact type cannot support.

    ADR-0067 Decision 4: a misspelled field, a field on a fact type with no
    ``value_schema.properties``, and a field on a scalar fact type all fail
    closed at load time — never a silent None/zero at evaluation.

    When ``binding_versions`` is supplied, the lookup is the binding's exact
    ``(id, version)``. A sibling version of the same id is not consulted.
    Callers that only have an id-keyed map keep that map.
    """
    issues: list[MemberIssue] = []
    pin_id = str(citizen.get("id", ""))
    pin_version = str(citizen.get("version", ""))
    seen: set[tuple[str, str]] = set()
    for expr_key in ("when", "value"):
        for symbol, field in _iter_ref_field_bindings(citizen.get(expr_key)):
            key = (symbol, field)
            if key in seen:
                continue
            seen.add(key)
            fact_type_id = binding_fact_types.get(symbol, symbol)
            version = None if binding_versions is None else binding_versions.get(symbol)
            fact_type = _fact_type_for_pin(
                fact_type_id, version, fact_types_by_id, fact_types_by_key,
            )
            if fact_type is None:
                issues.append(MemberIssue(
                    pin_id, pin_version, FIELD_REF_UNKNOWN_FIELD,
                    f"field-ref binds symbol {symbol!r} (fact type "
                    f"{fact_type_id!r}), which is not a known fact type in "
                    f"this package's surface",
                ))
                continue
            value_schema = fact_type.get("value_schema")
            properties = value_schema.get("properties") if isinstance(value_schema, dict) else None
            if not isinstance(properties, dict):
                issues.append(MemberIssue(
                    pin_id, pin_version, FIELD_REF_NOT_OBJECT,
                    f"field-ref names {field!r} on {fact_type_id!r}, which "
                    f"has no value_schema.properties (scalar or non-object "
                    f"fact types cannot be field-indexed)",
                ))
                continue
            if field not in properties:
                issues.append(MemberIssue(
                    pin_id, pin_version, FIELD_REF_UNKNOWN_FIELD,
                    f"field-ref names {field!r} on {fact_type_id!r}, which "
                    f"has no such property in its value_schema "
                    f"(known: {sorted(properties)})",
                ))
    return issues


def _iter_cds_member_names(expr: Any) -> Iterable[str]:
    """Yield ``ref`` names declared as ``conditional_dependency_set`` members.

    ADR-0037's node names its active dependency set in one closed list; this
    is a narrower cousin of ``_iter_ref_names`` used only to locate the
    declared-absence symbols ADR-0038's domain guard must check, never the
    ordinary reads elsewhere in the expression tree.
    """
    if isinstance(expr, dict):
        if expr.get("op") == "conditional_dependency_set":
            for member in expr.get("members", []):
                if isinstance(member, dict) and member.get("op") == "ref" and isinstance(member.get("name"), str):
                    yield member["name"]
        for value in expr.values():
            yield from _iter_cds_member_names(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_cds_member_names(item)


def _iter_category_literal_fact_types(expr: Any) -> Iterable[str]:
    """Yield fact type ids named by ``category_literal`` nodes anywhere in
    an expression tree - the signal that a symbol is read categorically,
    not merely present as an ordinary numeric/other conditional_dependency_
    set member."""
    if isinstance(expr, dict):
        if expr.get("op") == "category_literal":
            fact_type = expr.get("fact_type")
            fact_type_id = fact_type.get("id") if isinstance(fact_type, dict) else fact_type
            if isinstance(fact_type_id, str):
                yield fact_type_id
        for value in expr.values():
            yield from _iter_category_literal_fact_types(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_category_literal_fact_types(item)


def _iter_category_literal_fact_type_pins(expr: Any) -> Iterable[tuple[str, str]]:
    """Yield ``(id, version)`` exact pins named by ``category_literal`` nodes.

    Unlike ``_iter_category_literal_fact_types``, which discards the version
    for check 10a's domain guard, this keeps it: an exact pin declares a
    specific fact-type version, and a package that no longer admits that
    exact version as a member has silently changed what the citizen actually
    validates against without changing the citizen's own declared bytes.
    """
    if isinstance(expr, dict):
        if expr.get("op") == "category_literal":
            fact_type = expr.get("fact_type")
            if isinstance(fact_type, dict):
                fact_type_id = fact_type.get("id")
                fact_type_version = fact_type.get("version")
                if isinstance(fact_type_id, str) and isinstance(fact_type_version, str):
                    yield (fact_type_id, fact_type_version)
        for value in expr.values():
            yield from _iter_category_literal_fact_type_pins(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_category_literal_fact_type_pins(item)


def _is_yes_no_domain(value_schema: dict[str, Any]) -> bool:
    """Whether ``value_schema`` declares the closed {yes, no} categorical domain.

    ADR-0038 production condition 1 requires the *domain*, not one specific
    JSON serialization of it. Two spellings are accepted as equivalent,
    because the corpus uses both for the identical closed {yes, no} domain:

    - ``{"enum": ["yes", "no"]}``
    - ``{"type": "string", "enum": ["yes", "no"]}``

    Both require the enum to be *exactly* ``{"yes", "no"}`` (no additional
    values), and when ``type`` is present it must be ``"string"`` (rejecting
    booleans and any other incompatible type). No other key is tolerated:
    this is a bounded recognition of two equivalent spellings, not general
    JSON-Schema equivalence, so a materially different schema (extra
    constraints, a different structure) still fails.
    """
    keys = set(value_schema)
    if keys not in ({"enum"}, {"type", "enum"}):
        return False
    if "type" in value_schema and value_schema["type"] != "string":
        return False
    domain = value_schema.get("enum")
    return isinstance(domain, list) and set(domain) == {"yes", "no"} and len(domain) == 2


def compile_validation_graph(
    resolved_members: list[dict[str, Any]],
    families_by_id: dict[str, dict[str, Any]],
    families_by_subtotal: dict[str, str],
    schemas: DerivationSchemas | None = None,
    *,
    derived_row_families: Mapping[str, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Compile reachability-derived synthesized producers/edges (ADR-0066).

    Reachability, not authoring, creates the `<family>.member-validation`
    prerequisite: a consumer's own `requires`/`requirement` is never trusted
    as the edge source, only mutated here from what it structurally reaches.
    When ``schemas`` is supplied, every synthesized producer is validated
    against the real `rule-artifact.v5` shape before it is returned as part
    of the resolved graph - an internal invariant, so a shape defect here is
    a loud programming error, never a contained `MemberIssue`.
    """
    compiled: list[dict[str, Any]] = []
    row_families = derived_row_families or {}
    constrained_families = {f_id for f_id, f in families_by_id.items() if _is_constrained(f)}

    for member in resolved_members:
        required_tuples = _validation_reach(
            member, families_by_id, families_by_subtotal, row_families,
        )
        required_family_ids = {req[0] for req in required_tuples}

        if required_family_ids:
            member = dict(member)
            key = "validation_requires" if v13_selection_declarations(member) else "requires"
            if key == "validation_requires" and member.get("publishes") not in families_by_subtotal:
                member["validation_on_default"] = False
            requires = list(member.get(key) or [])
            for family_id in sorted(required_family_ids):
                symbol = family_id + ".member-validation"
                if symbol not in requires:
                    requires.append(symbol)
            member[key] = requires
        compiled.append(member)

    for family_id in sorted(constrained_families):
        symbol = f"{family_id}.member-validation"
        producer = {
            "schema": "rule-artifact.v5",
            "id": f"{family_id}.member-validation.synthesized",
            "version": families_by_id[family_id].get("version", "v1"),
            "scope": families_by_id[family_id].get("scope", {
                "tax_year": 2025,
                "jurisdiction": "us",
                "family": family_id
            }),
            "role": "computation",
            "publishes": symbol,
            "requires": [],
            "pins": [],
            "when": True,
            "value": True,
            "blocked": {
                "code": "FAMILY_VALIDATION_BLOCKED",
                "missing": []
            }
        }
        if schemas is not None:
            schemas.validate_declared(producer)
        compiled.append(producer)
    return compiled

def check_validation_graph(
    compiled_members: list[dict[str, Any]],
    families_by_id: dict[str, dict[str, Any]],
    families_by_subtotal: dict[str, str],
    package_id: str,
    *,
    derived_row_families: Mapping[str, set[str]] | None = None,
) -> list[MemberIssue]:
    issues: list[MemberIssue] = []

    # Compute produced symbols
    produced: dict[str, list[str]] = {}
    for member in compiled_members:
        pub = member.get("publishes")
        if isinstance(pub, str) and pub:
            produced.setdefault(pub, []).append(member["id"])

    # Check VALIDATION_PRODUCER_AMBIGUOUS
    for symbol, owners in produced.items():
        if symbol.endswith(".member-validation") and len(owners) > 1:
            issues.append(MemberIssue(
                package_id, "", "VALIDATION_PRODUCER_AMBIGUOUS",
                f"package already publishes validation symbol {symbol!r}, preventing synthesis"
            ))

    row_families = derived_row_families or {}
    for member in compiled_members:
        schema_val = member.get("schema")
        authored_accounting = schema_val in ALL_VALIDATION_GRAPH_SCHEMAS
        if not authored_accounting and member["id"] not in row_families:
            continue

        artifact_id = member["id"]
        required_tuples = _validation_reach(
            member, families_by_id, families_by_subtotal, row_families,
        )

        # Check SYNTHESIZED_PREREQUISITE_OMITTED over every compiled consumer
        # class that can receive a validation prerequisite - rule and
        # attachment alike; omitting an edge is causal regardless of which
        # consumer class removed it.
        dependencies = [*member.get("requires", []), *member.get("validation_requires", [])]
        requires = set(dependencies)
        for family_id, _, _ in required_tuples:
            symbol = family_id + ".member-validation"
            if symbol not in requires:
                issues.append(MemberIssue(
                    artifact_id, member.get("version", ""), "SYNTHESIZED_PREREQUISITE_OMITTED",
                    f"consumer requires validation for constrained family {family_id!r} but lacks the "
                    f"synthesized prerequisite {symbol!r} in its requires list"
                ))

        # Check FAMILY_ACCOUNTING_NOT_DECLARED, FAMILY_ACCOUNTING_UNREACHED.
        # A declared pair this artifact does not structurally reach is extra
        # intent - `FAMILY_ACCOUNTING_UNREACHED` - whether the named family is
        # merely unreached, unconstrained, or absent from the package
        # entirely; there is no separate "unresolved" accounting code.
        declared = {
            (entry["family"]["id"], entry["family"]["version"], entry["relationship"])
            for entry in member.get("accounts_for", [])
        }
        # Derived row authority is declared by the attachment. The publisher
        # schema has no accounts_for for the inferred edge.
        expected_accounting = _validation_reach(member, families_by_id, families_by_subtotal, {})
        for req in sorted(expected_accounting - declared):
            issues.append(MemberIssue(
                artifact_id, member.get("version", ""), "FAMILY_ACCOUNTING_NOT_DECLARED",
                f"artifact reaches constrained family {req[0]!r} via {req[2]!r} but does not declare accounting for it"
            ))
        for dec in sorted(declared - expected_accounting):
            issues.append(MemberIssue(
                artifact_id, member.get("version", ""), "FAMILY_ACCOUNTING_UNREACHED",
                f"accounts_for names family {dec[0]!r} with {dec[2]!r}, which this artifact does not structurally reach"
            ))

        # Check VALIDATION_PRODUCER_MISSING. A required symbol can lack a
        # producer because the family is genuinely unconstrained, because its
        # synthesized producer was authored and then removed, or because a
        # `projects_from` pin failed to resolve (Repair 5) - this message
        # names the symptom, not a specific stale cause.
        for req in dependencies:
            if req.endswith(".member-validation"):
                family_id = req[:-len(".member-validation")]
                if req not in produced:
                    issues.append(MemberIssue(
                        member["id"], member.get("version", ""), "VALIDATION_PRODUCER_MISSING",
                        f"requires {req!r} but no compiled member produces it (family {family_id!r} "
                        f"may be unconstrained, its synthesized producer may be missing, or a "
                        f"projects_from pin naming it may be unresolved)"
                    ))

    return issues


def _version_at_least(version: object, minimum: int) -> bool:
    """True when a "vN" version string names N >= minimum (a malformed version is not)."""
    text = str(version)
    return text.startswith("v") and text[1:].isdigit() and int(text[1:]) >= minimum


def validate_package(
    package: dict[str, Any],
    corpus: dict[tuple[str, str], dict[str, Any]],
    schemas: DerivationSchemas,
    published_citizen_checksums: Mapping[tuple[str, str], str] | None = None,
    *,
    corpus_checksums: Mapping[tuple[str, str], str] | None = None,
) -> PackageValidation:
    """Validate a package against a corpus of (id, version) -> citizen.

    Never raises for citizen-level defects: each becomes a MemberIssue and
    validation continues, so the caller can record every problem at once and
    let unaffected members proceed.

    ``corpus_checksums`` optionally gives, per corpus key, the canonical
    ``citizen_checksum`` of that exact corpus body, already computed by the
    caller from the bytes the body was parsed from (the production
    resolver's member cache). A key it does not name is checksummed here.
    It changes no verdict: it only spares recomputing a digest the caller
    holds for the same bytes.

"""
    package_id = str(package.get("id", "<unidentified>"))

    try:
        schemas.validate_declared(package)
    except SchemaValidationError as exc:
        return PackageValidation(
            package_id=package_id,
            ok=False,
            issues=(MemberIssue(package_id, str(package.get("version", "")), "PACKAGE_SCHEMA_INVALID", str(exc)),),
            output_owners={},
            citation_resolutions=(),
            resolved_members=(),
        )

    package_scope = {key: package["scope"].get(key) for key in _SCOPE_KEYS}
    issues: list[MemberIssue] = []
    resolved: list[tuple[dict[str, Any], dict[str, Any]]] = []  # (pin, citizen)

    for pin in package["members"]:
        key = _corpus_key(pin["id"], pin["version"])
        citizen = corpus.get(key)
        if citizen is None:
            issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_ABSENT", "member not present in corpus"))
            continue
        try:
            schemas.validate_declared(citizen)
        except SchemaValidationError as exc:
            issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_SCHEMA_INVALID", str(exc)))
            continue

        declared_schema = citizen["schema"]
        if declared_schema not in _SUPPORTED_SEMANTIC_SCHEMAS:
            issues.append(MemberIssue(
                pin["id"],
                pin["version"],
                "MEMBER_SCHEMA_UNSUPPORTED",
                f"member {pin['id']!r} declares unsupported semantic schema {declared_schema!r}",
            ))
            continue

        if published_citizen_checksums is not None:
            expected_checksum = published_citizen_checksums.get(key)
            if expected_checksum is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_UNPUBLISHED", "member not in publication registry"))
                continue
            actual_checksum = (corpus_checksums or {}).get(key) or citizen_checksum(citizen)
            if expected_checksum != actual_checksum:
                issues.append(MemberIssue(pin["id"], pin["version"], "MEMBER_CHECKSUM_MISMATCH", "member bytes do not match publication registry"))
                continue

        resolved.append((pin, citizen))

    member_ids = {pin["id"] for pin in package["members"]}
    citation_keys = {
        _corpus_key(pin["id"], pin["version"])
        for pin, citizen in resolved
        if citizen["schema"] == "citation.v1" and pin["role"] == "citation"
    }
    parameter_keys = {
        _corpus_key(pin["id"], pin["version"])
        for pin, citizen in resolved
        if citizen["schema"] == "parameter-declaration.v1"
    }
    parameter_versions_by_id: dict[str, set[str]] = {}
    for param_id, param_version in parameter_keys:
        parameter_versions_by_id.setdefault(param_id, set()).add(param_version)
    for pin, citizen in resolved:
        if citizen.get("schema") not in _RULE_ARTIFACT_SCHEMAS:
            continue
        for expression in _rule_expression_nodes(citizen):
            for param_id in _iter_parameter_and_table_refs(expression):
                if len(parameter_versions_by_id.get(param_id, ())) > 1:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "AMBIGUOUS_UNVERSIONED_PARAMETER",
                        f"unversioned parameter/table reader {param_id!r} resolves multiple versions; use an exact-version operation or remove the ambiguous reader",
                    ))
    produced: dict[str, list[str]] = {}

    admitted = package.get("admitted_schemas", [])
    has_admitted = "admitted_schemas" in package

    # 1. Fact surface compilation Q(P)
    fact_surface: set[tuple[str, str]] = set()
    fact_types_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    fact_quantities: dict[str, dict[str, Any]] = {}
    # Track 5c Round 2 (Defect 4, same class as Defect 2): keyed by the exact
    # ``(id, version)``, never by id alone. An id-only map lets whichever
    # declaration is processed last (bundle or standalone, in resolved-member
    # order) silently answer for every version of that id -- a binding that
    # pins a version with no default declared would validate anyway, because
    # some other version's default happened to occupy the id-only slot.
    fact_defaults: dict[tuple[str, str], dict[str, Any]] = {}

    for pin, citizen in resolved:
        if citizen["schema"] in {"bundle.v1", "bundle.v2"}:
            for ft in citizen.get("fact_types", []):
                fact_surface.add((ft["id"], ft.get("version", "v1")))
                fact_types_by_key[(ft["id"], ft.get("version", "v1"))] = ft
                if "quantity" in ft:
                    fact_quantities[ft["id"]] = ft["quantity"]
                if "optional_default" in ft:
                    fact_defaults[(ft["id"], ft.get("version", "v1"))] = ft["optional_default"]["parameter"]
        elif citizen["schema"] == "fact-type.v2":
            fact_surface.add((citizen["id"], citizen["version"]))
            fact_types_by_key[(citizen["id"], citizen["version"])] = citizen
            if "quantity" in citizen:
                fact_quantities[citizen["id"]] = citizen["quantity"]
            if "optional_default" in citizen:
                fact_defaults[(citizen["id"], citizen["version"])] = citizen["optional_default"]["parameter"]

    # 1b. An adopted migration artifact retires named predecessors from
    # F(P) (admission and binding). This is not a currency root; findings
    # already in a lattice displace only when the migration act is taken
    # up. Successors named by the artifact must remain in the surface.
    migrations = [
        (pin, citizen)
        for pin, citizen in resolved
        if citizen.get("schema") == "migration-artifact.v1"
    ]
    retired_predecessor_ids: set[str] = set()
    for pin, citizen in migrations:
        pairs = citizen.get("pairs") or []
        predecessors = [pair.get("predecessor") for pair in pairs]
        successors = [pair.get("successor") for pair in pairs]
        if citizen.get("id") == MIGRATION_ID:
            if tuple(predecessors) != PREDECESSOR_IDS or tuple(successors) != SUCCESSOR_IDS:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_PREDECESSOR_SET_INVALID",
                    "this succession must name exactly the T0-1 thirteen "
                    "predecessors and their thirteen successors; "
                    "no-rrb-or-foreign-social-benefit and the other nine "
                    "ss-benefits-scope members are not this migration",
                ))
            forbidden_predecessors = set(predecessors) & set(NON_SCHEDULE1_SCOPE_IDS)
            if NO_RRB_ID in predecessors or forbidden_predecessors:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_FORBIDDEN_PREDECESSOR",
                    "migration predecessor list names a type this succession "
                    "must not retire",
                ))
        for pair in pairs:
            predecessor_id = pair.get("predecessor")
            successor_id = pair.get("successor")
            if predecessor_id:
                retired_predecessor_ids.add(str(predecessor_id))
            if successor_id and not any(ft_id == successor_id for ft_id, _ver in fact_surface):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "MIGRATION_SUCCESSOR_NOT_ADMITTED",
                    f"migration successor {successor_id!r} is not in the "
                    f"package fact surface",
                ))
    if retired_predecessor_ids:
        fact_surface = {
            (ft_id, ver) for ft_id, ver in fact_surface
            if ft_id not in retired_predecessor_ids
        }
        fact_types_by_key = {
            key: value for key, value in fact_types_by_key.items()
            if key[0] not in retired_predecessor_ids
        }

    member_ids_for_succession = {pin["id"] for pin, _citizen in resolved}
    claims_succession = (
        any(citizen.get("id") == MIGRATION_ID for _pin, citizen in resolved)
        or SUCCESSOR_BUNDLE_ID in member_ids_for_succession
        or any(
            citizen.get("schema") in RULE_ARTIFACT_SCHEMAS
            and citizen.get("id") == "tax.us.2025.rule.ss-benefits-worksheet"
            and _version_at_least(citizen.get("version"), 3)
            for _pin, citizen in resolved
        )
    )
    if claims_succession:
        has_migration = any(citizen.get("id") == MIGRATION_ID for _pin, citizen in resolved)
        has_successor_bundle = SUCCESSOR_BUNDLE_ID in member_ids_for_succession
        has_worksheet_v3 = any(
            pin["id"] == "tax.us.2025.rule.ss-benefits-worksheet" and _version_at_least(pin["version"], 3)
            for pin, _citizen in resolved
        )
        if not (has_migration and has_successor_bundle and has_worksheet_v3):
            issues.append(MemberIssue(
                package_id, str(package.get("version", "")),
                "SUCCESSION_PACKAGE_INCOMPLETE",
                "a package that claims this succession must pin the migration "
                "citizen, the successor vocabulary bundle, and worksheet v3 or later",
            ))

    # 2. Member level checks
    for pin, citizen in resolved:
        pin_role = pin["role"]

        if has_admitted and citizen["schema"] not in admitted:
            issues.append(MemberIssue(pin["id"], pin["version"], "SCHEMA_NOT_ADMITTED",
                                       f"schema {citizen['schema']!r} not in admitted_schemas"))

        # E14.2 / ADR-0032: contribution and record citizens are not inputs.
        if citizen["schema"] in _NON_INPUT_SCHEMAS:
            issues.append(MemberIssue(
                pin["id"], pin["version"], "E14_2_FORBIDDEN_DEPENDENCY",
                f"schema {citizen['schema']!r} is not a permissible package dependency "
                f"(records and contributions are not rule inputs)",
            ))

        if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS:
            if pin_role != citizen["role"]:
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"package role {pin_role!r} != rule role {citizen['role']!r}"))
            bound_names = {
                name for expression in _rule_expression_nodes(citizen)
                for name in _iter_bound_source_names(expression)
            }
            from packages.tax.nominee_consequences import BOUND_SOURCE_RULE_IDS

            if bound_names and citizen["id"] not in BOUND_SOURCE_RULE_IDS:
                issues.append(MemberIssue(
                    pin["id"],
                    pin["version"],
                    "MEMBER_NO_BINDING_PATH",
                    f"bound_sources rule {citizen['id']!r} is not in the coordinator binding registry",
                ))
            if citizen["id"] in _LINE_1A_8A_NON_CONFUSION_IDS:
                confused_symbols = sorted({
                    name for name in (
                        set(citizen.get("requires", []))
                        | {
                            ref for expression in _rule_expression_nodes(citizen)
                            for ref in _iter_ref_names(expression)
                        }
                        | {
                            source_set for expression in _rule_expression_nodes(citizen)
                            for source_set in _iter_collect_source_sets(expression)
                        }
                        | {
                            source_set for expression in _rule_expression_nodes(citizen)
                            for source_set in _iter_require_closed_source_sets(expression)
                        }
                    )
                    if "covered-w" in name
                })
                if confused_symbols:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "LINE_1A_8A_PINS_COVERED_W",
                        f"line 1a/8a producer reads wash-sale (covered-w-*) symbol(s): "
                        f"{', '.join(confused_symbols)}",
                    ))
        elif citizen["schema"] in {
            "parameter-declaration.v1",
            "quantity-vocabulary.v1",
            "quantity-vocabulary.v2",
            "quantity-vocabulary.v3",
            "role-canon.v1",
        }:
            if pin_role != "parameter":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"parameter declared as role {pin_role!r}"))
        elif citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}:
            if pin_role != "form-field":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"form-field declared as role {pin_role!r}"))
        elif citizen["schema"] == "source-family.v1":
            if pin_role != "source-family":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"source-family declared as role {pin_role!r}"))
        elif citizen["schema"] in CLOSURE_MAPPING_SCHEMAS:
            if pin_role != "source-closure-mapping":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"source-closure-mapping declared as role {pin_role!r}"))
        elif citizen["schema"] in INPUT_QUESTION_SCHEMAS:
            if pin_role != "input-question":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"input-question declared as role {pin_role!r}"))
        elif citizen["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
            if pin_role != "family-block-explanation":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"family-block-explanation declared as role {pin_role!r}"))
        elif citizen["schema"] in ANSWER_EXPLANATION_SCHEMAS:
            if pin_role != "answer-explanation":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"answer-explanation declared as role {pin_role!r}"))
        elif citizen["schema"] in CITATION_NAME_SCHEMAS:
            if pin_role != "citation-name":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"citation-name declared as role {pin_role!r}"))
        elif citizen["schema"] == "taxable-interest-composition.v1":
            if pin_role != "composition":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"composition declared as role {pin_role!r}"))
        elif citizen["schema"] == "citation.v1":
            if pin_role != "citation":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"citation declared as role {pin_role!r}"))
        elif citizen["schema"] == "fact-type.v2":
            if pin_role != "fact-type":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"fact-type declared as role {pin_role!r}"))
        elif citizen["schema"] in {"bundle.v1", "bundle.v2"}:
            if pin_role != "fact-type-bundle":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"bundle declared as role {pin_role!r}"))
        elif citizen["schema"] in {"operation-semantics.v1", "operation-semantics.v2"}:
            if pin_role != "operation-semantics":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"operation-semantics declared as role {pin_role!r}"))
        elif citizen["schema"] in {"dividend-universe.v1", "dividend-universe.v2", "dividend-universe.v3", "dividend-universe.v4"}:
            if pin_role != "dividend-universe":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"dividend-universe declared as role {pin_role!r}"))
        elif citizen["schema"] == "checked-conclusion-binding.v1":
            if pin_role != "checked-conclusion-binding":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"checked-conclusion-binding declared as role {pin_role!r}"))
        elif citizen["schema"] in ATTACHMENT_EXECUTABLE_SCHEMAS:
            if pin_role != "attachment-rule":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"attachment-rule declared as role {pin_role!r}"))
        elif citizen["schema"] == "migration-artifact.v1":
            if pin_role != "migration-artifact":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"migration-artifact declared as role {pin_role!r}"))

        if "scope" in citizen:
            member_scope = {key: citizen.get("scope", {}).get(key) for key in _SCOPE_KEYS}
            if member_scope != package_scope:
                issues.append(MemberIssue(pin["id"], pin["version"], "SCOPE_MISMATCH",
                                          f"member scope {member_scope} != package scope {package_scope}"))

        if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS:
            produced.setdefault(citizen["publishes"], []).append(pin["id"])
            for ref in {
                name for expression in _rule_expression_nodes(citizen)
                for name in _iter_parameter_and_table_refs(expression)
            }:
                if ref not in member_ids:
                    issues.append(MemberIssue(pin["id"], pin["version"], "CLOSURE_MISSING_PARAMETER",
                                              f"references {ref!r}, absent from package"))
            # Pin-target half of E14.2: a rule pin naming a contribution/record
            # citizen is a forbidden dependency declaration.
            for rule_pin in citizen.get("pins", []):
                target_key = _corpus_key(rule_pin["id"], rule_pin["version"])
                target = corpus.get(target_key)
                if target is not None and target.get("schema") in _NON_INPUT_SCHEMAS:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "E14_2_FORBIDDEN_DEPENDENCY",
                        f"rule pin {rule_pin['id']!r} declares forbidden dependency "
                        f"schema {target['schema']!r}",
                    ))
            for citation in citizen.get("citations", []):
                citation_key = _corpus_key(citation["id"], citation["version"])
                if citation_key not in citation_keys:
                    issues.append(MemberIssue(pin["id"], pin["version"], "CITATION_ABSENT",
                                              f"rule citation {citation_key} is not an exact citation package member"))

        # Mapping exact joins validation
        if citizen["schema"] in CLOSURE_MAPPING_SCHEMAS:
            fact_pins: list[tuple[str, Any]] = []
            if citizen["schema"] == "source-closure-mapping.v4":
                fact_pins.append(("closure_fact_type", citizen.get("closure_fact_type")))
                for row in citizen.get("families") or []:
                    if isinstance(row, dict):
                        fact_pins.append(("member_fact_type", row.get("member_fact_type")))
            else:
                for mapping_key in ("member_fact_type", "closure_fact_type"):
                    fact_pins.append((mapping_key, citizen.get(mapping_key)))
            for mapping_key, ft_pin in fact_pins:
                if ft_pin:
                    ft_key = (ft_pin["id"], ft_pin["version"])
                    if ft_key not in fact_surface:
                        issues.append(MemberIssue(pin["id"], pin["version"], "MAPPING_FACT_TYPE_NOT_ADMITTED",
                                                  f"mapping {mapping_key} {ft_key} not in package fact surface"))

        # An input question names an exact fact type of the package's fact surface.
        if citizen["schema"] in INPUT_QUESTION_SCHEMAS:
            ft_pin = citizen.get("fact_type")
            if ft_pin and (ft_pin["id"], ft_pin["version"]) not in fact_surface:
                issues.append(MemberIssue(pin["id"], pin["version"], "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED",
                                          f"input question fact_type {(ft_pin['id'], ft_pin['version'])} not in package fact surface"))
        if citizen["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
            ft_pin = citizen.get("fact_type")
            if ft_pin and (ft_pin["id"], ft_pin["version"]) not in fact_surface:
                issues.append(MemberIssue(pin["id"], pin["version"], "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED",
                                          f"family-block-explanation fact_type {(ft_pin['id'], ft_pin['version'])} not in package fact surface"))
        if citizen["schema"] in ANSWER_EXPLANATION_SCHEMAS:
            ft_pin = citizen.get("fact_type")
            if ft_pin and (ft_pin["id"], ft_pin["version"]) not in fact_surface:
                issues.append(MemberIssue(pin["id"], pin["version"], "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED",
                                          f"answer-explanation fact_type {(ft_pin['id'], ft_pin['version'])} not in package fact surface"))

        # Form-field binds symbol & citation validation
        if citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}:
            cit_pin = citizen.get("citation")
            if cit_pin and _corpus_key(cit_pin["id"], cit_pin["version"]) not in citation_keys:
                issues.append(MemberIssue(pin["id"], pin["version"], "CITATION_ABSENT",
                                          f"form-field citation {(cit_pin['id'], cit_pin['version'])} is not an exact citation package member"))

    # 2b. Bounded declared nominee contract.  The v9 schema is intentionally
    # generic enough to carry a future declarative shape, but only this exact
    # line-2b successor and its distinct aggregate producer are authorized in
    # this package family.  This keeps copied syntax inspectable and inert.
    resolved_by_key = {
        (pin["id"], pin["version"]): citizen for pin, citizen in resolved
    }
    fam_members = {
        c["id"]: c for _, c in resolved if c["schema"] in {"source-family.v1", "source-family.v2"}
    }
    iq_fact_types = {
        (c["fact_type"]["id"], c["fact_type"]["version"])
        for _, c in resolved
        if c["schema"] in INPUT_QUESTION_SCHEMAS and isinstance(c.get("fact_type"), dict)
    }
    seen_fbe: set[tuple[str, str]] = set()
    for fbe_pin, fbe_cit in resolved:
        if fbe_cit["schema"] not in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
            continue
        fid = fbe_cit["family_id"]
        bcode = fbe_cit["block_code"]
        fam = fam_members.get(fid)
        if fam is None:
            issues.append(MemberIssue(
                fbe_pin["id"], fbe_pin["version"], "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT",
                f"family_id {fid!r} is not an adopted source-family",
            ))
        else:
            codes = {
                c.get("block_code")
                for c in fam.get("member_constraints", [])
                if isinstance(c, dict)
            }
            if bcode not in codes:
                issues.append(MemberIssue(
                    fbe_pin["id"], fbe_pin["version"], "FAMILY_BLOCK_EXPLANATION_CODE_ABSENT",
                    f"block_code {bcode!r} is not declared on family {fid!r}",
                ))
        if (fid, bcode) in seen_fbe:
            issues.append(MemberIssue(
                fbe_pin["id"], fbe_pin["version"], "FAMILY_BLOCK_EXPLANATION_DUPLICATE",
                f"duplicate explanation for ({fid!r}, {bcode!r})",
            ))
        seen_fbe.add((fid, bcode))
        ft_pin = fbe_cit.get("fact_type")
        if isinstance(ft_pin, dict) and (ft_pin["id"], ft_pin["version"]) not in iq_fact_types:
            issues.append(MemberIssue(
                fbe_pin["id"], fbe_pin["version"], "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT",
                f"no input-question citizen for fact_type {(ft_pin['id'], ft_pin['version'])!r}",
            ))
    seen_ae: set[tuple[str, str, str]] = set()
    for ae_pin, ae_cit in resolved:
        if ae_cit["schema"] not in ANSWER_EXPLANATION_SCHEMAS:
            continue
        ft_key = (ae_cit["fact_type"]["id"], ae_cit["fact_type"]["version"])
        if ft_key not in iq_fact_types:
            issues.append(MemberIssue(
                ae_pin["id"], ae_pin["version"], "ANSWER_EXPLANATION_QUESTION_ABSENT",
                f"no input-question citizen for fact_type {ft_key!r}",
            ))
        body = fact_types_by_key.get(ft_key)
        domain = ((body or {}).get("value_schema") or {}).get("enum")
        if not isinstance(domain, list) or ae_cit["value"] not in domain:
            issues.append(MemberIssue(
                ae_pin["id"], ae_pin["version"], "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN",
                f"value {ae_cit['value']!r} is not in the declared answer domain of {ft_key!r}",
            ))
        if (*ft_key, ae_cit["value"]) in seen_ae:
            issues.append(MemberIssue(
                ae_pin["id"], ae_pin["version"], "ANSWER_EXPLANATION_DUPLICATE",
                f"duplicate explanation for ({ft_key!r}, {ae_cit['value']!r})",
            ))
        seen_ae.add((*ft_key, ae_cit["value"]))
    citation_names = [(pin, citizen) for pin, citizen in resolved if citizen["schema"] in CITATION_NAME_SCHEMAS]
    if citation_names:
        shared_label_pins: set[tuple[str, str]] = set()
        for _, sale_attachment in resolved:
            if (
                sale_attachment["id"] != "tax.us.2025.rule.attachment.f8949"
                or sale_attachment["schema"] not in ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS
            ):
                continue
            for sale_part in sale_attachment["itemizations"]:
                if not sale_part["part_id"].endswith("-proceeds"):
                    continue
                for sale_row_set in sale_part["row_sets"]:
                    sale_rows = sale_row_set["rows"]
                    if sale_rows["op"] != "collect_subject_results":
                        continue
                    subject_pin = _exact_pin_key(sale_rows["subject"])
                    if subject_pin is not None:
                        shared_label_pins.add(subject_pin)
        seen_names: set[tuple[str, str]] = set()
        for pin, citizen in citation_names:
            fact_pin = citizen["fact_type"]
            key = (fact_pin["id"], fact_pin["version"])
            if key not in fact_surface:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "CITATION_NAME_FACT_TYPE_NOT_ADMITTED",
                    f"citation-name fact_type {key!r} not in package fact surface",
                ))
            if key in shared_label_pins:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "CITATION_NAME_SHARED_LABEL",
                    f"citation-name fact_type {key!r} supplies a Form 8949 sale description",
                ))
            if key in seen_names:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "CITATION_NAME_DUPLICATE",
                    f"duplicate citation name for {key!r}",
                ))
            seen_names.add(key)
    declared_line2b = resolved_by_key.get((_DECLARED_LINE2B_ID, _DECLARED_LINE2B_VERSION))
    aggregate_key = (_NOMINEE_AGGREGATE_ID, _NOMINEE_AGGREGATE_VERSION)
    aggregate_member = resolved_by_key.get(aggregate_key)

    def _contract_issue(
        member: Mapping[str, Any], code: str, detail: str
    ) -> None:
        issues.append(MemberIssue(
            str(member.get("id", package_id)),
            str(member.get("version", package.get("version", ""))),
            code,
            detail,
        ))

    for _pin, citizen in resolved:
        if citizen.get("schema") not in RULE_LINE2B_V9_SCHEMAS:
            continue
        selection = citizen.get("selection")
        aggregation = citizen.get("aggregation")
        if selection is not None or aggregation is not None:
            if (
                citizen.get("when") is not True
                or citizen.get("requires") != []
                or citizen.get("pins") != []
            ):
                _contract_issue(
                    citizen,
                    "RULE_DECLARATIVE_TOP_LEVEL_INVALID",
                    "v9 selection and aggregation variants must keep top-level "
                    "when=true, requires=[], and pins=[]; execution uses their "
                    "declared sub-shape instead",
                )
        if selection is not None:
            authorized = (
                citizen.get("id") == _DECLARED_LINE2B_ID
                and citizen.get("version") == _DECLARED_LINE2B_VERSION
            )
            if not authorized:
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_UNAUTHORIZED",
                    "rule-artifact.v9 selection is authorized only for the exact "
                    "tax.us.2025.rule.form1040-line2b@v8 successor",
                )
                continue
            if citizen.get("requires") or citizen.get("pins"):
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_TOP_LEVEL_GATE",
                    "the bounded line-2b selection keeps inactive paths out of "
                    "top-level eligibility; top-level requires and pins must be empty",
                )
            raw_paths = selection.get("paths", [])
            raw_path_ids = [
                path.get("id") for path in raw_paths if isinstance(path, Mapping)
            ]
            if len(raw_path_ids) != len(set(raw_path_ids)):
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_PATH_IDS_NOT_UNIQUE",
                    "line-2b selection paths must have unique ids; duplicate "
                    "objects may not be collapsed into one executable path",
                )
                continue
            paths = {
                str(path.get("id")): path
                for path in raw_paths
                if isinstance(path, Mapping)
            }
            expected_paths = {"legacy", "new"}
            if set(paths) != expected_paths:
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_SHAPE_INVALID",
                    f"line-2b selection must declare exactly legacy/new paths, got {sorted(paths)}",
                )
            expected_activity = {
                "legacy": {
                    "kind": "source_nonempty",
                    "source_family": {
                        "id": _DECLARED_LINE2B_LEGACY_FAMILY,
                        "version": "v1",
                    },
                    "member_fact_type": {
                        "id": _DECLARED_LINE2B_LEGACY_MEMBER,
                        "version": "v1",
                    },
                },
                "new": {
                    "kind": "derived_activity",
                    "fact_type": {
                        "id": _NOMINEE_REDUCTION_FACT_TYPE,
                        "version": "v1",
                    },
                },
            }
            contract_source_families = {
                (pin["id"], pin["version"]): family
                for pin, family in resolved
                if family.get("schema") in {"source-family.v1", "source-family.v2"}
            }
            expected_requires = {
                "legacy": _DECLARED_LINE2B_BASE_REQUIRES | {
                    _DECLARED_LINE2B_LEGACY_SUBTOTAL,
                },
                "new": _DECLARED_LINE2B_BASE_REQUIRES | {
                    _DECLARED_LINE2B_DERIVED_SUBTOTAL,
                },
            }
            for path_id, expected in expected_activity.items():
                path = paths.get(path_id)
                if path is None:
                    continue
                if path.get("activity") != expected:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_ACTIVITY_INVALID",
                        f"line-2b {path_id} path activity does not name the "
                        "adopted legacy source or derived nominee fact type",
                    )
                activity = path.get("activity")
                if isinstance(activity, Mapping):
                    if path_id == "legacy":
                        family_pin = activity.get("source_family")
                        family = (
                            contract_source_families.get((family_pin.get("id"), family_pin.get("version")))
                            if isinstance(family_pin, Mapping)
                            else None
                        )
                        member_pin = activity.get("member_fact_type")
                        member_key = (
                            (member_pin.get("id"), member_pin.get("version"))
                            if isinstance(member_pin, Mapping)
                            else (None, None)
                        )
                        expected_member_key = (
                            _DECLARED_LINE2B_LEGACY_MEMBER,
                            "v1",
                        )
                        if (
                            family is None
                            or family.get("authorizes_subtotal") != _DECLARED_LINE2B_LEGACY_SUBTOTAL
                            or family.get("member_predicate", {}).get("fact_type")
                            != _DECLARED_LINE2B_LEGACY_MEMBER
                            or member_key != expected_member_key
                            or member_key not in fact_surface
                        ):
                            _contract_issue(
                                citizen,
                                "RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                                "line-2b legacy activity must resolve to its admitted "
                                "nominee source family and member fact type",
                            )
                    else:
                        fact_pin = activity.get("fact_type")
                        fact_key = (
                            (fact_pin.get("id"), fact_pin.get("version"))
                            if isinstance(fact_pin, Mapping)
                            else (None, None)
                        )
                        if fact_key != (_NOMINEE_REDUCTION_FACT_TYPE, "v1") or fact_key not in fact_surface:
                            _contract_issue(
                                citizen,
                                "RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                                "line-2b new activity must resolve to the admitted "
                                "nominee-reduction fact type",
                            )
                actual_requires = set(path.get("requires", []))
                if actual_requires != expected_requires[path_id]:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_DEPENDENCIES_INVALID",
                        f"line-2b {path_id} path requires {sorted(actual_requires)}, "
                        f"expected {sorted(expected_requires[path_id])}",
                    )
                when_refs = set(_iter_ref_names(path.get("when")))
                value_refs = set(_iter_ref_names(path.get("value")))
                expression_refs = when_refs | value_refs
                if expression_refs != actual_requires:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_EXPRESSION_INVALID",
                        f"line-2b {path_id} when/value refs {sorted(expression_refs)} "
                        "do not equal its selected dependency surface",
                    )
                dynamic_dependencies = {
                    *(_iter_parameter_and_table_refs(path.get("when"))),
                    *(_iter_parameter_and_table_refs(path.get("value"))),
                    *(_iter_bound_source_names(path.get("when"))),
                    *(_iter_bound_source_names(path.get("value"))),
                    *(_iter_collect_source_sets(path.get("when"))),
                    *(_iter_collect_source_sets(path.get("value"))),
                    *(_iter_require_closed_source_sets(path.get("when"))),
                    *(_iter_require_closed_source_sets(path.get("value"))),
                    *(
                        f"op:{op}"
                        for op in _iter_bounded_selection_dynamic_ops(path.get("when"))
                    ),
                    *(
                        f"op:{op}"
                        for op in _iter_bounded_selection_dynamic_ops(path.get("value"))
                    ),
                }
                if dynamic_dependencies:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_DYNAMIC_DEPENDENCY_INVALID",
                        f"line-2b {path_id} uses unsupported dynamic dependency "
                        f"nodes {sorted(dynamic_dependencies)} in the bounded "
                        "path declaration",
                    )
                path_pins = path.get("pins")
                pin_ids: list[str] = []
                pins_valid = isinstance(path_pins, list)
                if isinstance(path_pins, list):
                    for pin in path_pins:
                        if not isinstance(pin, Mapping):
                            pins_valid = False
                            continue
                        pin_id = pin.get("id")
                        if (
                            pin.get("role") != "input"
                            or pin.get("version") != "v1"
                            or pin.get("origin") != "assertion"
                            or not isinstance(pin_id, str)
                        ):
                            pins_valid = False
                        elif isinstance(pin_id, str):
                            pin_ids.append(pin_id)
                if (
                    not pins_valid
                    or len(pin_ids) != len(set(pin_ids))
                    or set(pin_ids) != actual_requires
                ):
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_PINS_INVALID",
                        f"line-2b {path_id} path input pins do not equal its "
                        "selected dependency surface with v1 assertion origins",
                    )
            default = selection.get("default", {})
            default_requires = set(default.get("requires", [])) if isinstance(default, Mapping) else set()
            expected_default = set(_DECLARED_LINE2B_BASE_REQUIRES)
            if default.get("id") != "neither" or default_requires != expected_default:
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_DEFAULT_INVALID",
                    "line-2b neither path must be the ordinary base plus ABP/current "
                    "expression with no nominee dependency",
                )
            if isinstance(default, Mapping):
                default_when_refs = set(_iter_ref_names(default.get("when")))
                default_value_refs = set(_iter_ref_names(default.get("value")))
                default_refs = default_when_refs | default_value_refs
                if default_refs != default_requires:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_EXPRESSION_INVALID",
                        "line-2b neither when/value refs do not equal its "
                        "declared dependency surface",
                    )
                default_dynamic_dependencies = {
                    *(_iter_parameter_and_table_refs(default.get("when"))),
                    *(_iter_parameter_and_table_refs(default.get("value"))),
                    *(_iter_bound_source_names(default.get("when"))),
                    *(_iter_bound_source_names(default.get("value"))),
                    *(_iter_collect_source_sets(default.get("when"))),
                    *(_iter_collect_source_sets(default.get("value"))),
                    *(_iter_require_closed_source_sets(default.get("when"))),
                    *(_iter_require_closed_source_sets(default.get("value"))),
                    *(
                        f"op:{op}"
                        for op in _iter_bounded_selection_dynamic_ops(default.get("when"))
                    ),
                    *(
                        f"op:{op}"
                        for op in _iter_bounded_selection_dynamic_ops(default.get("value"))
                    ),
                }
                if default_dynamic_dependencies:
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_DYNAMIC_DEPENDENCY_INVALID",
                        "line-2b neither uses unsupported dynamic dependency "
                        f"nodes {sorted(default_dynamic_dependencies)}",
                    )
                default_pins = default.get("pins")
                default_pin_ids: list[str] = []
                default_pins_valid = isinstance(default_pins, list)
                if isinstance(default_pins, list):
                    for pin in default_pins:
                        if not isinstance(pin, Mapping):
                            default_pins_valid = False
                            continue
                        pin_id = pin.get("id")
                        if (
                            pin.get("role") != "input"
                            or pin.get("version") != "v1"
                            or pin.get("origin") != "assertion"
                            or not isinstance(pin_id, str)
                        ):
                            default_pins_valid = False
                        elif isinstance(pin_id, str):
                            default_pin_ids.append(pin_id)
                if (
                    not default_pins_valid
                    or len(default_pin_ids) != len(set(default_pin_ids))
                    or set(default_pin_ids) != default_requires
                ):
                    _contract_issue(
                        citizen,
                        "RULE_SELECTION_DEFAULT_INVALID",
                        "line-2b neither pins must match its declared base "
                        "dependency surface with v1 assertion origins",
                    )
            refusal = selection.get("refusal", {})
            if (
                refusal.get("code") != "DEPENDENCY_INVALID"
                or refusal.get("missing") != ["legacy-and-derived-nominee-both-present"]
                or refusal.get("pins") != []
            ):
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_REFUSAL_INVALID",
                    "line-2b both-active refusal must preserve the named "
                    "legacy-and-derived-nominee-both-present policy",
                )
            if aggregate_member is None:
                _contract_issue(
                    citizen,
                    "NOMINEE_AGGREGATE_PRODUCER_MISSING",
                    "the declared line-2b successor requires the distinct nominee "
                    "aggregate producer member",
                )
        if aggregation is not None:
            if citizen.get("id") != _NOMINEE_AGGREGATE_ID or citizen.get("version") != _NOMINEE_AGGREGATE_VERSION:
                _contract_issue(
                    citizen,
                    "NOMINEE_AGGREGATE_ID_INVALID",
                    "the nominee aggregation shape is authorized only on the "
                    "distinct derived-nominee-subtotal producer",
                )
                continue
            expected_source_rule = {
                "id": _NOMINEE_REDUCTION_ID,
                "version": _NOMINEE_REDUCTION_VERSION,
            }
            expected_source_fact = {
                "id": _NOMINEE_REDUCTION_FACT_TYPE,
                "version": "v1",
            }
            if citizen.get("publishes") != _DECLARED_LINE2B_DERIVED_SUBTOTAL:
                _contract_issue(citizen, "NOMINEE_AGGREGATE_OUTPUT_INVALID", "nominee aggregate must publish the derived nominee subtotal")
            if aggregation.get("source_rule") != expected_source_rule or aggregation.get("source_fact_type") != expected_source_fact:
                _contract_issue(citizen, "NOMINEE_AGGREGATION_SOURCE_INVALID", "nominee aggregate must enumerate the nominee-reduction fact type from its exact report rule")
            if aggregation.get("source_symbol_prefix") != _NOMINEE_REDUCTION_SYMBOL_PREFIX:
                _contract_issue(citizen, "NOMINEE_AGGREGATION_PREFIX_INVALID", "nominee aggregate must enumerate the suffixed nominee-reduction symbol prefix")
            declared_source = aggregation.get("source_fact_type")
            source_key = (
                (declared_source.get("id"), declared_source.get("version"))
                if isinstance(declared_source, Mapping)
                else (None, None)
            )
            if source_key not in fact_surface:
                _contract_issue(citizen, "NOMINEE_AGGREGATION_FACT_TYPE_ABSENT", "nominee aggregate source fact type is not in the package fact surface")
            if (_NOMINEE_REDUCTION_ID, _NOMINEE_REDUCTION_VERSION) not in resolved_by_key:
                _contract_issue(citizen, "NOMINEE_AGGREGATION_RULE_ABSENT", "nominee aggregate source rule is not an exact package member")

    # 3. Input bindings validation
    input_symbols = set()
    for binding in package.get("input_bindings", []):
        input_symbols.add(binding["symbol"])
        ft_pin = binding["fact_type"]
        ft_key = (ft_pin["id"], ft_pin["version"])
        if ft_key not in fact_surface and ft_pin["id"] != "rounding.convention":
            issues.append(MemberIssue(package_id, "", "BINDING_FACT_TYPE_NOT_ADMITTED",
                                      f"bound fact type {ft_key} not in package fact surface"))
        if binding["mode"] == "optional_default":
            # Track 5c Round 2 (Defect 4): resolve the exact pinned
            # (id, version), the same key `ft_key` above already computed --
            # never the id alone. A fact type declared at one version with
            # no default, and at another version with one, must not let a
            # binding pinning the version *without* a default validate just
            # because some other version of the same id happens to have one.
            if ft_key not in fact_defaults:
                issues.append(MemberIssue(package_id, "", "BINDING_DEFAULT_MISSING",
                                          f"optional_default binding {ft_key} has no default parameter defined on that exact fact-type version"))
            else:
                # The fact type pins a parameter version. A sibling of the
                # same id is a different definition; runtime reads this exact
                # key and blocks when it is absent, so admission must too.
                param_pin = fact_defaults[ft_key]
                param_key = _corpus_key(param_pin["id"], param_pin.get("version", ""))
                if param_key not in parameter_keys:
                    issues.append(MemberIssue(package_id, "", "BINDING_DEFAULT_ABSENT",
                                              f"optional_default parameter {param_key} not in package"))

    issues.extend(_link_coverage_issues(
        package, resolved, fact_surface, parameter_keys, package_id,
    ))
    issues.extend(_subject_relationship_issues(resolved, fact_types_by_key))
    issues.extend(_shared_key_count_issues(resolved, fact_types_by_key))
    issues.extend(_require_paired_issues(resolved, fact_types_by_key))
    issues.extend(_basis_issues(resolved))
    issues.extend(_v13_selection_issues(package, resolved))
    issues.extend(_reader_role_issues(package, resolved))

    # 4. Form-field binds symbol closure
    for pin, citizen in resolved:
        if citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}:
            symbol = citizen["binds_symbol"]
            if symbol not in produced and symbol not in input_symbols:
                issues.append(MemberIssue(pin["id"], pin["version"], "FORM_FIELD_BINDING_MISSING",
                                          f"form-field binds_symbol {symbol!r} is not produced or bound in package"))
            elif symbol in produced and len(produced[symbol]) > 1:
                conflict = next((c for c in package.get("conflict_semantics", []) if c["symbol"] == symbol), None)
                if conflict is None or "selected_producer" not in conflict or conflict["selected_producer"]["id"] not in member_ids:
                    issues.append(MemberIssue(pin["id"], pin["version"], "FORM_FIELD_PRODUCER_CONFLICT",
                                              f"multiple producers for form-field symbol {symbol!r} without conflict selection"))

    # 5. Quantity validations (ADR-0028 decision 7)
    quantity_vocabularies = {}
    for pin, citizen in resolved:
        if citizen["schema"] in {
            "quantity-vocabulary.v1",
            "quantity-vocabulary.v2",
            "quantity-vocabulary.v3",
        }:
            quantity_vocabularies[citizen["id"]] = citizen["quantities"]

    for ft_id, q_pin in fact_quantities.items():
        q_id = q_pin["id"]
        if q_id not in member_ids:
            issues.append(MemberIssue(ft_id, "", "QUANTITY_VOCABULARY_ABSENT",
                                      f"quantity vocabulary {q_id} not in package"))
        else:
            vocab = next((c for p, c in resolved if c["id"] == q_id), None)
            if vocab is not None:
                quantities = vocab.get("quantities", [])
                q_name = q_id.split(".")[-1]
                if q_name not in quantities:
                    issues.append(MemberIssue(ft_id, "", "QUANTITY_NOT_IN_VOCABULARY",
                                              f"quantity name {q_name!r} not in vocabulary quantities {quantities}"))

    # Helper to resolve input quantity
    source_families: dict[str, str] = {}
    for pin, citizen in resolved:
        if citizen["schema"] == "source-family.v1":
            source_families[citizen["authorizes_subtotal"]] = citizen["member_predicate"]["fact_type"]

    def get_input_quantity(symbol: str) -> str | None:
        ft_id = source_families.get(symbol, symbol)
        ft_citizen = None
        for pin, citizen in resolved:
            if citizen["schema"] in {"bundle.v1", "bundle.v2"}:
                for ft in citizen.get("fact_types", []):
                    if ft["id"] == ft_id:
                        ft_citizen = ft
                        break
            elif citizen["schema"] == "fact-type.v2" and citizen["id"] == ft_id:
                ft_citizen = citizen
                break

        if ft_citizen is not None:
            if ft_citizen.get("schema") == "fact-type.v2" and ft_citizen.get("source_amount") is True:
                if "quantity" not in ft_citizen:
                    issues.append(MemberIssue(ft_id, "", "QUANTITY_TAG_MISSING",
                                              f"source amount fact type {ft_id} is missing quantity tag"))
                    return None
                return str(ft_citizen["quantity"]["id"])
        return None

    # 6. Force-declare same-quantity source aggregation (ADR-0028 decision 8)
    for pin, citizen in resolved:
        if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS:
            inputs = citizen.get("requires", [])
            input_qs = []
            for inp in inputs:
                q = get_input_quantity(inp)
                if q is not None:
                    input_qs.append(q)
            q_counts: dict[str, int] = {}
            for q in input_qs:
                q_counts[q] = q_counts.get(q, 0) + 1
            shared_qs = [q for q, count in q_counts.items() if count >= 2]
            if shared_qs:
                publishes = citizen["publishes"]
                obligations = package.get("composition_obligations", [])
                if publishes not in obligations:
                    issues.append(MemberIssue(pin["id"], pin["version"], "FORCE_DECLARE_COMPOSITION_MISSING",
                                              f"symbol {publishes!r} aggregates multiple inputs of the same quantity {shared_qs} but is not declared in composition_obligations"))

    # 7. Composition obligations & Slot bijection (ADR-0028 decision 6)
    for S in package.get("composition_obligations", []):
        comp_member = None
        for pin, citizen in resolved:
            if pin["role"] == "composition" and citizen.get("publishes") == S:
                comp_member = (pin, citizen)
                break
        # Schedule B interest-adjustment route: line 2b publishes taxable-total
        # after subtracting closed adjustment classes from the positive composition.
        # The selected composition citizen publishes the positive-total basis, not
        # taxable-total; resolve composition through the producer pin instead of
        # requiring a second selected version of the same composition id. This is a
        # structural fact about rule.form1040-line2b (v4 and its v5 successor),
        # not about which package version adopts it, so no package-version gate
        # is applied here.
        if comp_member is None and S == "tax.us.2025.interest.taxable-total":
            for pin, citizen in resolved:
                if (
                    citizen["schema"] in _RULE_ARTIFACT_SCHEMAS
                    and citizen.get("publishes") == S
                    and pin["id"] == "tax.us.2025.rule.form1040-line2b"
                ):
                    r_comp = citizen.get("composition")
                    if not isinstance(r_comp, dict):
                        break
                    for cpin, ccitizen in resolved:
                        if (
                            cpin["role"] == "composition"
                            and cpin["id"] == r_comp.get("id")
                            and cpin["version"] == r_comp.get("version")
                            and ccitizen.get("publishes") == "tax.us.2025.interest.positive-total"
                        ):
                            comp_member = (cpin, ccitizen)
                            break
                    break
        if comp_member is None:
            issues.append(MemberIssue(package_id, "", "COMPOSITION_MEMBER_MISSING",
                                      f"composition member publishing {S!r} is missing from package"))
        else:
            comp_pin, comp_citizen = comp_member
            prod_rule = None
            for pin, citizen in resolved:
                if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS and citizen["publishes"] == S:
                    prod_rule = (pin, citizen)
                    break
            if prod_rule is None:
                issues.append(MemberIssue(package_id, "", "COMPOSITION_PRODUCER_MISSING",
                                          f"producing rule for obligated composition symbol {S!r} is missing from package"))
            else:
                rule_pin, rule_citizen = prod_rule
                r_comp = rule_citizen.get("composition")
                if r_comp is None:
                    issues.append(MemberIssue(rule_pin["id"], rule_pin["version"], "COMPOSITION_PIN_MISSING",
                                              f"rule {rule_pin['id']} publishes composition symbol {S!r} but is missing composition pin"))
                elif r_comp["id"] != comp_pin["id"] or r_comp["version"] != comp_pin["version"]:
                     issues.append(MemberIssue(rule_pin["id"], rule_pin["version"], "COMPOSITION_PIN_MISMATCH",
                                               f"rule {rule_pin['id']} composition pin resolves to {r_comp['id']} {r_comp['version']}, expected {comp_pin['id']} {comp_pin['version']}"))
                comp_constituents = {c["authorizes_subtotal"] for c in comp_citizen.get("constituents", [])}
                rule_requires = set(rule_citizen.get("requires", []))
                v11_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] in {"v4", "v5"}
                )
                v6_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v6"
                )
                v7_adjustment_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v7"
                )
                declared_selection_route = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] == "v8"
                    and rule_citizen.get("schema") in RULE_LINE2B_V9_SCHEMAS
                )
                pairing_scoped_line2b = (
                    rule_pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and rule_pin["version"] in {"v5", "v6", "v7"}
                )
                if v11_adjustment_route:
                    expected_adjustment_subtotals = {
                        subtotal for _family, subtotal in _V11_ADJUSTMENT_SLOTS
                    }
                elif v6_adjustment_route:
                    expected_adjustment_subtotals = {
                        subtotal for _family, subtotal in _V6_ADJUSTMENT_SLOTS
                    }
                elif v7_adjustment_route:
                    expected_adjustment_subtotals = set(_V7_ADJUSTMENT_SUBTOTALS)
                else:
                    expected_adjustment_subtotals = set()
                expected_derived_subtotals = (
                    set(_PAIRING_SCOPED_LINE2B_SUBTOTALS) if pairing_scoped_line2b else set()
                )
                expected_rule_requires = (
                    comp_constituents | expected_adjustment_subtotals | expected_derived_subtotals
                )
                # v8's declared selection keeps all nominee and composition
                # dependencies inside its selected/default path objects.  The
                # v9 contract validator above checks each path's exact
                # dependency, expression, and pin surface; requiring those
                # inactive paths to be copied into the neutral top level would
                # reintroduce the hidden dependency/activation this successor
                # exists to remove.
                if not declared_selection_route and expected_rule_requires != rule_requires:
                    issues.append(MemberIssue(comp_pin["id"], comp_pin["version"], "COMPOSITION_SLOT_BIJECTION_MISMATCH",
                                               f"composition constituents {expected_rule_requires} do not match rule requires {rule_requires}"))
                family_slots: list[tuple[str, str, str]] = []
                for constituent in comp_citizen.get("constituents", []):
                    family_pin = constituent["source_family"]
                    family = next(
                        (
                            c for p, c in resolved
                            if c.get("schema") == "source-family.v1"
                            and p["id"] == family_pin["id"]
                            and p["version"] == family_pin["version"]
                        ),
                        None,
                    )
                    if family is None:
                        issues.append(MemberIssue(
                            comp_pin["id"], comp_pin["version"], "COMPOSITION_FAMILY_ABSENT",
                            f"composition family {(family_pin['id'], family_pin['version'])} is not an exact package member",
                        ))
                        continue
                    subtotal = constituent["authorizes_subtotal"]
                    if family["authorizes_subtotal"] != subtotal:
                        issues.append(MemberIssue(
                            comp_pin["id"], comp_pin["version"], "COMPOSITION_FAMILY_SUBTOTAL_MISMATCH",
                            f"composition pairs family {family['id']!r} with {subtotal!r}, not its authorized subtotal {family['authorizes_subtotal']!r}",
                        ))
                    family_slots.append((family["id"], family["version"], subtotal))
                if len(family_slots) != len(set(family_slots)):
                    issues.append(MemberIssue(
                        comp_pin["id"], comp_pin["version"], "COMPOSITION_SLOT_DUPLICATE",
                        "composition repeats a family/subtotal slot",
                    ))

                expected_subtotals = [slot[2] for slot in family_slots]
                expected_families = [slot[0] for slot in family_slots]
                if v11_adjustment_route:
                    expected_subtotals.extend(subtotal for _family, subtotal in _V11_ADJUSTMENT_SLOTS)
                    expected_families.extend(family for family, _subtotal in _V11_ADJUSTMENT_SLOTS)
                elif v6_adjustment_route:
                    expected_subtotals.extend(subtotal for _family, subtotal in _V6_ADJUSTMENT_SLOTS)
                    expected_families.extend(family for family, _subtotal in _V6_ADJUSTMENT_SLOTS)
                elif v7_adjustment_route:
                    expected_subtotals.extend(_V7_ADJUSTMENT_SUBTOTALS)
                    expected_families.extend(_V7_ADJUSTMENT_FAMILIES)
                if pairing_scoped_line2b:
                    expected_subtotals.extend(_PAIRING_SCOPED_LINE2B_SUBTOTALS)
                if declared_selection_route:
                    # The selected path is the only production slot surface
                    # for v8.  Its exact path-local surface was validated
                    # above; do not compare the neutral top-level expression
                    # against the historical v7 composition slots.
                    continue
                composition_value_refs = list(_iter_ref_names(rule_citizen.get("value")))
                composition_closure_reads = list(_iter_require_closed_source_sets(rule_citizen.get("when")))
                composition_input_pins = [p["id"] for p in rule_citizen.get("pins", []) if p.get("role") == "input"]
                for composition_actual, composition_expected, composition_code, composition_label in (
                    (composition_value_refs, expected_subtotals, "COMPOSITION_VALUE_REFS_MISMATCH", "value refs"),
                    (composition_closure_reads, expected_families, "COMPOSITION_CLOSURE_READS_MISMATCH", "closure reads"),
                    (composition_input_pins, expected_subtotals, "COMPOSITION_INPUT_PINS_MISMATCH", "input pins"),
                ):
                    if sorted(composition_actual) != sorted(composition_expected) or len(composition_actual) != len(composition_expected):
                        issues.append(MemberIssue(
                            rule_pin["id"], rule_pin["version"], composition_code,
                            f"composition producer {composition_label} {composition_actual} do not form the exact declared slot surface {composition_expected}",
                        ))

    # Interest-composition successor-graph coherence: each package version below
    # must select one exact successor graph across composition, line-2b,
    # form-field, and Schedule B content. Historical packages are deliberately
    # outside this additive gate. Composition/line-2b/Schedule-B mixing is
    # already caught by the slot-bijection checks above; the form-field content
    # successor carries no such structural join, so it needs this explicit
    # per-version coherence check.
    _successor_graphs: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {
        "v9": ("K1_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v2"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v3", "v2"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v3"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v2", "v2"),
        }),
        "v10": ("MD_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v3"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v3", "v3"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v4"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v2", "v3"),
        }),
        "v37": ("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v4"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v3", "v7"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v5"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v11", "v6"),
        }),
        "v38": ("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v4"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v9", "v8"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v5"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v11", "v7"),
        }),
        "v68": ("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v4"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v9", "v8"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v6"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v11", "v7"),
        }),
        "v96": ("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", {
            "tax.us.2025.interest-composition": ("taxable-interest-composition.v1", "v4"),
            "tax.us.2025.rule.form1040-line2b": ("rule-artifact.v9", "v8"),
            "tax.us.2025.form1040.line-2b": ("form-field.v3", "v7"),
            "tax.us.2025.rule.attachment.schedule-b": ("attachment-rule.v11", "v7"),
        }),
    }
    # v38's nominee return graph holds for every later core-calculations
    # version until a later entry in the table replaces it, so a new package
    # version is checked without another edit here.
    _core_version = _core_calculations_version_number(package)
    _graph_key = str(package.get("version"))
    if _graph_key not in _successor_graphs and _core_version is not None and _core_version > 38:
        _graph_key = max(
            (key for key in _successor_graphs if int(key[1:]) <= _core_version),
            key=lambda key: int(key[1:]),
        )
    if package.get("id") == "tax.us.2025.package.core-calculations" and _graph_key in _successor_graphs:
        pkg_version = str(package.get("version"))
        code, expected_successors = _successor_graphs[_graph_key]
        members_by_id = {pin["id"]: pin for pin in package["members"]}
        for member_id, (schema, version) in expected_successors.items():
            pin = members_by_id.get(member_id)
            if pin is None or pin.get("schema") != schema or pin.get("version") != version:
                issues.append(MemberIssue(
                    member_id, str(pin.get("version", "") if pin else ""), code,
                    f"{pkg_version} requires {member_id}@{version} under {schema}, got {pin!r}",
                ))
        if _core_version is not None and _core_version >= 37:
            # The v11 attachment exposes the nominee route as an exclusive
            # selection path, while line 2b exposes the same route as a
            # subtractand.  Keep this cross-citizen join load-bearing: a
            # package mutation that changes both the v11 tie-out declaration
            # and its path must still fail if it no longer names the shared
            # dispatcher-B subtotal.  v37 onward, the versions are the ones
            # this package's successor graph requires.
            attachment_version = expected_successors["tax.us.2025.rule.attachment.schedule-b"][1]
            line2b_version = expected_successors["tax.us.2025.rule.form1040-line2b"][1]
            attachment = next(
                (
                    citizen for pin, citizen in resolved
                    if pin["id"] == "tax.us.2025.rule.attachment.schedule-b"
                    and pin["version"] == attachment_version
                ),
                None,
            )
            line2b = next(
                (
                    citizen for pin, citizen in resolved
                    if pin["id"] == "tax.us.2025.rule.form1040-line2b"
                    and pin["version"] == line2b_version
                ),
                None,
            )
            schedule_symbols: set[str] = set()
            if isinstance(attachment, dict):
                for part in attachment.get("itemizations", []):
                    for adjustment in part.get("adjustment_rows", []):
                        selection = adjustment.get("selection")
                        selection_paths = selection.get("paths", []) if isinstance(selection, dict) else [adjustment]
                        for selection_path in selection_paths:
                            if isinstance(selection_path, dict) and isinstance(selection_path.get("subtotal_symbol"), str):
                                schedule_symbols.add(selection_path["subtotal_symbol"])
            if line2b_version == "v7":
                line2b_symbols = set(_iter_ref_names(line2b.get("value"))) if isinstance(line2b, dict) else set()
            else:
                line2b_symbols = {
                    ref
                    for expression in _rule_expression_nodes(line2b or {})
                    for ref in _iter_ref_names(expression)
                }
            shared_nominee_symbol = "tax.us.2025.interest.derived-nominee-subtotal"
            if shared_nominee_symbol in line2b_symbols and shared_nominee_symbol not in schedule_symbols:
                issues.append(MemberIssue(
                    "tax.us.2025.rule.attachment.schedule-b",
                    attachment_version,
                    "NOMINEE_RETURN_SYMBOL_MISMATCH",
                    f"{pkg_version} line 2b names the dispatcher-B nominee subtotal but Schedule B does not",
                ))

    # 8. Inbound Reachability validation (ADR-0027 decision 4)
    if "entrypoints" in package:
        # Exact entrypoint pins are a package-schema generation contract starting
        # at artifact-package.v20. Older published package schemas retain their
        # historical semantics (version-inexact entrypoint roots remain valid).
        # artifact-package.v22 (Track 1's additive successor) is v21's own
        # entrypoint-pin contract unchanged (repair round 3 finding 3: v22 was
        # missing from this set, so a stale or dangling entrypoint in a
        # v22-schema package passed validation silently). v23 (migration-
        # artifact.v1), v24 (declarative-validation-substrate-f8949's
        # source-family.v2), v25 (rule-artifact.v6), v26 (rule-artifact.v7),
        # and v29 (attachment-rule.v11) are likewise v21's own entrypoint-pin
        # contract unchanged.
        if package.get("schema") in PACKAGE_EXACT_ENTRYPOINT_SCHEMAS:
            members_by_key = {
                (pin["id"], pin["version"]): pin for pin in package["members"]
            }
            members_by_id = {pin["id"]: pin for pin in package["members"]}
            for entry in package.get("entrypoints", []):
                entry_id = entry.get("id")
                entry_version = entry.get("version")
                if not isinstance(entry_id, str) or not isinstance(entry_version, str):
                    issues.append(MemberIssue(
                        str(entry_id or package_id),
                        str(entry_version or ""),
                        "ENTRYPOINT_MALFORMED",
                        f"entrypoint must declare string id and version, got {entry!r}",
                    ))
                    continue
                if (entry_id, entry_version) in members_by_key:
                    continue
                if entry_id not in members_by_id:
                    issues.append(MemberIssue(
                        entry_id,
                        entry_version,
                        "ENTRYPOINT_DANGLING",
                        f"entrypoint {entry_id}@{entry_version} names no package member",
                    ))
                else:
                    actual = members_by_id[entry_id]["version"]
                    issues.append(MemberIssue(
                        entry_id,
                        entry_version,
                        "ENTRYPOINT_VERSION_MISMATCH",
                        f"entrypoint {entry_id}@{entry_version} does not match member version {actual}",
                    ))

        adj: dict[str, set[str]] = {m_id: set() for m_id in member_ids}
        exact_surface = bool(citation_names)
        adj_by_pin: dict[tuple[str, str], set[str]] = {}
        citation_edges: dict[tuple[str, str], set[tuple[str, str]]] = {}
        # The historical v1 package remains an intentionally recorded RG-1
        # refusal.  These are the v2 closure edges that its successor adopts;
        # applying them retroactively would alter the historical contained
        # issue surface without changing any v1 bytes.
        closed_v2_surface = str(package.get("version")) != "v1"
        citation_fact_members = (
            _citation_name_fact_members(
                ((pin["id"], pin["version"]), citizen) for pin, citizen in resolved
            ) if exact_surface else {}
        )
        bundles_for_fact: dict[str, set[str]] = {}
        for bundle_pin, bundle in resolved:
            if bundle["schema"] not in {"bundle.v1", "bundle.v2"}:
                continue
            for fact in bundle.get("fact_types", []):
                bundles_for_fact.setdefault(fact["id"], set()).add(bundle_pin["id"])
        binding_fact_types = {
            binding["symbol"]: binding["fact_type"]["id"]
            for binding in package.get("input_bindings", [])
        }
        role_canons = {
            pin["id"] for pin, citizen in resolved
            if citizen["schema"] == "role-canon.v1"
        }
        # Source-family edges look members up by bundle id and closure mappings
        # by listed fact type. Index them once (linear) instead of scanning the
        # resolved members inside every family's scan; the insertion order of
        # each list follows ``resolved`` exactly as the scans did.
        bundle_fact_type_ids: dict[str, set[str]] = {}
        closure_ids_by_fact_type: dict[Any, list[str]] = {}
        closure_v4_ids_by_fact_type: dict[Any, list[str]] = {}
        fbe_ids_by_family: dict[str, list[str]] = {}
        for _p2, c2 in resolved:
            if c2["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS and isinstance(c2.get("family_id"), str):
                fbe_ids_by_family.setdefault(c2["family_id"], []).append(c2["id"])
            if c2["schema"] in {"bundle.v1", "bundle.v2"}:
                bundle_fact_type_ids.setdefault(c2["id"], set()).update(
                    ft["id"] for ft in c2.get("fact_types", [])
                )
            if c2["schema"] in CLOSURE_MAPPING_SCHEMAS:
                if c2["schema"] == "source-closure-mapping.v4":
                    for listed_id in dict.fromkeys(
                        (row.get("member_fact_type") or {}).get("id")
                        for row in c2.get("families") or []
                        if isinstance(row, dict)
                    ):
                        closure_ids_by_fact_type.setdefault(listed_id, []).append(c2["id"])
                        closure_v4_ids_by_fact_type.setdefault(listed_id, []).append(c2["id"])
                else:
                    closure_ids_by_fact_type.setdefault(
                        c2.get("member_fact_type", {}).get("id"), []
                    ).append(c2["id"])
        for pin, citizen in resolved:
            m_id = pin["id"]
            member_key = (m_id, pin["version"])
            member_edges = adj_by_pin.setdefault(member_key, set()) if exact_surface else adj[m_id]
            # The immutable role canon is authority for every package pin.  It
            # is therefore an inbound dependency of every other member, not a
            # decorative co-located document.
            if closed_v2_surface and citizen["schema"] != "role-canon.v1":
                member_edges.update(role_canons)
            if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS:
                declared_refs = set(citizen.get("requires", []))
                # Only v3/v4 can declare refs outside `requires`: conditional
                # dependency members are nested `ref` expressions in `when`.
                # v1/v2 keep their requires-only edge computation unchanged.
                # v4/v5 is v3's expression grammar plus `count`/`block`, so it
                # carries the same declared-refs-outside-requires capability.
                # v6 is v4's grammar plus `multiply`/`divide`/
                # `collect_categorical_all_equal` (Form 1098-E Student Loan
                # Interest Deduction milestone Tracks 1/6b), an additive
                # expression-language extension only -- it carries the same
                # declared-refs-outside-requires capability. v11 is v10's
                # grammar plus subject/joined/direction, none of which are
                # `ref` expressions; it carries the same capability.
                if citizen["schema"] in RULE_DECLARED_REFS_OUTSIDE_REQUIRES:
                    declared_refs.update(
                        ref for expression in _rule_expression_nodes(citizen)
                        for ref in _iter_ref_names(expression)
                    )
                for req in declared_refs:
                    for p_id in produced.get(req, []):
                        member_edges.add(p_id)
                    if closed_v2_surface:
                        member_edges.update(bundles_for_fact.get(binding_fact_types.get(req, ""), set()))
                bound_names = {
                    name for expression in _rule_expression_nodes(citizen)
                    for name in _iter_bound_source_names(expression)
                }
                for bound_name in bound_names:
                    declaring = bundles_for_fact.get(bound_name)
                    if not declaring:
                        issues.append(MemberIssue(
                            pin["id"],
                            pin["version"],
                            "BOUND_SOURCE_TARGET_UNDECLARED",
                            f"bound_sources name {bound_name!r} is not a fact type of an admitted bundle",
                        ))
                    else:
                        member_edges.update(declaring)
                if closed_v2_surface:
                    for source_set in {
                        value for expression in _rule_expression_nodes(citizen)
                        for value in _iter_collect_source_sets(expression)
                    }:
                        for p2, c2 in resolved:
                            if c2["schema"] == "source-family.v1" and c2["id"] == source_set:
                                member_edges.add(p2["id"])
                for pid in {
                    name for expression in _rule_expression_nodes(citizen)
                    for name in _iter_parameter_and_table_refs(expression)
                }:
                    if pid in member_ids:
                        member_edges.add(pid)
                comp = citizen.get("composition")
                if comp and comp["id"] in member_ids:
                    member_edges.add(comp["id"])
                for citation in citizen.get("citations", []):
                    if _corpus_key(citation["id"], citation["version"]) in citation_keys:
                        member_edges.add(citation["id"])
                # link_coverage names a predecessor by publishes, not by ref.
                # The edge is what makes that rule a predecessor. The link
                # fact type and the empty parameter are reached the same way.
                # v11 admits the same link_coverage node; same edges.
                if citizen["schema"] in RULE_LINK_COVERAGE_SCHEMAS:
                    for node in _iter_link_coverage_nodes(citizen.get("value")):
                        links_name = node.get("links")
                        reductions_name = node.get("reductions")
                        if isinstance(reductions_name, str):
                            for producer_id in produced.get(reductions_name, []):
                                if producer_id != m_id:
                                    member_edges.add(producer_id)
                        if isinstance(links_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v2" and fact.get("id") == links_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(links_name, set()))
                        empty = node.get("empty")
                        parameter = empty.get("parameter") if isinstance(empty, dict) else None
                        if isinstance(parameter, dict) and parameter.get("id") in member_ids:
                            member_edges.add(parameter["id"])
                if citizen["schema"] in RULE_LINK_COUNT_SCHEMAS:
                    for node in _iter_link_count_nodes(citizen.get("value")):
                        links_name = node.get("links")
                        if isinstance(links_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v2" and fact.get("id") == links_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(links_name, set()))
                # ADR 0077 Part 1 (and ADR 0078's v14, unchanged here): the
                # counted fact type is reached the same way a link_count's
                # links fact type is.
                if citizen["schema"] in RULE_SHARED_KEY_COUNT_SCHEMAS:
                    for node in _iter_shared_key_count_nodes(citizen.get("value")):
                        counted_name = node.get("fact_type")
                        if isinstance(counted_name, str):
                            for fact_pin, fact in resolved:
                                if fact.get("schema") == "fact-type.v2" and fact.get("id") == counted_name:
                                    member_edges.add(fact_pin["id"])
                            member_edges.update(bundles_for_fact.get(counted_name, set()))
                if citizen["schema"] in RULE_REQUIRE_PAIRED_SCHEMAS:
                    for expression in _rule_expression_nodes(citizen):
                        for node in _iter_require_paired_nodes(expression):
                            for fact_name in _require_paired_names(node):
                                for fact_pin, fact in resolved:
                                    if fact.get("schema") == "fact-type.v2" and fact.get("id") == fact_name:
                                        member_edges.add(fact_pin["id"])
                                member_edges.update(bundles_for_fact.get(fact_name, set()))
                # v9 declarations carry exact dependency pins outside the
                # ordinary expression tree. Keep the closed-package graph in
                # lockstep with the authorization-closure graph: the selected
                # source family/fact surface and the aggregate's exact
                # producer must all be reachable from the line-2b entrypoint.
                if citizen["schema"] in RULE_LINE2B_V9_SCHEMAS:
                    selection = citizen.get("selection")
                    if isinstance(selection, dict):
                        for path in selection.get("paths", []):
                            if not isinstance(path, dict):
                                continue
                            activity = path.get("activity", {})
                            if not isinstance(activity, dict):
                                continue
                            family_pin = activity.get("source_family")
                            if isinstance(family_pin, dict):
                                family_key = _corpus_key(
                                    family_pin.get("id", ""),
                                    family_pin.get("version", ""),
                                )
                                if family_key in resolved_by_key:
                                    member_edges.add(family_key[0])
                            for pin_key in ("member_fact_type", "fact_type"):
                                fact_pin = activity.get(pin_key)
                                if not isinstance(fact_pin, dict):
                                    continue
                                fact_id = fact_pin.get("id")
                                fact_version = fact_pin.get("version")
                                if not isinstance(fact_id, str) or not isinstance(fact_version, str):
                                    continue
                                fact_key = (fact_id, fact_version)
                                if fact_key in resolved_by_key:
                                    member_edges.add(fact_id)
                                else:
                                    member_edges.update(bundles_for_fact.get(fact_id, set()))
                    aggregation = citizen.get("aggregation")
                    if isinstance(aggregation, dict):
                        source_fact = aggregation.get("source_fact_type")
                        if isinstance(source_fact, dict):
                            fact_id = source_fact.get("id")
                            fact_version = source_fact.get("version")
                            if isinstance(fact_id, str) and isinstance(fact_version, str):
                                fact_key = (fact_id, fact_version)
                                if fact_key in resolved_by_key:
                                    member_edges.add(fact_id)
                                else:
                                    member_edges.update(bundles_for_fact.get(fact_id, set()))
                        source_rule = aggregation.get("source_rule")
                        if isinstance(source_rule, dict):
                            source_id = source_rule.get("id")
                            source_version = source_rule.get("version")
                            if (
                                isinstance(source_id, str)
                                and isinstance(source_version, str)
                                and (source_id, source_version) in resolved_by_key
                            ):
                                member_edges.add(source_id)
                # ADR 0077 Parts 3 and 4: a v13 selection reaches the
                # publishers of its declared reads and the facts and family
                # its activity names. authorization_closure adds the same edges.
                for declaration in v13_selection_declarations(citizen):
                    for symbol in subject_result_read_symbols(declaration):
                        member_edges.update(produced.get(symbol, []))
                    activity = declaration.get("activity")
                    if not isinstance(activity, Mapping):
                        continue
                    family_pin = activity.get("source_family")
                    if isinstance(family_pin, Mapping):
                        family_key = _corpus_key(str(family_pin.get("id", "")), str(family_pin.get("version", "")))
                        if family_key in resolved_by_key:
                            member_edges.add(family_key[0])
                    for fact_pin in selection_activity_fact_pins(activity):
                        fact_id, fact_version = fact_pin.get("id"), fact_pin.get("version")
                        if not isinstance(fact_id, str) or not isinstance(fact_version, str):
                            continue
                        if (fact_id, fact_version) in resolved_by_key:
                            member_edges.add(fact_id)
                        else:
                            member_edges.update(bundles_for_fact.get(fact_id, set()))
            elif citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}:
                symbol = citizen["binds_symbol"]
                for p_id in produced.get(symbol, []):
                    member_edges.add(p_id)
                cit = citizen.get("citation")
                if cit and cit["id"] in member_ids:
                    member_edges.add(cit["id"])
            elif citizen["schema"] in CLOSURE_MAPPING_SCHEMAS:
                closure_pins: list[Any] = []
                if citizen["schema"] == "source-closure-mapping.v4":
                    closure_pins.append(citizen.get("closure_fact_type"))
                    for family_row in citizen.get("families") or []:
                        if isinstance(family_row, dict):
                            closure_pins.append(family_row.get("member_fact_type"))
                else:
                    for mapping_key in ("member_fact_type", "closure_fact_type"):
                        closure_pins.append(citizen.get(mapping_key))
                for ft_pin in closure_pins:
                    if ft_pin and ft_pin["id"] in member_ids:
                        member_edges.add(ft_pin["id"])
                    elif ft_pin and closed_v2_surface:
                        member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] in CITATION_NAME_SCHEMAS:
                citation_fact_key = _exact_pin_key(citizen.get("fact_type"))
                if citation_fact_key is not None:
                    citation_edges[member_key] = citation_fact_members.get(citation_fact_key, set())
            elif citizen["schema"] in INPUT_QUESTION_SCHEMAS | ANSWER_EXPLANATION_SCHEMAS:
                ft_pin = citizen.get("fact_type")
                if ft_pin and ft_pin["id"] in member_ids:
                    member_edges.add(ft_pin["id"])
                elif ft_pin and closed_v2_surface:
                    member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
                if citizen["family_id"] in member_ids:
                    member_edges.add(citizen["family_id"])
                ft_pin = citizen.get("fact_type")
                if ft_pin and ft_pin["id"] in member_ids:
                    member_edges.add(ft_pin["id"])
                elif ft_pin and closed_v2_surface:
                    member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))
            elif citizen["schema"] == "taxable-interest-composition.v1":
                for c in citizen.get("constituents", []):
                    sf_id = c["source_family"]["id"]
                    if sf_id in member_ids:
                        member_edges.add(sf_id)
            elif citizen["schema"] == "source-family.v1":
                ft_id = citizen["member_predicate"]["fact_type"]
                for p_id in member_ids:
                    if ft_id in bundle_fact_type_ids.get(p_id, ()):
                        member_edges.add(p_id)
                # ALSO depend on source-closure-mapping for this family
                for closure_id in closure_ids_by_fact_type.get(ft_id, ()):
                    member_edges.add(closure_id)
                member_edges.update(fbe_ids_by_family.get(citizen["id"], ()))
            elif citizen["schema"] == "source-family.v2":
                ft_id = citizen["member_predicate"]["fact_type"]
                for closure_id in closure_v4_ids_by_fact_type.get(ft_id, ()):
                    member_edges.add(closure_id)
                member_edges.update(fbe_ids_by_family.get(citizen["id"], ()))
            elif citizen["schema"] in ATTACHMENT_BFS_SCHEMAS:
                for part in citizen.get("itemizations", []):
                    authority = part.get("authority", {})
                    if authority.get("kind") == "composition":
                        composition_pin = authority.get("composition", {})
                        if composition_pin.get("id") in member_ids:
                            member_edges.add(composition_pin["id"])
                    for row_set in part.get("row_sets", []):
                        rows = row_set.get("rows", {})
                        family_pin = rows.get("source_family", {})
                        if family_pin.get("id") in member_ids:
                            member_edges.add(family_pin["id"])
                        member_pin = rows.get("member_fact_type", {})
                        if member_pin.get("id") in member_ids:
                            member_edges.add(member_pin["id"])
                        if rows.get("op") == "collect_subject_results":
                            publisher_id = rows["publisher"]["id"]
                            if publisher_id in member_ids:
                                member_edges.add(publisher_id)
                            member_edges.update(produced.get(row_set["subtotal_symbol"], []))
                    for adjustment in part.get("adjustment_rows", []):
                        row_specs: list[dict[str, Any]] = []
                        selection = adjustment.get("selection")
                        if isinstance(selection, dict):
                            row_specs.extend(
                                path.get("rows", {})
                                for path in selection.get("paths", [])
                                if isinstance(path, dict)
                            )
                        else:
                            row_specs.append(adjustment.get("rows", {}))
                        for rows in row_specs:
                            if not isinstance(rows, dict):
                                continue
                            for pin_key in ("source_family", "member_fact_type", "fact_type"):
                                dependency_pin = rows.get(pin_key, {})
                                if dependency_pin.get("id") in member_ids:
                                    member_edges.add(dependency_pin["id"])
                    if citizen["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS:
                        # v12: a conditional part's tie-out line and a limited
                        # part's limit symbol are read at run time, so their
                        # producers are inbound edges of the attachment.
                        tie = part.get("tie_out", {})
                        v12_symbols = [tie.get("line_symbol")]
                        if isinstance(tie.get("limited_to"), dict):
                            v12_symbols.append(tie["limited_to"].get("symbol"))
                        for v12_symbol in v12_symbols:
                            for p_id in produced.get(v12_symbol, []):
                                member_edges.add(p_id)
                for answer in citizen.get("completeness", {}).get("required_answers", []):
                    fact_pin = answer.get("fact_type", {})
                    if fact_pin.get("id") in member_ids:
                        member_edges.add(fact_pin["id"])
                requirement = citizen.get("requirement", {})
                for subtotal in requirement.get("subtotals", []):
                    for p_id in produced.get(subtotal, []):
                        member_edges.add(p_id)
                citation_pin = requirement.get("citation", {})
                if citation_pin.get("id") in member_ids:
                    member_edges.add(citation_pin["id"])
                threshold_pin = requirement.get("threshold_parameter", {})
                if threshold_pin.get("id") in member_ids:
                    member_edges.add(threshold_pin["id"])
                for trigger in requirement.get("triggers", []):
                    if not isinstance(trigger, dict):
                        continue
                    # attachment-rule.v11 threshold triggers nest their
                    # subtotal symbols under the trigger object.  Preserve
                    # inbound reachability to those producers just as the
                    # historical top-level requirement did.
                    for subtotal in trigger.get("subtotals", []):
                        for p_id in produced.get(subtotal, []):
                            member_edges.add(p_id)
                    for pin_key in ("citation", "threshold_parameter", "fact_type"):
                        dependency_pin = trigger.get(pin_key, {})
                        if dependency_pin.get("id") in member_ids:
                            member_edges.add(dependency_pin["id"])
            elif citizen["schema"] in {"bundle.v1", "bundle.v2"}:
                for ft in citizen.get("fact_types", []):
                    if "quantity" in ft:
                        q_id = ft["quantity"]["id"]
                        if q_id in member_ids:
                            member_edges.add(q_id)
                    optional_default = ft.get("optional_default") if closed_v2_surface else None
                    if isinstance(optional_default, dict):
                        parameter = optional_default.get("parameter")
                        if isinstance(parameter, dict) and parameter.get("id") in member_ids:
                            member_edges.add(parameter["id"])

        if exact_surface:
            # Citation names target exact members. Leave id-only dependencies
            # with their existing meaning, even when an id has several pins.
            pins_by_id: dict[str, set[tuple[str, str]]] = {}
            for pin in package["members"]:
                pins_by_id.setdefault(pin["id"], set()).add((pin["id"], pin["version"]))
            roots_by_pin = {
                (pin["id"], pin["version"]) for pin in package.get("entrypoints", [])
                if (pin["id"], pin["version"]) in pins_by_id.get(pin["id"], ())
            }
            roots_by_pin.update(
                (pin["id"], pin["version"]) for pin, citizen in resolved
                if citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}
            )
            pending = list(roots_by_pin)
            visited_pins = set(pending)
            while pending:
                current = pending.pop()
                neighbors = citation_edges.get(current, set()).union(
                    neighbor for ident in adj_by_pin.get(current, ())
                    for neighbor in pins_by_id.get(ident, ())
                )
                new_pins = neighbors - visited_pins
                visited_pins.update(new_pins)
                pending.extend(new_pins)
            for pin in package["members"]:
                if (pin["id"], pin["version"]) not in visited_pins:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "MEMBER_UNREACHABLE",
                        f"member {pin['id']} is unreachable from package entrypoints or form fields",
                    ))
        else:
            roots = set()
            for entry in package.get("entrypoints", []):
                roots.add(entry["id"])
            for pin, citizen in resolved:
                if citizen["schema"] in {"form-field.v1", "form-field.v2", "form-field.v3"}:
                    roots.add(pin["id"])

            queue = list(roots & member_ids)
            visited = set(queue)
            while queue:
                curr = queue.pop(0)
                for neighbor in adj.get(curr, []):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)

            for m_id in member_ids:
                if m_id not in visited:
                    m_pin = next(p for p in package["members"] if p["id"] == m_id)
                    issues.append(MemberIssue(m_id, m_pin["version"], "MEMBER_UNREACHABLE",
                                             f"member {m_id} is unreachable from package entrypoints or form fields"))

    # 9. Runtime universe guard (ADR-0035 production condition, adversary A2).
    # The paper unrepresentability becomes a mechanical check: every collect
    # must target the declared member fact type of a source family the package
    # carries, and no rule may consume recorded-non-composable content named
    # by a dividend-universe citizen. The collect-target half binds the
    # package-language generations that postdate ADR-0035 (artifact-package.v3
    # onward); the already-published v1/v2 instances are recorded history, the
    # same posture as the v1 closure-edge exemption above.
    universe_guard_active = package.get("schema") in PACKAGE_UNIVERSE_GUARD_SCHEMAS
    source_family_members = {
        citizen["id"]: citizen["member_predicate"]["fact_type"]
        for _, citizen in resolved
        if citizen["schema"] == "source-family.v1"
    }
    recorded_non_composable: set[str] = set()
    composable_box2a_members: set[str] = set()
    composable_box12_members: set[str] = set()
    composable_box8_members: set[str] = set()
    composable_box7_members: set[str] = set()
    historical_recorded_boxes_v1 = False
    successor_box2a_member = False
    historical_recorded_box12 = False
    successor_box12_member = False
    historical_recorded_box7 = False
    successor_box7_member = False
    historical_line2a_v1 = False
    successor_box8_member = False
    for _, citizen in resolved:
        if citizen["schema"] == "dividend-universe.v1":
            recorded_non_composable.add(citizen["recorded_boxes_fact_type"]["id"])
        elif citizen["schema"] in {"dividend-universe.v2", "dividend-universe.v3", "dividend-universe.v4"}:
            recorded_non_composable.add(citizen["recorded_boxes_fact_type"]["id"])
            for box in citizen.get("composable_boxes", []):
                family = box.get("family") or {}
                family_id = family.get("id")
                member = source_family_members.get(str(family_id))
                if member and box.get("box") == "2a":
                    composable_box2a_members.add(member)
                if member and box.get("box") == "12":
                    composable_box12_members.add(member)
                if member and box.get("box") == "7":
                    composable_box7_members.add(member)
        elif citizen["schema"] == "source-family.v1":
            if citizen.get("id") == "tax.us.2025.f1099div.12":
                composable_box12_members.add(citizen["member_predicate"]["fact_type"])
            if citizen.get("id") == "tax.us.2025.f1099int.b8":
                composable_box8_members.add(citizen["member_predicate"]["fact_type"])
                successor_box8_member = True
            if citizen.get("id") == "tax.us.2025.f1099div.7":
                composable_box7_members.add(citizen["member_predicate"]["fact_type"])
                successor_box7_member = True
        if citizen["schema"] == "fact-type.v2":
            if (
                citizen.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                and citizen.get("version") == "v1"
            ):
                historical_recorded_boxes_v1 = True
            if citizen.get("id") == "tax.us.2025.f1099div.box2a-capital-gain-distribution":
                successor_box2a_member = True
                composable_box2a_members.add(citizen["id"])
        if citizen["schema"] in _RULE_ARTIFACT_SCHEMAS:
            if (
                citizen.get("id") == "tax.us.2025.rule.form1040-line2a"
                and citizen.get("version") == "v1"
            ):
                historical_line2a_v1 = True
        if citizen["schema"] == "bundle.v2":
            for fact_type in citizen.get("fact_types", []):
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and fact_type.get("version") == "v1"
                ):
                    historical_recorded_boxes_v1 = True
                if fact_type.get("id") == "tax.us.2025.f1099div.box2a-capital-gain-distribution":
                    successor_box2a_member = True
                    composable_box2a_members.add(fact_type["id"])
                if fact_type.get("id") == "tax.us.2025.f1099div.box12-exempt-interest-dividends":
                    successor_box12_member = True
                if fact_type.get("id") == "tax.us.2025.f1099int.box8-tax-exempt-interest":
                    successor_box8_member = True
                    composable_box8_members.add(fact_type["id"])
                if fact_type.get("id") == "tax.us.2025.f1099div.box7-foreign-tax-paid":
                    successor_box7_member = True
                    composable_box7_members.add(fact_type["id"])
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and "12" in fact_type.get("value_schema", {}).get("properties", {})
                ):
                    historical_recorded_box12 = True
                if (
                    fact_type.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                    and "7" in fact_type.get("value_schema", {}).get("properties", {})
                ):
                    historical_recorded_box7 = True
    # ADR-0050 decision 3: reject mixed historical recorded box-2a content and
    # successor family members in one adopted package graph.
    if historical_recorded_boxes_v1 and successor_box2a_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX2A_GRAPH",
            "package admits both historical recorded-boxes v1 (property 2a) and "
            "successor box-2a family members; exclusive graphs only",
        ))
    if historical_recorded_box12 and successor_box12_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX12_GRAPH",
            "package admits both historical recorded-boxes content with box 12 "
            "and successor box-12 family members; exclusive graphs only",
        ))
    if historical_recorded_box7 and successor_box7_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_BOX7_GRAPH",
            "package admits both historical recorded-boxes content with box 7 "
            "and successor box-7 family members; exclusive graphs only",
        ))
    # B8-C3: historical box-12-only line-2a@v1 is exclusive against the box-8
    # multi-family successor graph.
    if historical_line2a_v1 and successor_box8_member:
        issues.append(MemberIssue(
            package_id, package.get("version", ""), "MIXED_LINE2A_GRAPH",
            "package admits both historical rule.form1040-line2a@v1 and successor "
            "box-8 family members; exclusive graphs only",
        ))
    for pin, citizen in resolved:
        if citizen["schema"] not in _RULE_ARTIFACT_SCHEMAS:
            continue
        collect_names: set[str] = set()
        for expression in _rule_expression_nodes(citizen):
            for collect in _iter_collect_exprs(expression):
                name = collect.get("name")
                if isinstance(name, str):
                    collect_names.add(name)
                collect_set = collect.get("source_set")
                if not universe_guard_active:
                    continue
                declared_member = source_family_members.get(str(collect_set))
                if declared_member is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "COLLECT_TARGET_NOT_FAMILY",
                                              f"collect names source_set {collect_set!r}, which no package source-family declares"))
                elif name != declared_member:
                    issues.append(MemberIssue(pin["id"], pin["version"], "COLLECT_TARGET_NOT_FAMILY",
                                              f"collect targets {name!r}, not the declared member fact type {declared_member!r} of family {collect_set!r}"))
        consumed = collect_names | set(citizen.get("requires", []))
        consumed.update(
            ref for expression in _rule_expression_nodes(citizen)
            for ref in _iter_ref_names(expression)
        )
        consumed.update(
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_bound_source_names(expression)
        )
        for forbidden in sorted(consumed & recorded_non_composable):
            issues.append(MemberIssue(pin["id"], pin["version"], "RECORDED_NON_COMPOSABLE_INPUT",
                                      f"rule consumes recorded-non-composable content {forbidden!r}; the dividend universe does not compose residual recorded boxes"))
        # ADR-0050 decision 6/7: line 9 and line 16 successors consume selected
        # publications only — never raw box-2a members via collect/ref.
        publishes = citizen.get("publishes", "")
        if publishes in {
            "tax.us.2025.income.total-income",
            "tax.us.2025.tax.total-tax",
        }:
            raw_box2a = sorted(consumed & composable_box2a_members)
            if raw_box2a:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX2A_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-2a members "
                    f"{raw_box2a}; selected line-7a publication only",
                ))
            raw_box12 = sorted(consumed & composable_box12_members)
            if raw_box12:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX12_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-12 members "
                    f"{raw_box12}; exempt-interest dividends remain reported-only",
                ))
            raw_box8 = sorted(consumed & composable_box8_members)
            if raw_box8:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX8_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-8 members "
                    f"{raw_box8}; tax-exempt interest remains reported-only",
                ))
            raw_box7 = sorted(consumed & composable_box7_members)
            if raw_box7:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "RAW_BOX7_DOWNSTREAM_READ",
                    f"rule publishing {publishes!r} consumes raw box-7 members "
                    f"{raw_box7}; foreign tax paid is a credit source, never income",
                ))

    # 10. Attachment answer encoding guard (ADR-0036 production condition 2).
    # Completeness is presence-semantics only because every answer value is
    # truthy: the categorical all-truthy string domain pin is load-bearing, so
    # a boolean or otherwise falsy-encodable Part III answer fact type on an
    # attachment is rejected at admission.
    for pin, citizen in resolved:
        if citizen["schema"] not in ATTACHMENT_EXECUTABLE_SCHEMAS:
            continue
        answers = list(citizen["completeness"]["required_answers"])
        for branch in citizen["completeness"].get("branch_requirements", []):
            answers.extend(branch.get("adds_required", []))
        for answer in answers:
            answer_pin = answer["fact_type"]
            answer_key = _corpus_key(answer_pin["id"], answer_pin["version"])
            fact_type = fact_types_by_key.get(answer_key)
            if fact_type is None:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT",
                                          f"answer fact type {answer_key} not in package fact surface"))
                continue
            value_schema = fact_type.get("value_schema", {})
            domain = value_schema.get("enum")
            categorical = (
                list(value_schema) == ["enum"]
                and isinstance(domain, list)
                and len(domain) > 0
                and all(isinstance(v, str) and v for v in domain)
            )
            if not categorical:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_NOT_CATEGORICAL",
                                          f"answer fact type {answer_pin['id']!r} must declare a categorical all-truthy string domain "
                                          f"(e.g. yes/no); boolean or falsy-valued encodings can short-circuit completeness"))
            # ADR-0055 Decision 1: a "value"-checked answer's `equals` must
            # itself be a value the fact type's own declared domain admits -
            # a required equality against an impossible value can never be
            # satisfied, so completeness could never be reached honestly.
            elif answer.get("check") == "value" and answer.get("equals") not in domain:
                issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ANSWER_EQUALS_NOT_IN_DOMAIN",
                                          f"answer fact type {answer_pin['id']!r} check:value equals "
                                          f"{answer.get('equals')!r}, not in its own declared domain {domain}"))

        requirement = citizen.get("requirement", {})
        # attachment-rule.v1 (and the same top-level shape on later
        # versions) names threshold_parameter on the requirement itself.
        # The any_trigger loop below only sees pins nested under triggers.
        top_threshold = requirement.get("threshold_parameter")
        if isinstance(top_threshold, dict) and top_threshold:
            threshold_key = _corpus_key(
                top_threshold.get("id", ""),
                top_threshold.get("version", ""),
            )
            # Track 5d is bounded to version authority: reject when another
            # version of this parameter id is resolved but the pinned one is
            # not, so no sibling can stand in for it. A top-level threshold
            # whose parameter is absent altogether was never checked here;
            # runtime blocks it DEPENDENCY_ABSENT. That wider gap is reported
            # to the owner, not closed by this track.
            sibling_resolved = any(
                key[0] == threshold_key[0] for key in parameter_keys
            )
            if threshold_key not in parameter_keys and sibling_resolved:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TRIGGER_PARAMETER_ABSENT",
                    f"threshold parameter {threshold_key} is not a package parameter member",
                ))
        triggers = requirement.get("triggers", []) if requirement.get("kind") == "any_trigger" else []
        for trigger in triggers:
            if not isinstance(trigger, dict):
                continue
            if trigger.get("kind") == "derived_activity":
                fact_pin = trigger.get("fact_type", {})
                fact_key = _corpus_key(fact_pin.get("id", ""), fact_pin.get("version", ""))
                if fact_key not in fact_types_by_key:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_TRIGGER_FACT_TYPE_ABSENT",
                        f"derived_activity fact type {fact_key} not in package fact surface",
                    ))
            citation_pin = trigger.get("citation", {})
            citation_key = _corpus_key(citation_pin.get("id", ""), citation_pin.get("version", ""))
            if citation_key not in citation_keys:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TRIGGER_CITATION_ABSENT",
                    f"trigger citation {citation_key} is not an exact citation package member",
                ))
            threshold_pin = trigger.get("threshold_parameter", {})
            if threshold_pin:
                threshold_key = _corpus_key(threshold_pin.get("id", ""), threshold_pin.get("version", ""))
                if threshold_key not in parameter_keys:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_TRIGGER_PARAMETER_ABSENT",
                        f"trigger threshold parameter {threshold_key} is not a package parameter member",
                    ))

    # 10b. attachment-rule.v2 authority and row-set admission. Schema shape
    # alone cannot prove that a row set belongs to its declared family or that
    families_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] in {"source-family.v1", "source-family.v2"}
    }
    compositions_by_key = {
        (citizen["id"], citizen["version"]): citizen
        for _, citizen in resolved if citizen["schema"] == "taxable-interest-composition.v1"
    }
    row_publishers: dict[str, list[dict[str, Any]]] = {}
    closure_members: set[tuple[tuple[str, str] | None, tuple[str, str] | None]] = set()
    for _, member in resolved:
        if isinstance(member.get("publishes"), str):
            row_publishers.setdefault(member["publishes"], []).append(member)
        if member["schema"] in CLOSURE_MAPPING_SCHEMAS:
            for entry in member.get("families", [member]):
                closure_members.add((_exact_pin_key(entry.get("family")), _exact_pin_key(entry.get("member_fact_type"))))
    bound_row_symbols = {key[0] for key in fact_types_by_key} | {
        binding.get("symbol") for binding in package.get("input_bindings", [])
    }
    derived_row_families: dict[str, set[str]] = {}
    derived_subtotal_families: dict[str, str] = {}
    for pin, citizen in resolved:
        if citizen["schema"] not in ATTACHMENT_ROW_SET_SCHEMAS:
            continue
        if citizen["schema"] in ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS:
            part_ids = [part["part_id"] for part in citizen["itemizations"]]
            if len(set(part_ids)) != len(part_ids):
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_ROW_PART_ID_CONFLICT",
                    "itemization part ids must be unique",
                ))
        column_sources: dict[str, str] = {}
        for part in citizen["itemizations"]:
            for row_set in part["row_sets"]:
                subtotal = row_set["subtotal_symbol"]
                source = row_set["rows"]["op"]
                if column_sources.setdefault(subtotal, source) != source:
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_ROW_SOURCE_CONFLICT",
                        f"column {subtotal!r} admits both derived and asserted rows",
                    ))
        for part in citizen["itemizations"]:
            actual_slots: list[tuple[str, str, str]] = []
            for row_set in part["row_sets"]:
                rows = row_set["rows"]
                family_pin = rows["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                if family is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_FAMILY_ABSENT",
                                              f"part {part['part_id']!r} names absent family {family_pin}"))
                    continue
                if rows["op"] == "collect_subject_results":
                    if not _derived_attachment_authority_matches(
                        part, row_set, family, row_publishers, fact_types_by_key, closure_members, bound_row_symbols,
                    ):
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH",
                            f"part {part['part_id']!r} must share an exact publisher, subject and closure with its subtotal",
                        ))
                    else:
                        derived_row_families.setdefault(rows["publisher"]["id"], set()).add(family["id"])
                        derived_row_families.setdefault(row_publishers[row_set["subtotal_symbol"]][0]["id"], set()).add(family["id"])
                        derived_subtotal_families[row_set["subtotal_symbol"]] = family["id"]
                    continue
                if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_MEMBER_MISMATCH",
                                              f"part {part['part_id']!r} row member does not equal family {family['id']!r} canonical predicate"))
                if row_set["subtotal_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_SUBTOTAL_MISMATCH",
                                              f"part {part['part_id']!r} row subtotal is not authorized by family {family['id']!r}"))
                actual_slots.append((family["id"], family["version"], row_set["subtotal_symbol"]))
            if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part["row_sets"]):
                continue  # The derived-row authority check above covers the entire part.
            authority = part["authority"]
            if authority["kind"] == "single_family":
                family_pin = authority["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                authority_slots: list[tuple[str, str, str]] = [] if family is None else [(family["id"], family["version"], family["authorizes_subtotal"])]
                if actual_slots != authority_slots:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} row sets {actual_slots} do not exactly equal authority {authority_slots}"))
                limited_to = part["tie_out"].get("limited_to") if citizen["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS else None
                if limited_to is not None:
                    # v12: a limited part's line is the lesser of the rows' subtotal and the limit,
                    # so it is not the family subtotal; the limit must be a published symbol
                    # distinct from the line and the subtotal (row-set checks above still apply).
                    if limited_to["symbol"] not in row_publishers:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LIMIT_SYMBOL_ABSENT",
                                                  f"part {part['part_id']!r} limit symbol {limited_to['symbol']!r} is not published by a package rule"))
                    if limited_to["symbol"] in {part["tie_out"]["line_symbol"], *(rs["subtotal_symbol"] for rs in part["row_sets"])}:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LIMIT_SYMBOL_ABSENT",
                                                  f"part {part['part_id']!r} limit symbol must differ from its line and row subtotal"))
                elif family is not None and part["tie_out"]["line_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r} line symbol does not equal its family subtotal"))
                if citizen["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and part.get("applies_when") == "line_nonzero" \
                        and part["tie_out"]["line_symbol"] not in row_publishers:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r} applies on its line, which no package rule publishes"))
            else:
                if citizen["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and (
                    part.get("applies_when") == "family_nonempty" or part["tie_out"].get("limited_to") is not None
                ):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                              f"part {part['part_id']!r}: applies_when family_nonempty and limited_to need a single-family authority"))
                comp_pin = authority["composition"]
                comp = compositions_by_key.get((comp_pin["id"], comp_pin["version"]))
                authority_slots = [] if comp is None else [
                    (slot["source_family"]["id"], slot["source_family"]["version"], slot["authorizes_subtotal"])
                    for slot in comp["constituents"]
                ]
                if sorted(actual_slots) != sorted(authority_slots) or len(actual_slots) != len(authority_slots):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} row sets {actual_slots} do not exactly equal composition slots {authority_slots}"))
                if comp is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_ABSENT",
                                              f"part {part['part_id']!r} names absent composition {comp_pin}"))
                elif part["tie_out"]["line_symbol"] != comp["publishes"]:
                    subtractive_positive_basis = (
                        citizen["schema"] in ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS
                        and part["tie_out"].get("operation") == "subtract"
                        and bool(part.get("adjustment_rows"))
                        and comp.get("publishes") == "tax.us.2025.interest.positive-total"
                        and part["tie_out"]["line_symbol"] == "tax.us.2025.interest.taxable-total"
                    )
                    if not subtractive_positive_basis:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                                  f"part {part['part_id']!r} line symbol does not equal composition publication"))

    # 10c. attachment-rule.v6 keeps the v2 positive row contract and adds a
    # closed, typed subtractive surface.  The schema fixes the vocabulary;
    # admission fixes the joins and the signed whole-part surface.
    for pin, citizen in resolved:
        if citizen["schema"] not in ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS:
            continue
        for part in citizen["itemizations"]:
            actual_positive = [row_set["subtotal_symbol"] for row_set in part["row_sets"]]
            actual_adjustments: list[str] = []
            for row in part["adjustment_rows"]:
                if "selection" in row:
                    actual_adjustments.extend(path["subtotal_symbol"] for path in row["selection"]["paths"])
                else:
                    actual_adjustments.append(row["subtotal_symbol"])
            tie_out = part["tie_out"]
            if tie_out["positive_subtotals"] != actual_positive:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_SURFACE_MISMATCH",
                    f"part {part['part_id']!r} positive tie-out surface does not equal row sets",
                ))
            if tie_out["adjustment_subtotals"] != actual_adjustments:
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_SURFACE_MISMATCH",
                    f"part {part['part_id']!r} adjustment tie-out surface does not equal adjustment rows",
                ))
            if tie_out["operation"] != "subtract":
                issues.append(MemberIssue(
                    pin["id"], pin["version"], "ATTACHMENT_TIE_OUT_OPERATION_INVALID",
                    f"part {part['part_id']!r} must use the existing subtract vocabulary",
                ))
            if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part["row_sets"]):
                continue  # The derived-row authority admits no adjustment surface.
            actual_slots = []
            for row_set in part["row_sets"]:
                rows = row_set["rows"]
                family_pin = rows["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                if family is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_FAMILY_ABSENT",
                                              f"part {part['part_id']!r} names absent family {family_pin}"))
                    continue
                if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_MEMBER_MISMATCH",
                                              f"part {part['part_id']!r} row member does not equal family {family['id']!r} canonical predicate"))
                if row_set["subtotal_symbol"] != family["authorizes_subtotal"]:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ROW_SUBTOTAL_MISMATCH",
                                              f"part {part['part_id']!r} row subtotal is not authorized by family {family['id']!r}"))
                actual_slots.append((family["id"], family["version"], row_set["subtotal_symbol"]))
            for adjustment in part["adjustment_rows"]:
                expected_binding = _V3_ADJUSTMENT_BINDINGS.get(adjustment["kind"])
                if expected_binding is not None:
                    expected_label, _expected_family_token = expected_binding
                    if adjustment["label"] != expected_label:
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_LABEL_MISMATCH",
                            f"part {part['part_id']!r} kind {adjustment['kind']!r} requires label {expected_label!r}",
                        ))
                sources: list[tuple[dict[str, Any], str]] = []
                if "selection" in adjustment:
                    selection = adjustment["selection"]
                    paths = selection.get("paths", [])
                    path_ids = [path.get("id") for path in paths]
                    if selection.get("mode") != "exclusive_presence":
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_MODE_INVALID",
                            f"part {part['part_id']!r} exclusive_presence must declare mode exclusive_presence",
                        ))
                    if len(paths) != 2 or len(set(path_ids)) != len(path_ids):
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_PATHS_INVALID",
                            f"part {part['part_id']!r} exclusive_presence must declare exactly two uniquely identified paths",
                        ))
                    if selection.get("conflict") != "refuse":
                        issues.append(MemberIssue(
                            pin["id"], pin["version"], "ATTACHMENT_EXCLUSIVE_PRESENCE_CONFLICT_UNDECLARED",
                            f"part {part['part_id']!r} exclusive_presence must declare conflict refuse",
                        ))
                    for path in adjustment["selection"]["paths"]:
                        sources.append((path["rows"], path["subtotal_symbol"]))
                else:
                    sources.append((adjustment["rows"], adjustment["subtotal_symbol"]))
                for rows, subtotal_symbol in sources:
                    if rows.get("op") == "enumerate_published":
                        ft = rows["fact_type"]
                        if (ft["id"], ft["version"]) not in fact_types_by_key:
                            issues.append(MemberIssue(
                                pin["id"], pin["version"], "ATTACHMENT_ENUMERATE_FACT_TYPE_ABSENT",
                                f"part {part['part_id']!r} enumerate_published names absent fact type {ft}",
                            ))
                        continue
                    family_pin = rows["source_family"]
                    if expected_binding is not None:
                        _expected_label, expected_family_token = expected_binding
                        actual_family_token = family_pin["id"].rsplit(".", 1)[-1]
                        if actual_family_token != expected_family_token:
                            issues.append(MemberIssue(
                                pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_AUTHORITY_MISMATCH",
                                f"part {part['part_id']!r} kind {adjustment['kind']!r} requires the {expected_family_token!r} class authority, got {family_pin!r}",
                            ))
                    family = families_by_key.get((family_pin["id"], family_pin["version"]))
                    if family is None:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT",
                                                  f"part {part['part_id']!r} names absent adjustment family {family_pin}"))
                        continue
                    if rows["member_fact_type"]["id"] != family["member_predicate"]["fact_type"]:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_MEMBER_MISMATCH",
                                                  f"part {part['part_id']!r} adjustment member does not equal family {family['id']!r} canonical predicate"))
                    if subtotal_symbol != family["authorizes_subtotal"]:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_SUBTOTAL_MISMATCH",
                                                  f"part {part['part_id']!r} adjustment subtotal is not authorized by family {family['id']!r}"))
            if (
                pin["id"] == "tax.us.2025.rule.attachment.schedule-b"
                and pin["version"] == "v4"
            ):
                actual_adjustment_slots = [
                    (adjustment["rows"]["source_family"]["id"], adjustment["subtotal_symbol"])
                    for adjustment in part["adjustment_rows"]
                ]
                expected_adjustment_slots = list(_V11_ADJUSTMENT_SLOTS) if part["part_id"] == "part-i-interest" else []
                if sorted(actual_adjustment_slots) != sorted(expected_adjustment_slots) or len(actual_adjustment_slots) != len(expected_adjustment_slots):
                    issues.append(MemberIssue(
                        pin["id"], pin["version"], "ATTACHMENT_ADJUSTMENT_CLASS_SURFACE_MISMATCH",
                        f"v11 Schedule B part {part['part_id']!r} adjustment slots {actual_adjustment_slots} do not equal the exact three-class surface",
                    ))
            authority = part["authority"]
            if authority["kind"] == "single_family":
                family_pin = authority["source_family"]
                family = families_by_key.get((family_pin["id"], family_pin["version"]))
                authority_slots = [] if family is None else [(family["id"], family["version"], family["authorizes_subtotal"])]
                if actual_slots != authority_slots:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} positive row sets do not equal authority"))
            else:
                comp_pin = authority["composition"]
                comp = compositions_by_key.get((comp_pin["id"], comp_pin["version"]))
                authority_slots = [] if comp is None else [
                    (slot["source_family"]["id"], slot["source_family"]["version"], slot["authorizes_subtotal"])
                    for slot in comp["constituents"]
                ]
                if sorted(actual_slots) != sorted(authority_slots) or len(actual_slots) != len(authority_slots):
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH",
                                              f"part {part['part_id']!r} positive row sets do not equal composition slots"))
                if comp is None:
                    issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_COMPOSITION_ABSENT",
                                              f"part {part['part_id']!r} names absent composition {comp_pin}"))
                elif tie_out["line_symbol"] != comp["publishes"]:
                    subtractive_positive_basis = (
                        citizen["schema"] in ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS
                        and tie_out.get("operation") == "subtract"
                        and bool(part.get("adjustment_rows"))
                        and comp.get("publishes") == "tax.us.2025.interest.positive-total"
                        and tie_out["line_symbol"] == "tax.us.2025.interest.taxable-total"
                    )
                    if not subtractive_positive_basis:
                        issues.append(MemberIssue(pin["id"], pin["version"], "ATTACHMENT_LINE_AUTHORITY_MISMATCH",
                                                  f"part {part['part_id']!r} line symbol does not equal composition publication"))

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
    binding_fact_types_local = {
        binding["symbol"]: binding["fact_type"]["id"]
        for binding in package.get("input_bindings", [])
    }
    binding_versions = {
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
        if citizen["schema"] not in RULE_DECLARED_REFS_OUTSIDE_REQUIRES:
            continue
        member_names = {
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_cds_member_names(expression)
        }
        categorical_fact_types = {
            name for expression in _rule_expression_nodes(citizen)
            for name in _iter_category_literal_fact_types(expression)
        }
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
        pinned = {
            pin for expression in _rule_expression_nodes(citizen)
            for pin in _iter_category_literal_fact_type_pins(expression)
        }
        for fact_type_id, fact_type_version in sorted(pinned):
            if (fact_type_id, fact_type_version) not in fact_types_by_key:
                issues.append(MemberIssue(pin["id"], pin["version"], "CATEGORY_LITERAL_PIN_STALE",
                                          f"category_literal names {fact_type_id!r} version "
                                          f"{fact_type_version!r}, which is not a member of this "
                                          f"package's fact surface"))

    # 10c. Field-ref load-time check (ADR-0067 Decision 4): a `ref` node's
    # optional `field` must name a property on the bound fact type's
    # value_schema.properties. Misspelled fields and field-on-scalar are
    # rejected here, never as a silent None/zero at evaluation.
    for pin, citizen in resolved:
        if citizen["schema"] not in RULE_FIELD_REF_SCHEMAS:
            continue
        if citizen["schema"] in RULE_FIELD_REF_TOP_LEVEL_SCHEMAS:
            issues.extend(check_field_ref_bindings(
                citizen, {}, binding_fact_types_local,
                fact_types_by_key=fact_types_by_key,
                binding_versions=binding_versions,
            ))
            continue
        for expression in _rule_expression_nodes(citizen):
            field_rule = dict(citizen)
            field_rule["when"] = expression
            field_rule["value"] = None
            issues.extend(check_field_ref_bindings(
                field_rule, {}, binding_fact_types_local,
                fact_types_by_key=fact_types_by_key,
                binding_versions=binding_versions,
            ))

    # 11. Unique output ownership (decision 7)
    declared_conflicts = {c["symbol"] for c in package.get("conflict_semantics", [])}
    output_owners: dict[str, str] = {}
    for symbol, owners in sorted(produced.items()):
        if len(owners) > 1 and symbol not in declared_conflicts:
            issues.append(MemberIssue(owners[1], "", "OUTPUT_OWNERSHIP_CONFLICT",
                                      f"symbol {symbol!r} published by {sorted(owners)}"))
        output_owners[symbol] = owners[0]

    # 12. Declarative Constraints (ADR-0066)
    families_by_id: dict[str, dict[str, Any]] = {}
    families_by_subtotal: dict[str, str] = {}
    for _pin, citizen in resolved:
        if citizen["schema"] in {"source-family.v1", "source-family.v2"}:
            families_by_id[citizen["id"]] = citizen
            families_by_subtotal[citizen["authorizes_subtotal"]] = citizen["id"]
    for symbol, family_id in derived_subtotal_families.items():
        families_by_subtotal.setdefault(symbol, family_id)
    derived_families = set(derived_subtotal_families.values())
    for _, citizen in resolved:
        for path in v13_selection_declarations(citizen):
            activity = path.get("activity")
            if not isinstance(activity, Mapping) or activity.get("kind") != "source_nonempty":
                continue
            family = activity.get("source_family")
            if not isinstance(family, Mapping) or family.get("id") not in derived_families:
                continue
            if path.get("when") == {"op": "require_closed", "source_set": family["id"]}:
                derived_row_families.setdefault(citizen["id"], set()).add(family["id"])

    MAX_PREDICATE_DEPTH = 6
    for family_id, family in sorted(families_by_id.items()):
        constraints = family.get("member_constraints")
        constraint_items: list[Any]
        if isinstance(constraints, dict):
            constraint_items = list(constraints.get("constraints") or [])
        elif isinstance(constraints, list):
            constraint_items = constraints
        else:
            constraint_items = []
        for constraint in constraint_items:
            if not isinstance(constraint, dict):
                continue
            depth = _predicate_depth(constraint.get("violated_when"))
            if depth > MAX_PREDICATE_DEPTH:
                issues.append(MemberIssue(
                    family_id, family.get("version", ""), "MEMBER_CONSTRAINT_TOO_DEEP",
                    f"constraint {constraint.get('id')!r} nests {depth} levels, over the "
                    f"declared bound of {MAX_PREDICATE_DEPTH}",
                ))
        for rule in family.get("identity_exclusivity", []) or []:
            counterpart = rule["incompatible_family"]["id"]
            if counterpart not in families_by_id:
                issues.append(MemberIssue(
                    family_id, family.get("version", ""), "EXCLUSIVITY_COUNTERPART_ABSENT",
                    f"exclusivity rule {rule['id']!r} names family {counterpart!r}, "
                    f"which is not a member of this package",
                ))

    final_resolved = compile_validation_graph(
        [citizen for _, citizen in resolved], families_by_id, families_by_subtotal, schemas,
        derived_row_families=derived_row_families,
    )
    final_resolved = [
        {**member, "recorded_column_family": family_id}
        if (family_id := derived_subtotal_families.get(member.get("publishes", ""))) is not None
        and not _is_constrained(families_by_id[family_id])
        else member
        for member in final_resolved
    ]
    issues.extend(check_validation_graph(
        final_resolved, families_by_id, families_by_subtotal, package_id,
        derived_row_families=derived_row_families,
    ))

    return PackageValidation(
        package_id=package_id,
        ok=not issues,
        issues=tuple(issues),
        output_owners=output_owners,
        citation_resolutions=tuple(
            CitationResolution(citation_id=citation_id, version=version)
            for citation_id, version in sorted(citation_keys)
        ),
        resolved_members=tuple(final_resolved),
    )
