"""Pass 2 of package validation: per-member checks and explanation members."""

from __future__ import annotations

from typing import Any

from packages.derivation.shapes import has_derived_rows, is_attachment, is_group_mapping, is_rule
from packages.derivation.validation.closure import (
    ANSWER_EXPLANATION_SCHEMAS,
    CITATION_NAME_SCHEMAS,
    CLOSURE_MAPPING_SCHEMAS,
    FAMILY_BLOCK_EXPLANATION_SCHEMAS,
    INPUT_QUESTION_SCHEMAS,
    _LINE_1A_8A_NON_CONFUSION_IDS,
    _NON_INPUT_SCHEMAS,
    _SCOPE_KEYS,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import _rule_expression_nodes
from packages.derivation.validation.walkers import (
    _corpus_key,
    _exact_pin_key,
    _iter_bound_source_names,
    _iter_collect_source_sets,
    _iter_parameter_and_table_refs,
    _iter_ref_names,
    _iter_require_closed_source_sets,
)


def check_members(ctx: ValidationContext) -> None:
    """Pass 2: each member's role, schema admission, scope, closure, mapping and citation."""
    from packages.derivation.package_validation import MemberIssue

    corpus = ctx.corpus
    package_scope = ctx.package_scope
    admitted = ctx.admitted
    has_admitted = ctx.has_admitted
    issues = ctx.issues
    resolved = ctx.resolved
    member_ids = ctx.member_ids
    citation_keys = ctx.citation_keys
    fact_surface = ctx.fact_surface
    produced = ctx.produced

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

        if is_rule(citizen):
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
        elif citizen["schema"] in {"parameter-declaration.v1", "quantity-vocabulary.v1", "role-canon.v1"}:
            if pin_role != "parameter":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"parameter declared as role {pin_role!r}"))
        elif citizen["schema"] == "form-field.v1":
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
        elif citizen["schema"] == "fact-type.v1":
            if pin_role != "fact-type":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"fact-type declared as role {pin_role!r}"))
        elif citizen["schema"] == "bundle.v1":
            if pin_role != "fact-type-bundle":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"bundle declared as role {pin_role!r}"))
        elif citizen["schema"] == "operation-semantics.v1":
            if pin_role != "operation-semantics":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"operation-semantics declared as role {pin_role!r}"))
        elif citizen["schema"] == "dividend-universe.v1":
            if pin_role != "dividend-universe":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"dividend-universe declared as role {pin_role!r}"))
        elif citizen["schema"] == "checked-conclusion-binding.v1":
            if pin_role != "checked-conclusion-binding":
                issues.append(MemberIssue(pin["id"], pin["version"], "ROLE_MISMATCH",
                                           f"checked-conclusion-binding declared as role {pin_role!r}"))
        elif is_attachment(citizen):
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

        if is_rule(citizen):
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
            if is_group_mapping(citizen):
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
        if citizen["schema"] == "form-field.v1":
            cit_pin = citizen.get("citation")
            if cit_pin and _corpus_key(cit_pin["id"], cit_pin["version"]) not in citation_keys:
                issues.append(MemberIssue(pin["id"], pin["version"], "CITATION_ABSENT",
                                          f"form-field citation {(cit_pin['id'], cit_pin['version'])} is not an exact citation package member"))


def check_explanation_members(ctx: ValidationContext) -> None:
    """Pass 2b, first half: family-block and answer explanations, and citation names."""
    from packages.derivation.package_validation import MemberIssue

    resolved = ctx.resolved
    issues = ctx.issues
    fact_surface = ctx.fact_surface
    fact_types_by_key = ctx.fact_types_by_key

    fam_members = {
        c["id"]: c for _, c in resolved if c["schema"] == "source-family.v1"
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
                or not has_derived_rows(sale_attachment)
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

    ctx.citation_names = citation_names
