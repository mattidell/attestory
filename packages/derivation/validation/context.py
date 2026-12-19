"""State shared by the ordered passes of `validate_package`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, TYPE_CHECKING

from packages.derivation.loader import DerivationSchemas
from packages.derivation.rule_ast import ParsedAttachmentRule, ParsedRuleArtifact

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


@dataclass(slots=True)
class ValidationContext:
    """What one `validate_package` call has resolved so far.

    The inputs are fixed at construction. Each pass appends to ``issues`` in the
    order the checks run, so issue order is the pass order. The remaining fields
    are filled by the pass named beside them and read by the passes after it.
    """

    package: dict[str, Any]
    corpus: dict[tuple[str, str], dict[str, Any]]
    schemas: DerivationSchemas
    published_citizen_checksums: Mapping[tuple[str, str], str] | None
    corpus_checksums: Mapping[tuple[str, str], str] | None
    package_id: str
    package_scope: dict[str, Any]
    admitted: list[str]
    has_admitted: bool
    issues: list[MemberIssue] = field(default_factory=list)
    # resolve_members: (pin, citizen) for every member that resolved.
    resolved: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    resolved_by_key: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    parsed_rules: dict[tuple[str, str], ParsedRuleArtifact] = field(default_factory=dict)
    parsed_attachments: dict[tuple[str, str], ParsedAttachmentRule] = field(default_factory=dict)
    member_ids: set[str] = field(default_factory=set)
    citation_keys: set[tuple[str, str]] = field(default_factory=set)
    parameter_keys: set[tuple[str, str]] = field(default_factory=set)
    # check_members: published symbol -> ids of the members that publish it.
    produced: dict[str, list[str]] = field(default_factory=dict)
    # compile_fact_surface, then narrowed by apply_migrations.
    fact_surface: set[tuple[str, str]] = field(default_factory=set)
    fact_types_by_key: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    fact_quantities: dict[str, dict[str, Any]] = field(default_factory=dict)
    fact_defaults: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    # check_explanation_members
    citation_names: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    # check_input_bindings
    input_symbols: set[str] = field(default_factory=set)
    # check_attachment_row_sets
    families_by_key: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    compositions_by_key: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    row_publishers: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    derived_row_families: dict[str, set[str]] = field(default_factory=dict)
    derived_subtotal_families: dict[str, str] = field(default_factory=dict)
    # check_conditional_dependency_domains
    binding_fact_types: dict[str, str] = field(default_factory=dict)
    binding_versions: dict[str, str] = field(default_factory=dict)
    # check_output_ownership
    output_owners: dict[str, str] = field(default_factory=dict)
    # check_declarative_constraints
    final_resolved: list[dict[str, Any]] = field(default_factory=list)
