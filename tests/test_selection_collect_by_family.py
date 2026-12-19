"""Family-collect selection: the v86 switch, own-family vs foreign collect, v16 vs v15."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, cast

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import MemberIssue
from packages.derivation.validation.selection import _v13_selection_issues

REPO = Path(__file__).resolve().parents[1]
CONTENT = REPO / "packages/content/tax/2025"
CORE = "tax.us.2025.package.core-calculations"
P = "tax.us.2025."
FAMILY = P + "f1099b.b4"
INT_MEMBER = P + "f1099int.box4-withholding"
INT_FAMILY = P + "f1099int.b4"
SUBTOTAL = P + "rule.f1099b-b4-withholding-subtotal"
FOREIGN = P + "rule.skc-t1-foreign-collect"


def _load(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((CONTENT / name).read_text(encoding="utf-8")))


def _resolved(*bodies: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [({"id": body["id"], "version": body["version"]}, body) for body in bodies]


def _surface(*extra: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return _resolved(
        _load("family.f1099b-b4.json"),
        _load("f1099b-box4.bundle.json"),
        _load("family.f1099int-b4.json"),
        _load("f1099int-box4.bundle.json"),
        *extra,
    )


def _issues(version: str, *extra: dict[str, Any]) -> list[MemberIssue]:
    return _v13_selection_issues({"id": CORE, "version": version}, _surface(*extra))


def _dep_invalid(issues: list[MemberIssue], member_id: str) -> list[MemberIssue]:
    return [item for item in issues if item.member_id == member_id and item.code == "RULE_SELECTION_DEPENDENCIES_INVALID"]


def _foreign(*, requires: list[str]) -> dict[str, Any]:
    body = copy.deepcopy(_load("rule.f1099b-b4-withholding-subtotal.v2.json"))
    body["id"] = FOREIGN
    path = body["selection"]["paths"][0]
    path["value"]["args"][0]["name"] = INT_MEMBER
    path["value"]["args"][0]["source_set"] = INT_FAMILY
    path["requires"] = list(requires)
    path["pins"] = [
        {"id": name, "origin": "assertion", "role": "input", "version": "v1"} for name in requires
    ]
    return body


def test_v86_own_family_collect_needs_no_requires() -> None:
    v2 = _load("rule.f1099b-b4-withholding-subtotal.v2.json")
    assert v2["selection"]["paths"][0]["requires"] == []
    assert _dep_invalid(_issues("v86", v2), SUBTOTAL) == []


def test_v86_foreign_collect_still_must_be_listed() -> None:
    missing = _foreign(requires=[])
    listed = _foreign(requires=[INT_MEMBER])
    assert _dep_invalid(_issues("v86", missing), FOREIGN)
    assert _dep_invalid(_issues("v86", listed), FOREIGN) == []


def test_v86_own_family_categorical_read_is_not_exempt() -> None:
    # ADR 0085 exempts the member collect only; a categorical read of the
    # activity family is still a dependency.
    body = copy.deepcopy(_load("rule.f1099b-b4-withholding-subtotal.v2.json"))
    node = body["selection"]["paths"][0]["value"]["args"][0]
    node["op"] = "collect_categorical_all_equal"
    node["value"] = "yes"
    assert _dep_invalid(_issues("v86", body), SUBTOTAL)


def test_one_path_rule_validates_on_the_current_schema() -> None:
    """The current rule-artifact schema accepts a one-path selection.

    The rejection of a one-path rule belonged to rule-artifact.v15, which the
    squash removed. The published schema is rule-artifact.v1.
    """
    schemas = DerivationSchemas()
    rule = _load("rule.f1099b-b4-withholding-subtotal.v2.json")
    assert len(rule["selection"]["paths"]) == 1
    assert rule["schema"] == "rule-artifact.v1"
    assert schemas.validate_declared(rule) == "rule-artifact.v1"
