"""The engine reads a citizen's layout from what it declares, never a version.

Each layout the canonical attachment-rule and rule-artifact schemas admit is
present in the core; these checks pin which core citizen has which layout.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from packages.derivation import shapes

CONTENT = Path(__file__).resolve().parents[2] / "packages" / "content" / "tax" / "2025"


def _load(name: str) -> dict[str, Any]:
    body: dict[str, Any] = json.loads((CONTENT / name).read_text("utf-8"))
    return body


def test_attachment_layouts() -> None:
    schedule_1 = _load("rule.attachment.schedule-1.v6.json")
    schedule_a = _load("attachment.schedule-a.v5.json")
    schedule_b = _load("rule.attachment.schedule-b.v7.json")
    schedule_d = _load("attachment.schedule-d.v12.json")
    f8949 = _load("attachment.f8949.v8.json")
    for attachment in (schedule_1, schedule_a, schedule_b, schedule_d, f8949):
        assert shapes.is_attachment(attachment) and not shapes.is_rule(attachment)
        assert shapes.in_validation_graph(attachment)
    assert not shapes.has_adjustment_rows(schedule_1) and not shapes.has_conditional_parts(schedule_1)
    assert shapes.has_conditional_parts(schedule_a) and not shapes.has_adjustment_rows(schedule_a)
    assert shapes.has_exclusive_adjustment_selection(schedule_b)
    assert not shapes.eager_adjustment_requires(schedule_b) and not shapes.has_derived_rows(schedule_b)
    for derived in (schedule_d, f8949):
        assert shapes.has_derived_rows(derived) and shapes.eager_adjustment_requires(derived)
        assert not shapes.has_exclusive_adjustment_selection(derived)


def test_rule_layouts() -> None:
    line2b = _load("rule.form1040-line2b.v8.json")
    aggregate = _load("rule.interest.derived-nominee-subtotal.v1.json")
    accounted = _load("rule.schedule-d-line1b.v4.json")
    assert shapes.has_declared_shape(line2b) and not shapes.takes_subject_selection(line2b)
    assert shapes.has_declared_shape(aggregate)
    assert shapes.in_validation_graph(accounted) and not shapes.in_validation_graph(line2b)
    subject_selection = [
        body for path in sorted(CONTENT.glob("*.json"))
        if isinstance(body := json.loads(path.read_text("utf-8")), dict)
        and shapes.is_rule(body) and "selection" in body and not shapes.has_declared_shape(body)
    ]
    assert subject_selection
    assert all(shapes.takes_subject_selection(rule) for rule in subject_selection)


def test_grouped_and_single_closure_mappings() -> None:
    mappings = [
        json.loads(path.read_text("utf-8")) for path in sorted(CONTENT.glob("closure-mapping.*.json"))
    ]
    grouped = [m for m in mappings if shapes.is_group_mapping(m)]
    single = [m for m in mappings if not shapes.is_group_mapping(m)]
    assert grouped and single
    assert all("family" in m for m in single)


def test_rule_schema_rejects_mixed_layouts() -> None:
    import copy

    import pytest

    from packages.derivation.loader import DerivationSchemas
    from packages.kernel.schema_registry import SchemaValidationError

    schemas = DerivationSchemas()
    aggregate = _load("rule.interest.derived-nominee-subtotal.v1.json")
    accounted = _load("rule.schedule-d-line1b.v4.json")
    schemas.validate_declared(aggregate)
    schemas.validate_declared(accounted)
    subject = {"id": "demo.subject", "version": "v1"}
    mixed = [
        {**copy.deepcopy(aggregate), "subject": subject, "joined": subject,
         "direction": "joined_contains_subject"},
        {**copy.deepcopy(accounted), "subject": subject, "joined": subject},
        {**copy.deepcopy(aggregate), "accounts_for": accounted["accounts_for"]},
    ]
    for rule in mixed:
        with pytest.raises(SchemaValidationError):
            schemas.validate_declared(rule)
