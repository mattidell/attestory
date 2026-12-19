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
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from packages.kernel.schema_registry import SchemaValidationError
from packages.derivation.loader import DerivationSchemas
from packages.derivation.rule_ast import parse_attachment, parse_rule
from packages.derivation.shapes import is_attachment, is_rule
from packages.derivation.validation.closure import (
    ANSWER_EXPLANATION_SCHEMAS as ANSWER_EXPLANATION_SCHEMAS,
    CITATION_NAME_SCHEMAS as CITATION_NAME_SCHEMAS,
    CLOSURE_MAPPING_SCHEMAS as CLOSURE_MAPPING_SCHEMAS,
    FAMILY_BLOCK_EXPLANATION_SCHEMAS as FAMILY_BLOCK_EXPLANATION_SCHEMAS,
    INPUT_QUESTION_SCHEMAS as INPUT_QUESTION_SCHEMAS,
    _SCOPE_KEYS,
    _SUPPORTED_SEMANTIC_SCHEMAS as _SUPPORTED_SEMANTIC_SCHEMAS,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import (
    FIELD_REF_NOT_OBJECT as FIELD_REF_NOT_OBJECT,
    FIELD_REF_UNKNOWN_FIELD as FIELD_REF_UNKNOWN_FIELD,
    check_field_ref_bindings as check_field_ref_bindings,
)
from packages.derivation.validation.graph import (
    check_validation_graph as check_validation_graph,
    compile_validation_graph as compile_validation_graph,
)
from packages.derivation.validation.passes import PASSES
from packages.derivation.validation.selection import (
    _v13_selection_issues as _v13_selection_issues,
    selection_activity_fact_pins as selection_activity_fact_pins,
    subject_result_read_symbols as subject_result_read_symbols,
    v13_selection_declarations as v13_selection_declarations,
)
from packages.derivation.validation.walkers import (
    _iter_link_coverage_nodes as _iter_link_coverage_nodes,
)


def _families_reached(
    citizen: Mapping[str, Any], families_by_subtotal: Mapping[str, str]
) -> set[tuple[str, str]]:
    """(family_id, relationship) pairs this citizen structurally touches."""
    reached: set[tuple[str, str]] = set()
    if is_rule(citizen):
        parsed = parse_rule(dict(citizen))
        for symbol in parsed.requires:
            if symbol in families_by_subtotal:
                reached.add((families_by_subtotal[symbol], "reads_subtotal"))
        for family_id in parsed.source_sets:
            reached.add((family_id, "itemizes_members"))

    elif is_attachment(citizen):
        parsed_att = parse_attachment(dict(citizen))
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
        for family_id in parsed_att.source_sets:
            reached.add((family_id, "itemizes_members"))
        for item in citizen.get("itemizations", []):
            for row_set in item.get("row_sets", []):
                symbol = row_set.get("subtotal_symbol")
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))
            tie = item.get("tie_out", {})
            for symbol in [tie.get("line_symbol")] + list(tie.get("positive_subtotals", [])):
                if symbol in families_by_subtotal:
                    reached.add((families_by_subtotal[symbol], "reads_subtotal"))

    return reached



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


_CITIZEN_CHECKSUM_OBSERVER: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar(
    "citizen_checksum_observer", default=None,
)


@contextmanager
def observing_citizen_checksums(observer: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Call ``observer`` with each citizen body hashed in this scope. A test seam."""
    token = _CITIZEN_CHECKSUM_OBSERVER.set(observer)
    try:
        yield
    finally:
        _CITIZEN_CHECKSUM_OBSERVER.reset(token)


def citizen_checksum(citizen: dict[str, Any]) -> str:
    """Return the SHA-256 of canonical citizen bytes."""
    observer = _CITIZEN_CHECKSUM_OBSERVER.get()
    if observer is not None:
        observer(citizen)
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

    ctx = ValidationContext(
        package=package,
        corpus=corpus,
        schemas=schemas,
        published_citizen_checksums=published_citizen_checksums,
        corpus_checksums=corpus_checksums,
        package_id=package_id,
        package_scope={key: package["scope"].get(key) for key in _SCOPE_KEYS},
        admitted=package.get("admitted_schemas", []),
        has_admitted="admitted_schemas" in package,
    )
    for validation_pass in PASSES:
        validation_pass(ctx)

    return PackageValidation(
        package_id=package_id,
        ok=not ctx.issues,
        issues=tuple(ctx.issues),
        output_owners=ctx.output_owners,
        citation_resolutions=tuple(
            CitationResolution(citation_id=citation_id, version=version)
            for citation_id, version in sorted(ctx.citation_keys)
        ),
        resolved_members=tuple(ctx.final_resolved),
    )
