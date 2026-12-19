"""Passes 3 to 6 of package validation: input bindings, form fields and quantities."""

from __future__ import annotations

from packages.derivation.shapes import is_rule
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.selection import _reader_role_issues, _v13_selection_issues
from packages.derivation.validation.walkers import (
    _basis_issues,
    _corpus_key,
    _link_coverage_issues,
    _require_paired_issues,
    _shared_key_count_issues,
    _subject_relationship_issues,
)


def check_input_bindings(ctx: ValidationContext) -> None:
    """Pass 3: input bindings against the fact surface, plus the relation checks."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    package_id = ctx.package_id
    issues = ctx.issues
    resolved = ctx.resolved
    fact_surface = ctx.fact_surface
    fact_types_by_key = ctx.fact_types_by_key
    fact_defaults = ctx.fact_defaults
    parameter_keys = ctx.parameter_keys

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

    parsed_rules = ctx.parsed_rules
    issues.extend(_link_coverage_issues(
        package, resolved, fact_surface, parameter_keys, package_id,
        parsed_rules=parsed_rules,
    ))
    issues.extend(_subject_relationship_issues(resolved, fact_types_by_key, parsed_rules=parsed_rules))
    issues.extend(_shared_key_count_issues(resolved, fact_types_by_key, parsed_rules=parsed_rules))
    issues.extend(_require_paired_issues(resolved, fact_types_by_key, parsed_rules=parsed_rules))
    issues.extend(_basis_issues(resolved, parsed_rules=parsed_rules))
    issues.extend(_v13_selection_issues(package, resolved, parsed_rules=parsed_rules))
    issues.extend(_reader_role_issues(package, resolved, parsed_rules=parsed_rules))

    ctx.input_symbols = input_symbols


def check_form_field_closure(ctx: ValidationContext) -> None:
    """Pass 4: a form field's bound symbol is produced or bound, by one producer."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    resolved = ctx.resolved
    member_ids = ctx.member_ids
    produced = ctx.produced
    input_symbols = ctx.input_symbols

    # 4. Form-field binds symbol closure
    for pin, citizen in resolved:
        if citizen["schema"] == "form-field.v1":
            symbol = citizen["binds_symbol"]
            if symbol not in produced and symbol not in input_symbols:
                issues.append(MemberIssue(pin["id"], pin["version"], "FORM_FIELD_BINDING_MISSING",
                                          f"form-field binds_symbol {symbol!r} is not produced or bound in package"))
            elif symbol in produced and len(produced[symbol]) > 1:
                conflict = next((c for c in package.get("conflict_semantics", []) if c["symbol"] == symbol), None)
                if conflict is None or "selected_producer" not in conflict or conflict["selected_producer"]["id"] not in member_ids:
                    issues.append(MemberIssue(pin["id"], pin["version"], "FORM_FIELD_PRODUCER_CONFLICT",
                                              f"multiple producers for form-field symbol {symbol!r} without conflict selection"))


def check_quantities(ctx: ValidationContext) -> None:
    """Pass 5: quantity vocabularies named by fact types are members and name the quantity."""
    from packages.derivation.package_validation import MemberIssue

    issues = ctx.issues
    resolved = ctx.resolved
    member_ids = ctx.member_ids
    fact_quantities = ctx.fact_quantities

    # 5. Quantity validations (ADR-0028 decision 7)
    quantity_vocabularies = {}
    for pin, citizen in resolved:
        if citizen["schema"] in {
            "quantity-vocabulary.v1",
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


def check_same_quantity_aggregation(ctx: ValidationContext) -> None:
    """Pass 6: a rule summing inputs of one quantity must be a declared composition."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    issues = ctx.issues
    resolved = ctx.resolved

    # Helper to resolve input quantity
    source_families: dict[str, str] = {}
    for pin, citizen in resolved:
        if citizen["schema"] == "source-family.v1":
            source_families[citizen["authorizes_subtotal"]] = citizen["member_predicate"]["fact_type"]

    def get_input_quantity(symbol: str) -> str | None:
        ft_id = source_families.get(symbol, symbol)
        ft_citizen = None
        for pin, citizen in resolved:
            if citizen["schema"] == "bundle.v1":
                for ft in citizen.get("fact_types", []):
                    if ft["id"] == ft_id:
                        ft_citizen = ft
                        break
            elif citizen["schema"] == "fact-type.v1" and citizen["id"] == ft_id:
                ft_citizen = citizen
                break

        if ft_citizen is not None:
            if ft_citizen.get("schema") == "fact-type.v1" and ft_citizen.get("source_amount") is True:
                if "quantity" not in ft_citizen:
                    issues.append(MemberIssue(ft_id, "", "QUANTITY_TAG_MISSING",
                                              f"source amount fact type {ft_id} is missing quantity tag"))
                    return None
                return str(ft_citizen["quantity"]["id"])
        return None

    # 6. Force-declare same-quantity source aggregation (ADR-0028 decision 8)
    for pin, citizen in resolved:
        if is_rule(citizen):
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
