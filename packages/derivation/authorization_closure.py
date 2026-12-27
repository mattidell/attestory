"""Rule-scoped dependency-closure digest (ADR-0069 Decision 5).

The re-authorization boundary hashes only the declarations reachable from
the specific rule id(s) a taxpayer's calculation composes — not the whole
adopted package. Reachability reuses, read-only, the expression-tree
walkers ``package_validation.py`` already uses for its entrypoint-rooted
BFS, and roots that walk at the composed rule(s) instead.

Adjacency covers every member kind that BFS emits edges for: rules,
form fields, closure mappings, input questions and answer explanations,
compositions, source families, attachments, bundles, family-block
explanations, citation names, and role-canon as an inbound dependency of
every other member. A ``link_coverage`` node adds the same edges package
validation adds: the reduction publisher, the link fact type, bundles that
contain that fact type, and ``empty.parameter``.

This module does not edit ``package_validation.py``.
"""

from __future__ import annotations

from typing import Any, Final, Mapping

from packages.kernel.canonical import canonical_sha256
from packages.derivation.package_validation import (
    CLOSURE_MAPPING_SCHEMAS,
    ANSWER_EXPLANATION_SCHEMAS,
    CITATION_NAME_SCHEMAS,
    FAMILY_BLOCK_EXPLANATION_SCHEMAS,
    INPUT_QUESTION_SCHEMAS,
)
from packages.derivation.rule_ast import RuleAstError, layered_fact_pins, parsed_rule
from packages.derivation.validation.walkers import (
    _citation_name_fact_members,
    _exact_pin_key,
)
from packages.derivation.validation.passes_bindings import ORDINARY_DEFAULTS_POSTURE
from packages.derivation.validation.selection import (
    selection_activity_fact_pins,
    subject_result_read_symbols,
    v13_selection_declarations,
)

from packages.derivation.shapes import (
    has_declared_shape,
    is_attachment,
    is_group_mapping,
    is_rule,
)

Citizen = dict[str, Any]
MemberPin = tuple[str, str]
PinnedCorpus = Mapping[MemberPin, Citizen]
Corpus = Mapping[str, Citizen] | PinnedCorpus


def _pinned_corpus(corpus: Corpus) -> dict[MemberPin, Citizen]:
    return {
        (key, str(citizen.get("version", ""))) if isinstance(key, str) else key: citizen
        for key, citizen in corpus.items()
    }

_FORM_FIELD_SCHEMAS: Final = frozenset({"form-field.v1"})
_BUNDLE_SCHEMAS: Final = frozenset({"bundle.v1"})
_SOURCE_FAMILY_SCHEMAS: Final = frozenset({"source-family.v1"})


def _binding_fact_types(package: Mapping[str, Any] | None) -> dict[str, str]:
    if package is None:
        return {}
    return {
        binding["symbol"]: binding["fact_type"]["id"]
        for binding in package.get("input_bindings", [])
        if isinstance(binding, dict)
        and isinstance(binding.get("symbol"), str)
        and isinstance(binding.get("fact_type"), dict)
        and isinstance(binding["fact_type"].get("id"), str)
    }


def _citizen_fingerprint(citizen: Citizen) -> str:
    return canonical_sha256(citizen)


def build_dependency_edges(
    corpus: Corpus,
    *,
    package: Mapping[str, Any] | None = None,
) -> dict[str, set[str]]:
    """Report dependencies by ID for callers that only need member IDs."""
    edges: dict[str, set[str]] = {}
    for (cid, _), dependencies in build_pinned_dependency_edges(
        _pinned_corpus(corpus), package=package,
    ).items():
        edges.setdefault(cid, set()).update(dep_id for dep_id, _ in dependencies)
    return edges


def build_pinned_dependency_edges(
    corpus: PinnedCorpus,
    *,
    package: Mapping[str, Any] | None = None,
) -> dict[MemberPin, set[MemberPin]]:
    """Build dependencies between exact package member pins."""
    pins_by_id: dict[str, set[MemberPin]] = {}
    for pin in corpus:
        pins_by_id.setdefault(pin[0], set()).add(pin)
    ids = pins_by_id.keys()
    edges: dict[MemberPin, set[MemberPin]] = {}
    binding_fact_types = _binding_fact_types(package)
    gated_symbols = {
        b["symbol"]
        for b in (package.get("input_bindings", []) if isinstance(package, Mapping) else ())
        if isinstance(b, Mapping) and "posture_scope" in b and isinstance(b.get("symbol"), str)
    }
    gated_fact_types = {
        b["fact_type"]["id"]
        for b in (package.get("input_bindings", []) if isinstance(package, Mapping) else ())
        if isinstance(b, Mapping)
        and "posture_scope" in b
        and isinstance(b.get("fact_type"), Mapping)
        and isinstance(b["fact_type"].get("id"), str)
    }
    citation_fact_members = (
        _citation_name_fact_members(corpus.items())
        if any(citizen.get("schema") in CITATION_NAME_SCHEMAS or "layered" in citizen for citizen in corpus.values())
        else {}
    )

    produced: dict[str, list[MemberPin]] = {}
    bundles_for_fact: dict[str, set[MemberPin]] = {}
    families_by_id: dict[str, set[MemberPin]] = {}
    role_canons: set[MemberPin] = set()
    for pin, citizen in corpus.items():
        schema = citizen.get("schema", "")
        if is_rule(citizen) and "publishes" in citizen:
            produced.setdefault(citizen["publishes"], []).append(pin)
        if schema in _BUNDLE_SCHEMAS:
            for fact in citizen.get("fact_types", []):
                fact_id = fact.get("id")
                if isinstance(fact_id, str):
                    bundles_for_fact.setdefault(fact_id, set()).add(pin)
        if schema in _SOURCE_FAMILY_SCHEMAS:
            families_by_id.setdefault(citizen.get("id", pin[0]), set()).add(pin)
        if schema == "role-canon.v1":
            role_canons.add(pin)

    for pin, citizen in corpus.items():
        dependencies: set[str] = set()
        pinned_dependencies = edges[pin] = set()
        schema = citizen.get("schema", "")
        if schema != "role-canon.v1":
            pinned_dependencies.update(role_canons)

        if is_rule(citizen):
            # Callers outside validate_package (e.g. unit-test fixture stubs
            # such as an empty-args add) may pass unvalidated rule dicts;
            # keep non-expression edges instead of crashing on RuleAstError.
            try:
                parsed = parsed_rule(citizen)
            except RuleAstError:
                parsed = None
            declared_refs = set(citizen.get("requires", []))
            if parsed is not None:
                declared_refs.update(parsed.referenced_symbols)
                if has_declared_shape(citizen) and parsed.selection is not None:
                    for arm in parsed.selection.paths:
                        declared_refs.update(arm.requires)
                    if parsed.selection.default is not None:
                        declared_refs.update(parsed.selection.default.requires)
            for req in declared_refs:
                for producer_pin in produced.get(req, []):
                    pinned_dependencies.add(producer_pin)
                pinned_dependencies.update(
                    bundles_for_fact.get(binding_fact_types.get(req, ""), set())
                )
                if req in gated_symbols:
                    pinned_dependencies.update(bundles_for_fact.get(ORDINARY_DEFAULTS_POSTURE, set()))
            if parsed is not None:
                for source_set in parsed.facts.collect_source_sets:
                    pinned_dependencies.update(families_by_id.get(source_set, ()))
                for name in parsed.facts.bound_source_names:
                    pinned_dependencies.update(bundles_for_fact.get(name, set()))
                for pid in parsed.facts.parameter_and_table_ids:
                    if pid in ids:
                        dependencies.add(pid)
                if parsed.layered is not None:
                    for layered_pin in layered_fact_pins(parsed.layered):
                        pinned_dependencies.update(
                            citation_fact_members.get((layered_pin.id, layered_pin.version), set()))
            composition = citizen.get("composition")
            if isinstance(composition, dict) and composition.get("id") in ids:
                dependencies.add(composition["id"])
            for citation in citizen.get("citations", []):
                cite_id = citation.get("id") if isinstance(citation, dict) else None
                if cite_id in ids:
                    cite_ver = citation.get("version")
                    pinned_dependencies.update(
                        target for target in pins_by_id[cite_id] if cite_ver is None or target[1] == cite_ver
                    )
            if parsed is not None:
                for cov_node in parsed.value_facts.link_coverage_nodes:
                    for producer_pin in produced.get(cov_node.reductions, []):
                        if producer_pin != pin:
                            pinned_dependencies.add(producer_pin)
                    for other_pin, other in corpus.items():
                        if (
                            other.get("schema") == "fact-type.v1"
                            and other.get("id") == cov_node.links
                        ):
                            pinned_dependencies.add(other_pin)
                    pinned_dependencies.update(bundles_for_fact.get(cov_node.links, set()))
                    if cov_node.empty_parameter.id in ids:
                        dependencies.add(cov_node.empty_parameter.id)
                for count_node in parsed.value_facts.link_count_nodes:
                    for other_pin, other in corpus.items():
                        if other.get("schema") == "fact-type.v1" and other.get("id") == count_node.links:
                            pinned_dependencies.add(other_pin)
                    pinned_dependencies.update(bundles_for_fact.get(count_node.links, set()))
                for shared_node in parsed.value_facts.shared_key_count_nodes:
                    for other_pin, other in corpus.items():
                        if other.get("schema") == "fact-type.v1" and other.get("id") == shared_node.fact_type:
                            pinned_dependencies.add(other_pin)
                    pinned_dependencies.update(bundles_for_fact.get(shared_node.fact_type, set()))
                for paired_node in parsed.facts.require_paired_nodes:
                    for fact_name in (paired_node.withholding, *paired_node.income):
                        if not fact_name:
                            continue
                        for other_pin, other in corpus.items():
                            if other.get("schema") == "fact-type.v1" and other.get("id") == fact_name:
                                pinned_dependencies.add(other_pin)
                        pinned_dependencies.update(bundles_for_fact.get(fact_name, set()))
            # ADR 0077 Parts 3 and 4: the same edges package validation
            # adds for a v13 selection.
            for declaration in v13_selection_declarations(citizen):
                for read_symbol in subject_result_read_symbols(declaration):
                    pinned_dependencies.update(produced.get(read_symbol, []))
                activity = declaration.get("activity")
                if not isinstance(activity, dict):
                    continue
                family_pin = activity.get("source_family")
                if isinstance(family_pin, dict) and family_pin.get("id") in ids:
                    dependencies.add(family_pin["id"])
                for activity_pin in selection_activity_fact_pins(activity):
                    activity_fact = activity_pin.get("id")
                    if not isinstance(activity_fact, str):
                        continue
                    for other_pin, other in corpus.items():
                        if other.get("schema") == "fact-type.v1" and other.get("id") == activity_fact:
                            pinned_dependencies.add(other_pin)
                        # An unfinished entry of this list stops the selection.
                        if other.get("entry_started_by") and other["member_predicate"]["fact_type"] == activity_fact:
                            pinned_dependencies.add(other_pin)
                    pinned_dependencies.update(bundles_for_fact.get(activity_fact, set()))
            if has_declared_shape(citizen):
                selection = citizen.get("selection")
                if isinstance(selection, dict):
                    for path in selection.get("paths", []):
                        if not isinstance(path, dict):
                            continue
                        activity = path.get("activity", {})
                        if not isinstance(activity, dict):
                            continue
                        family_pin = activity.get("source_family")
                        if isinstance(family_pin, dict) and family_pin.get("id") in ids:
                            dependencies.add(family_pin["id"])
                        for pin_key in ("member_fact_type", "fact_type"):
                            fact_pin = activity.get(pin_key)
                            if isinstance(fact_pin, dict):
                                fact_id = fact_pin.get("id")
                                if isinstance(fact_id, str):
                                    pinned_dependencies.update(bundles_for_fact.get(fact_id, set()))
                aggregation = citizen.get("aggregation")
                if isinstance(aggregation, dict):
                    source_fact = aggregation.get("source_fact_type", {})
                    if isinstance(source_fact, dict):
                        fact_id = source_fact.get("id")
                        if isinstance(fact_id, str):
                            pinned_dependencies.update(bundles_for_fact.get(fact_id, set()))
                    source_rule = aggregation.get("source_rule", {})
                    if isinstance(source_rule, dict):
                        source_id = source_rule.get("id")
                        if source_id in ids:
                            dependencies.add(source_id)

        elif schema in _FORM_FIELD_SCHEMAS:
            symbol = citizen.get("binds_symbol")
            if isinstance(symbol, str):
                for producer_pin in produced.get(symbol, []):
                    pinned_dependencies.add(producer_pin)
            citation = citizen.get("citation")
            if isinstance(citation, dict) and citation.get("id") in ids:
                dependencies.add(citation["id"])

        elif schema in CLOSURE_MAPPING_SCHEMAS:
            fact_pins = []
            if is_group_mapping(citizen):
                fact_pins.append(citizen.get("closure_fact_type"))
                for row in citizen.get("families") or []:
                    if isinstance(row, dict):
                        fact_pins.append(row.get("member_fact_type"))
            else:
                for mapping_key in ("member_fact_type", "closure_fact_type"):
                    fact_pins.append(citizen.get(mapping_key))
            for fact_pin in fact_pins:
                if not isinstance(fact_pin, dict):
                    continue
                fact_id = fact_pin.get("id")
                if fact_id in ids:
                    dependencies.add(fact_id)
                elif isinstance(fact_id, str):
                    pinned_dependencies.update(bundles_for_fact.get(fact_id, set()))

        elif schema in CITATION_NAME_SCHEMAS:
            fact_key = _exact_pin_key(citizen.get("fact_type"))
            if fact_key is not None:
                pinned_dependencies.update(citation_fact_members.get(fact_key, ()))

        elif schema in INPUT_QUESTION_SCHEMAS | ANSWER_EXPLANATION_SCHEMAS:
            fact_pin = citizen.get("fact_type")
            if isinstance(fact_pin, dict):
                fact_id = fact_pin.get("id")
                if fact_id in ids:
                    dependencies.add(fact_id)
                elif isinstance(fact_id, str):
                    pinned_dependencies.update(bundles_for_fact.get(fact_id, set()))

        elif schema in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
            fam_id = citizen.get("family_id")
            if isinstance(fam_id, str) and fam_id in ids:
                dependencies.add(fam_id)
            fact_pin = citizen.get("fact_type")
            if isinstance(fact_pin, dict):
                fact_id = fact_pin.get("id")
                if fact_id in ids:
                    dependencies.add(fact_id)
                elif isinstance(fact_id, str):
                    pinned_dependencies.update(bundles_for_fact.get(fact_id, set()))

        elif schema == "taxable-interest-composition.v1":
            for constituent in citizen.get("constituents", []):
                if not isinstance(constituent, dict):
                    continue
                family_pin = constituent.get("source_family")
                if isinstance(family_pin, dict) and family_pin.get("id") in ids:
                    dependencies.add(family_pin["id"])

        elif schema in _SOURCE_FAMILY_SCHEMAS:
            for other_pin, other in corpus.items():
                if other.get("schema") in FAMILY_BLOCK_EXPLANATION_SCHEMAS and other.get("family_id") == pin[0]:
                    pinned_dependencies.add(other_pin)
            for entry_fact in citizen.get("entry_started_by", ()):
                pinned_dependencies.update(bundles_for_fact.get(entry_fact, set()))
            fact_type = citizen.get("member_predicate", {}).get("fact_type")
            if isinstance(fact_type, str):
                pinned_dependencies.update(bundles_for_fact.get(fact_type, set()))
                for other_pin, other in corpus.items():
                    if other.get("schema") not in CLOSURE_MAPPING_SCHEMAS:
                        continue
                    if is_group_mapping(other):
                        listed = [
                            (row.get("member_fact_type") or {}).get("id")
                            for row in other.get("families") or []
                            if isinstance(row, dict)
                        ]
                        if fact_type in listed:
                            pinned_dependencies.add(other_pin)
                        continue
                    member_pin = other.get("member_fact_type", {})
                    if isinstance(member_pin, dict) and member_pin.get("id") == fact_type:
                        pinned_dependencies.add(other_pin)

        elif is_attachment(citizen):
            for part in citizen.get("itemizations", []):
                if not isinstance(part, dict):
                    continue
                authority = part.get("authority", {})
                if isinstance(authority, dict) and authority.get("kind") == "composition":
                    composition_pin = authority.get("composition", {})
                    if isinstance(composition_pin, dict) and composition_pin.get("id") in ids:
                        dependencies.add(composition_pin["id"])
                for row_set in part.get("row_sets", []):
                    if not isinstance(row_set, dict):
                        continue
                    rows = row_set.get("rows", {})
                    if not isinstance(rows, dict):
                        continue
                    family_pin = rows.get("source_family", {})
                    if isinstance(family_pin, dict) and family_pin.get("id") in ids:
                        dependencies.add(family_pin["id"])
                    member_pin = rows.get("member_fact_type", {})
                    if isinstance(member_pin, dict) and member_pin.get("id") in ids:
                        dependencies.add(member_pin["id"])
                    if rows.get("op") == "collect_subject_results":
                        publisher_id = rows["publisher"]["id"]
                        if publisher_id in ids:
                            dependencies.add(publisher_id)
                        pinned_dependencies.update(produced.get(row_set["subtotal_symbol"], []))
                for adjustment in part.get("adjustment_rows", []):
                    if not isinstance(adjustment, dict):
                        continue
                    selection = adjustment.get("selection")
                    if isinstance(selection, dict):
                        row_specs = [
                            path.get("rows", {})
                            for path in selection.get("paths", [])
                            if isinstance(path, dict)
                        ]
                    else:
                        row_specs = [adjustment.get("rows", {})]
                    for rows in row_specs:
                        if not isinstance(rows, dict):
                            continue
                        for pin_key in ("source_family", "member_fact_type", "fact_type"):
                            dependency_pin = rows.get(pin_key, {})
                            if isinstance(dependency_pin, dict) and dependency_pin.get("id") in ids:
                                dependencies.add(dependency_pin["id"])
            for answer in citizen.get("completeness", {}).get("required_answers", []):
                if not isinstance(answer, dict):
                    continue
                fact_pin = answer.get("fact_type", {})
                if isinstance(fact_pin, dict) and fact_pin.get("id") in ids:
                    dependencies.add(fact_pin["id"])
            requirement = citizen.get("requirement", {})
            if isinstance(requirement, dict):
                for subtotal in requirement.get("subtotals", []):
                    for producer_pin in produced.get(subtotal, []):
                        pinned_dependencies.add(producer_pin)
                citation_pin = requirement.get("citation", {})
                if isinstance(citation_pin, dict) and citation_pin.get("id") in ids:
                    dependencies.add(citation_pin["id"])
                threshold_pin = requirement.get("threshold_parameter", {})
                if isinstance(threshold_pin, dict) and threshold_pin.get("id") in ids:
                    dependencies.add(threshold_pin["id"])
                for trigger in requirement.get("triggers", []):
                    if not isinstance(trigger, dict):
                        continue
                    for subtotal in trigger.get("subtotals", []):
                        for producer_pin in produced.get(subtotal, []):
                            pinned_dependencies.add(producer_pin)
                    for pin_key in ("citation", "threshold_parameter", "fact_type"):
                        dependency_pin = trigger.get(pin_key, {})
                        if isinstance(dependency_pin, dict) and dependency_pin.get("id") in ids:
                            dependencies.add(dependency_pin["id"])

        elif schema in _BUNDLE_SCHEMAS:
            for fact in citizen.get("fact_types", []):
                if not isinstance(fact, dict):
                    continue
                quantity = fact.get("quantity")
                if isinstance(quantity, dict) and quantity.get("id") in ids:
                    dependencies.add(quantity["id"])
                optional_default = fact.get("optional_default")
                if isinstance(optional_default, dict):
                    parameter = optional_default.get("parameter")
                    if isinstance(parameter, dict) and parameter.get("id") in ids:
                        dependencies.add(parameter["id"])
                if fact.get("id") in gated_fact_types:
                    pinned_dependencies.update(bundles_for_fact.get(ORDINARY_DEFAULTS_POSTURE, set()))

        for dependency in dependencies:
            pinned_dependencies.update(pins_by_id[dependency])

    return edges


def rule_scoped_closure(
    root_rule_ids: set[str],
    corpus: Corpus,
    *,
    package: Mapping[str, Any] | None = None,
) -> set[tuple[str, str]]:
    """BFS rooted at the composed rule(s). Returns the (id, version) closure."""
    return _pinned_closure(root_rule_ids, _pinned_corpus(corpus), package=package)


def _pinned_closure(
    root_rule_ids: set[str],
    corpus: PinnedCorpus,
    *,
    package: Mapping[str, Any] | None,
) -> set[MemberPin]:
    edges = build_pinned_dependency_edges(corpus, package=package)
    queue = [pin for pin in corpus if pin[0] in root_rule_ids]
    visited = set(queue)
    while queue:
        current = queue.pop(0)
        for nxt in edges[current] - visited:
            visited.add(nxt)
            queue.append(nxt)
    return visited


def package_boundary_digest(
    root_rule_ids: set[str],
    corpus: Corpus,
    *,
    package: Mapping[str, Any] | None = None,
) -> str:
    """SHA-256 of the rule-scoped closure: identity plus content fingerprint.

    Hashing citizen bytes (not only id@version) means an in-closure edit
    forces re-authorization even if a caller forgot a version bump. An
    unrelated declaration outside the closure is not hashed.
    """
    pinned = _pinned_corpus(corpus)
    visited = _pinned_closure(root_rule_ids, pinned, package=package)
    payload = [
        {
            "id": pin[0],
            "version": pinned[pin].get("version", ""),
            "fingerprint": _citizen_fingerprint(pinned[pin]),
        }
        for pin in sorted(visited)
    ]
    return canonical_sha256(payload)
