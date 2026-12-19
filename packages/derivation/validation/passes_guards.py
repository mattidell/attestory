"""Passes 9 and 10 of package validation: the universe guard and the answer encoding guard."""

from __future__ import annotations

from typing import Any

from packages.derivation.shapes import is_attachment, is_rule
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import _rule_expression_nodes
from packages.derivation.validation.walkers import (
    _corpus_key,
    _iter_bound_source_names,
    _iter_collect_exprs,
    _iter_ref_names,
)


def check_universe_guard(ctx: ValidationContext) -> None:
    """Pass 9: no rule consumes recorded-non-composable content, and no graph mixes box generations."""
    from packages.derivation.package_validation import MemberIssue

    package = ctx.package
    package_id = ctx.package_id
    issues = ctx.issues
    resolved = ctx.resolved

    # 9. Universe guard (ADR-0035): no rule may consume recorded-non-composable
    # content named by a dividend-universe citizen.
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
        if citizen["schema"] == "fact-type.v1":
            if (
                citizen.get("id") == "tax.us.2025.f1099div.recorded-boxes"
                and citizen.get("version") == "v1"
            ):
                historical_recorded_boxes_v1 = True
            if citizen.get("id") == "tax.us.2025.f1099div.box2a-capital-gain-distribution":
                successor_box2a_member = True
                composable_box2a_members.add(citizen["id"])
        if is_rule(citizen):
            if (
                citizen.get("id") == "tax.us.2025.rule.form1040-line2a"
                and citizen.get("version") == "v1"
            ):
                historical_line2a_v1 = True
        if citizen["schema"] == "bundle.v1":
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
        if not is_rule(citizen):
            continue
        collect_names: set[str] = set()
        for expression in _rule_expression_nodes(citizen):
            for collect in _iter_collect_exprs(expression):
                name = collect.get("name")
                if isinstance(name, str):
                    collect_names.add(name)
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


def check_attachment_answer_encoding(ctx: ValidationContext) -> None:
    """Pass 10: attachment answers are categorical, and trigger pins resolve."""
    from packages.derivation.package_validation import MemberIssue

    package_id = ctx.package_id
    issues = ctx.issues
    resolved = ctx.resolved
    citation_keys = ctx.citation_keys
    parameter_keys = ctx.parameter_keys
    fact_types_by_key = ctx.fact_types_by_key
    fact_pin: Any

    # 10. Attachment answer encoding guard (ADR-0036 production condition 2).
    # Completeness is presence-semantics only because every answer value is
    # truthy: the categorical all-truthy string domain pin is load-bearing, so
    # a boolean or otherwise falsy-encodable Part III answer fact type on an
    # attachment is rejected at admission.
    for pin, citizen in resolved:
        if not is_attachment(citizen):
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
