"""Canonical citizen schemas and the shape predicates the engine reads.

Before the pre-1.0 squash (Stage 2A) each rule-artifact, attachment-rule and
artifact-package schema version had a capability row, and code branched on
the version. Each family now has one canonical schema. Where the canonical
schema admits more than one layout, the engine reads the layout from what the
citizen declares, never from a version number.

Pure stdlib module (no package imports), so every derivation module can use
it without import cycles.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

RULE_ARTIFACT_SCHEMA = "rule-artifact.v1"
ATTACHMENT_RULE_SCHEMA = "attachment-rule.v1"
ARTIFACT_PACKAGE_SCHEMA = "artifact-package.v1"


def is_rule(citizen: Mapping[str, Any] | Any) -> bool:
    """A rule artifact."""
    return (
        (type(citizen) is dict or isinstance(citizen, Mapping))
        and citizen.get("schema") == RULE_ARTIFACT_SCHEMA
    )


def is_attachment(citizen: Mapping[str, Any] | Any) -> bool:
    """An attachment rule (interpreted from its declarative itemizations)."""
    return (
        (type(citizen) is dict or isinstance(citizen, Mapping))
        and citizen.get("schema") == ATTACHMENT_RULE_SCHEMA
    )


def is_rule_or_attachment(citizen: Mapping[str, Any] | Any) -> bool:
    return is_rule(citizen) or is_attachment(citizen)


def has_declared_shape(rule: Mapping[str, Any] | Any) -> bool:
    """A rule with a sum ``aggregation`` or a declared path ``selection``.

    The declared selection (the bounded Form 1040 line 2b citizen) has paths
    and a default that read no subject results; a subject-reading selection
    declares ``reads_subject_results`` on its default.
    """
    if not is_rule(rule):
        return False
    if "aggregation" in rule:
        return True
    selection = rule.get("selection")
    if not (type(selection) is dict or isinstance(selection, Mapping)):
        return False
    default = selection.get("default")
    return not (
        (type(default) is dict or isinstance(default, Mapping))
        and "reads_subject_results" in default
    )


def takes_subject_selection(rule: Mapping[str, Any] | Any) -> bool:
    """A rule whose ``selection``, if any, is the subject-reading kind."""
    return is_rule(rule) and not has_declared_shape(rule)


def in_validation_graph(member: Mapping[str, Any] | Any) -> bool:
    """A member whose reach into constrained families is accounted.

    Every attachment, and every rule that declares ``accounts_for``.
    """
    return is_attachment(member) or (is_rule(member) and "accounts_for" in member)


def _parts(attachment: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    parts = attachment.get("itemizations")
    return [
        part for part in parts
        if type(part) is dict or isinstance(part, Mapping)
    ] if isinstance(parts, list) else []


def has_adjustment_rows(attachment: Mapping[str, Any] | Any) -> bool:
    """An attachment whose parts carry adjustment rows and their tie-out subtotals."""
    return is_attachment(attachment) and any("adjustment_rows" in part for part in _parts(attachment))


def has_exclusive_adjustment_selection(attachment: Mapping[str, Any] | Any) -> bool:
    """An attachment with an exclusive-presence selection on an adjustment row."""
    return has_adjustment_rows(attachment) and any(
        (type(row) is dict or isinstance(row, Mapping))
        and (
            (sel := row.get("selection")) is not None
            and (type(sel) is dict or isinstance(sel, Mapping))
        )
        for part in _parts(attachment)
        for row in part.get("adjustment_rows") or []
    )


def eager_adjustment_requires(attachment: Mapping[str, Any] | Any) -> bool:
    """Adjustment and tie-out subtotals gate eligibility up front.

    Not for an attachment with an exclusive selection: its selection paths
    carry no top-level subtotal symbol and must not wait for unselected paths.
    """
    return has_adjustment_rows(attachment) and not has_exclusive_adjustment_selection(attachment)


def has_derived_rows(attachment: Mapping[str, Any] | Any) -> bool:
    """An attachment that may itemize derived subject results as positive rows."""
    return eager_adjustment_requires(attachment)


def has_conditional_parts(attachment: Mapping[str, Any] | Any) -> bool:
    """An attachment whose parts may not apply, or are limited to another line."""
    return is_attachment(attachment) and not has_adjustment_rows(attachment) and any(
        "applies_when" in part
        or (
            (tie_out := part.get("tie_out")) is not None
            and (type(tie_out) is dict or isinstance(tie_out, Mapping))
            and "limited_to" in tie_out
        )
        for part in _parts(attachment)
    )


def is_group_mapping(mapping: Mapping[str, Any] | Any) -> bool:
    """A grouped closure mapping: one yes/no fact admits several listed families."""
    return (
        (type(mapping) is dict or isinstance(mapping, Mapping))
        and isinstance(mapping.get("families"), list)
    )
