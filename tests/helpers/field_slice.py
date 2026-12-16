"""Project selected return fields with their compiled producers on both runners."""

from __future__ import annotations

from functools import cache
from typing import Any

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.helpers.view_model import build_view_model
from tools.package_successor import load_corpus


@cache
def _fields(prefixes: tuple[str, ...]) -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    # The package graph includes selection paths and conditional references
    # beyond a rule's top-level requires. Keep the question declarations too.
    members = {(m["id"], m["version"]): m for m in validation.resolved_members}
    fields = {m["id"] for m in members.values()
              if m["schema"] == "form-field.v1" and m["id"].startswith(prefixes)}
    assert fields
    pins = rule_scoped_closure(fields, members, package=package)
    return slice_from_validation(
        package, validation,
        keep=lambda member: (
            (member["id"], member["version"]) in pins
            or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
        ),
    )


def field_model(
    acts: list[dict[str, Any]], run_id: str, *prefixes: str, subject_id: str,
) -> dict[str, Any]:
    result = run_slice(_fields(prefixes), tuple(acts), run_id, subject_id=subject_id)
    assert result.forward.stop_reason == "saturated"
    return build_view_model(result)
