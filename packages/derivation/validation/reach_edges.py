"""One step per citizen kind of inbound reachability: the members each one depends on.

Every step adds to ``member_edges``, the dependency set of one member. A step
that finds a malformed reference records an issue instead of raising.
"""

from __future__ import annotations

from typing import Any, Mapping

from packages.derivation.shapes import has_conditional_parts, has_declared_shape, is_attachment, is_group_mapping, is_rule
from packages.derivation.rule_ast import layered_fact_pins
from packages.derivation.validation.closure import (
    ANSWER_EXPLANATION_SCHEMAS,
    CITATION_NAME_SCHEMAS,
    CLOSURE_MAPPING_SCHEMAS,
    FAMILY_BLOCK_EXPLANATION_SCHEMAS,
    INPUT_QUESTION_SCHEMAS,
)
from packages.derivation.validation.passes_bindings import ORDINARY_DEFAULTS_POSTURE
from packages.derivation.validation.reach_index import ReachIndex
from packages.derivation.validation.selection import (
    selection_activity_fact_pins,
    subject_result_read_symbols,
    v13_selection_declarations,
)
from packages.derivation.validation.walkers import (
    _corpus_key,
    _exact_pin_key,
)


def add_member_edges(
    ix: ReachIndex,
    pin: dict[str, Any],
    citizen: dict[str, Any],
    member_key: tuple[str, str],
    member_edges: set[str],
) -> None:
    """Add the edges one resolved member contributes, by its schema."""
    # The immutable role canon is authority for every package pin.  It
    # is therefore an inbound dependency of every other member, not a
    # decorative co-located document.
    if citizen["schema"] != "role-canon.v1":
        member_edges.update(ix.role_canons)
    schema = citizen["schema"]
    if is_rule(citizen):
        _rule_expression_edges(ix, pin, citizen, member_edges)
        _rule_link_edges(ix, pin, citizen, member_edges)
        _rule_declared_shape_edges(ix, pin, citizen, member_edges)
        _rule_v13_selection_edges(ix, pin, citizen, member_edges)
    elif schema == "form-field.v1":
        _form_field_edges(ix, pin, citizen, member_edges)
    elif schema in CLOSURE_MAPPING_SCHEMAS:
        _closure_mapping_edges(ix, pin, citizen, member_edges)
    elif schema in CITATION_NAME_SCHEMAS:
        citation_fact_key = _exact_pin_key(citizen.get("fact_type"))
        if citation_fact_key is not None:
            ix.citation_edges[member_key] = ix.citation_fact_members.get(citation_fact_key, set())
    elif schema in INPUT_QUESTION_SCHEMAS | ANSWER_EXPLANATION_SCHEMAS:
        _question_edges(ix, pin, citizen, member_edges)
    elif schema in FAMILY_BLOCK_EXPLANATION_SCHEMAS:
        _family_block_edges(ix, pin, citizen, member_edges)
    elif schema == "taxable-interest-composition.v1":
        _composition_edges(ix, pin, citizen, member_edges)
    elif schema == "source-family.v1":
        _source_family_edges(ix, pin, citizen, member_edges)
    elif is_attachment(citizen):
        _attachment_edges(ix, pin, citizen, member_edges)
    elif schema == "bundle.v1":
        _bundle_edges(ix, pin, citizen, member_edges)


def _rule_expression_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A rule's refs, bound sources, source sets, parameters, composition and citations."""
    from packages.derivation.package_validation import MemberIssue

    issues = ix.issues
    produced = ix.produced
    resolved = ix.resolved
    member_ids = ix.member_ids
    citation_keys = ix.citation_keys
    bundles_for_fact = ix.bundles_for_fact
    binding_fact_types = ix.binding_fact_types

    parsed = ix.parsed_rules[_corpus_key(pin["id"], pin["version"])]
    gated_symbols = {
        b["symbol"] for b in ix.package.get("input_bindings", [])
        if "posture_scope" in b
    }
    declared_refs = set(parsed.requires) | parsed.referenced_symbols
    for req in declared_refs:
        for p_id in produced.get(req, []):
            member_edges.add(p_id)
        member_edges.update(bundles_for_fact.get(binding_fact_types.get(req, ""), set()))
        if req in gated_symbols:
            member_edges.update(bundles_for_fact.get(ORDINARY_DEFAULTS_POSTURE, set()))
    # Collecting another rule's rows depends on that rule, as a ref does.
    for name in parsed.facts.categorical_collect_names:
        member_edges.update(p_id for p_id in produced.get(name, []) if p_id != pin["id"])
    for bound_name in parsed.facts.bound_source_names:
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
    for source_set in parsed.facts.collect_source_sets:
        for p2, c2 in resolved:
            if c2["schema"] == "source-family.v1" and c2["id"] == source_set:
                member_edges.add(p2["id"])
    for pid in parsed.facts.parameter_and_table_ids:
        if pid in member_ids:
            member_edges.add(pid)
    # A layered block pins its node, fact-type children and posture exactly;
    # they need no input binding to be dependencies.
    if parsed.layered is not None:
        for layered_pin in layered_fact_pins(parsed.layered):
            declaring_keys = ix.citation_fact_members.get((layered_pin.id, layered_pin.version), set())
            member_edges.update(key[0] for key in declaring_keys)
    comp = citizen.get("composition")
    if comp and comp["id"] in member_ids:
        member_edges.add(comp["id"])
    for citation in citizen.get("citations", []):
        if _corpus_key(citation["id"], citation["version"]) in citation_keys:
            member_edges.add(citation["id"])


def _rule_link_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A rule's link_coverage, link_count, shared_key_count and require_paired reads."""
    m_id = pin["id"]
    produced = ix.produced
    resolved = ix.resolved
    member_ids = ix.member_ids
    bundles_for_fact = ix.bundles_for_fact

    parsed = ix.parsed_rules[_corpus_key(pin["id"], pin["version"])]
    # link_coverage names a predecessor by publishes, not by ref.
    # The edge is what makes that rule a predecessor. The link
    # fact type and the empty parameter are reached the same way.
    for cov_node in parsed.value_facts.link_coverage_nodes:
        for producer_id in produced.get(cov_node.reductions, []):
            if producer_id != m_id:
                member_edges.add(producer_id)
        for fact_pin, fact in resolved:
            if fact.get("schema") == "fact-type.v1" and fact.get("id") == cov_node.links:
                member_edges.add(fact_pin["id"])
        member_edges.update(bundles_for_fact.get(cov_node.links, set()))
        if cov_node.empty_parameter.id in member_ids:
            member_edges.add(cov_node.empty_parameter.id)
    for count_node in parsed.value_facts.link_count_nodes:
        for fact_pin, fact in resolved:
            if fact.get("schema") == "fact-type.v1" and fact.get("id") == count_node.links:
                member_edges.add(fact_pin["id"])
        member_edges.update(bundles_for_fact.get(count_node.links, set()))
    # ADR 0077 Part 1: the counted fact type is reached the same way a
    # link_count's links fact type is.
    for shared_node in parsed.value_facts.shared_key_count_nodes:
        for fact_pin, fact in resolved:
            if fact.get("schema") == "fact-type.v1" and fact.get("id") == shared_node.fact_type:
                member_edges.add(fact_pin["id"])
        member_edges.update(bundles_for_fact.get(shared_node.fact_type, set()))
    for paired_node in parsed.facts.require_paired_nodes:
        for fact_name in (paired_node.withholding, *paired_node.income):
            if not fact_name:
                continue
            for fact_pin, fact in resolved:
                if fact.get("schema") == "fact-type.v1" and fact.get("id") == fact_name:
                    member_edges.add(fact_pin["id"])
            member_edges.update(bundles_for_fact.get(fact_name, set()))


def _rule_declared_shape_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """The exact dependency pins a declared-shape rule carries outside its expressions."""
    resolved_by_key = ix.resolved_by_key
    bundles_for_fact = ix.bundles_for_fact
    fact_pin: Any

    # v9 declarations carry exact dependency pins outside the
    # ordinary expression tree. Keep the closed-package graph in
    # lockstep with the authorization-closure graph: the selected
    # source family/fact surface and the aggregate's exact
    # producer must all be reachable from the line-2b entrypoint.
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


def _rule_v13_selection_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """The publishers and sources a v13 selection reads."""
    produced = ix.produced
    resolved_by_key = ix.resolved_by_key
    bundles_for_fact = ix.bundles_for_fact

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


def _form_field_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A form field depends on its bound symbol's publishers and its citation."""
    produced = ix.produced
    member_ids = ix.member_ids

    symbol = citizen["binds_symbol"]
    for p_id in produced.get(symbol, []):
        member_edges.add(p_id)
    cit = citizen.get("citation")
    if cit and cit["id"] in member_ids:
        member_edges.add(cit["id"])


def _closure_mapping_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A closure mapping depends on its fact types."""
    member_ids = ix.member_ids
    bundles_for_fact = ix.bundles_for_fact

    closure_pins: list[Any] = []
    if is_group_mapping(citizen):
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
        elif ft_pin:
            member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))


def _question_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """An input question or answer explanation depends on its fact type."""
    member_ids = ix.member_ids
    bundles_for_fact = ix.bundles_for_fact

    ft_pin = citizen.get("fact_type")
    if ft_pin and ft_pin["id"] in member_ids:
        member_edges.add(ft_pin["id"])
    elif ft_pin:
        member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))


def _family_block_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A family block explanation depends on its family and fact type."""
    member_ids = ix.member_ids
    bundles_for_fact = ix.bundles_for_fact

    if citizen["family_id"] in member_ids:
        member_edges.add(citizen["family_id"])
    ft_pin = citizen.get("fact_type")
    if ft_pin and ft_pin["id"] in member_ids:
        member_edges.add(ft_pin["id"])
    elif ft_pin:
        member_edges.update(bundles_for_fact.get(ft_pin["id"], set()))


def _composition_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A taxable-interest composition depends on its constituent families."""
    member_ids = ix.member_ids

    for c in citizen.get("constituents", []):
        sf_id = c["source_family"]["id"]
        if sf_id in member_ids:
            member_edges.add(sf_id)


def _source_family_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A source family depends on its bundles, closure mappings and block explanations.

    Its bundles hold the member fact and the facts that start an entry.
    """
    member_ids = ix.member_ids
    bundle_fact_type_ids = ix.bundle_fact_type_ids
    closure_ids_by_fact_type = ix.closure_ids_by_fact_type
    fbe_ids_by_family = ix.fbe_ids_by_family

    ft_id = citizen["member_predicate"]["fact_type"]
    entry_facts = {ft_id, *citizen.get("entry_started_by", ())}
    for p_id in member_ids:
        if not entry_facts.isdisjoint(bundle_fact_type_ids.get(p_id, ())):
            member_edges.add(p_id)
    # ALSO depend on source-closure-mapping for this family
    for closure_id in closure_ids_by_fact_type.get(ft_id, ()):
        member_edges.add(closure_id)
    member_edges.update(fbe_ids_by_family.get(citizen["id"], ()))


def _attachment_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """An attachment depends on its authorities, row sources, answers and requirement pins."""
    produced = ix.produced
    member_ids = ix.member_ids
    fact_pin: Any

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
        if has_conditional_parts(citizen):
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


def _bundle_edges(ix: ReachIndex, pin: dict[str, Any], citizen: dict[str, Any], member_edges: set[str]) -> None:
    """A bundle depends on the quantities and default parameters its fact types name."""
    member_ids = ix.member_ids

    for ft in citizen.get("fact_types", []):
        if "quantity" in ft:
            q_id = ft["quantity"]["id"]
            if q_id in member_ids:
                member_edges.add(q_id)
        optional_default = ft.get("optional_default")
        if isinstance(optional_default, dict):
            parameter = optional_default.get("parameter")
            if isinstance(parameter, dict) and parameter.get("id") in member_ids:
                member_edges.add(parameter["id"])
