"""Selectable line explanations on the current core are not generic sentences.

Core v78 replaced the v77 generic sentences (``STOCK``) wherever the bound rule
can select them. On the current core (v1) every form field keeps that, and none
of those sentences uses the app's own words (``JARGON``). The v77-to-v78 comparison (banned words,
two-sentence limit and double negatives on replaced text) compared two removed
cores and is retired (docs/archive/stage-2a3-retired/core-b.md).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from tests import core_v1

CONTENT = Path(__file__).resolve().parents[1] / "packages" / "content" / "tax" / "2025"
DISPOSITIONS = (
    "published_value",
    "computed_zero",
    "closure_backed_zero",
    "blocked",
    "guard_inapplicable",
)
# The v77 generic sentences.
STOCK = frozenset({
    "blocked",
    "guard false",
    "closure zero",
    "computed zero",
    "Blocked.",
    "Inapplicable.",
    "Computed zero.",
    "Closure-backed zero.",
    "Not used.",
    "Not evaluated.",
    "This field does not publish a value.",
    "Current derived finding publishes this line.",
    "A current derived finding publishes this line.",
    "A current derived finding publishes this nonzero amount.",
    "A current derived finding publishes a numeric zero.",
    "No published value exists because required state is absent.",
    "No value exists because the declared rule guard is false.",
    "No value exists because the rule guard is false.",
    "A current derived finding publishes a computed zero.",
    "A current derived finding publishes a computed zero under complete authority.",
    "A current derived finding publishes a computed zero from present inputs that net to zero.",
    "A current derived finding publishes zero because the supporting source family is attested closed-empty under complete authority.",
    "A current derived finding publishes a zero from closure-backed inputs with no recorded members.",
    "A current derived finding publishes zero through honest closed-empty or zero-credit authority on the direct-election path.",
    "No value is published because a completeness or guard condition is not satisfied.",
    "No value is published because a scope, election, threshold, or creditability component is not satisfied for the bounded class.",
})
ROUTE_ONLY = re.compile(r"^No line \S+ value exists for this route\.?$")
BARE_PUBLISHED = re.compile(r"^published .+$", re.IGNORECASE)
BARE_PUBLISHED_KEEP = re.compile(r"because|equals|always|zero|closed", re.IGNORECASE)
# Words about how the app works. A line that can be shown says what is on the return instead.
JARGON = re.compile(
    r"\bhonest\b|source.(?:family|set)|closed-empty|\bclosure|\bpublish|\bdisposition|\bguard\b|\battested\b|\blineage"
    r"|derived finding|input it needs|\bbounded\b|\bproducer|\bcomputed zero|\bhorizon|\binapplicable\b|\bgates?\b", re.IGNORECASE)


def _load(name: str) -> dict[str, Any]:
    body = json.loads((CONTENT / name).read_text(encoding="utf-8"))
    assert isinstance(body, dict)
    return body


def _index() -> dict[tuple[str, str], dict[str, Any]]:
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(body, dict) and isinstance(body.get("id"), str) and isinstance(body.get("version"), str):
            found[(body["id"], body["version"])] = body
    return found


def _classify(text: str, shared: int) -> str:
    stripped = text.strip()
    if stripped in STOCK or shared > 1:
        return "generic"
    if BARE_PUBLISHED.match(stripped) and not BARE_PUBLISHED_KEEP.search(stripped):
        return "generic"
    if ROUTE_ONLY.match(stripped):
        return "generic"
    return "specific"


def _producers(package: dict[str, Any], index: dict[tuple[str, str], dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Every rule that can give a symbol its value."""
    found: dict[str, list[dict[str, Any]]] = {}
    for member in package["members"]:
        body = index[(member["id"], member["version"])]
        if isinstance(body.get("publishes"), str) and str(body.get("schema", "")).startswith("rule-artifact"):
            found.setdefault(body["publishes"], []).append(body)
    return found


def _when_false(node: object) -> bool:
    """True when some return can make this guard false without blocking.

    ``require_closed`` and ``conditional_dependency_set`` are true or blocked,
    never false. ``any`` is false only when every argument can be false,
    because a blocked argument raises before a later false one is read.
    """
    if node is True or node is None:
        return False
    if node is False:
        return True
    if not isinstance(node, dict):
        return False
    op = node.get("op")
    if op in {"require_closed", "conditional_dependency_set"}:
        return False
    if op == "all":
        return any(_when_false(arg) for arg in node.get("args") or [])
    if op == "any":
        args = node.get("args") or []
        return bool(args) and all(_when_false(arg) for arg in args)
    if op == "choose":
        return _when_false(node.get("then")) or _when_false(node.get("else"))
    if op in {"compare", "categorical_compare", "not"}:
        return True
    return False


def _numeric(node: object) -> bool:
    if isinstance(node, bool) or node is None:
        return False
    if isinstance(node, (int, float)):
        return True
    if isinstance(node, dict):
        return node.get("op") not in {"block", "false"}
    return False


def _publishing(rule: dict[str, Any]) -> list[dict[str, Any]]:
    if "selection" not in rule:
        return [rule] if _numeric(rule.get("value")) else []
    paths = list(rule["selection"].get("paths") or [])
    default = rule["selection"].get("default")
    if isinstance(default, dict):
        paths.append(default)
    return [path for path in paths if _numeric(path.get("value"))]


def _closure_blocked(rule: dict[str, Any], rules: dict[str, dict[str, Any]], seen: frozenset[str] = frozenset()) -> bool:
    """A zero cannot be closure-backed when some leaf is always a real answer.

    A categorical or filing-status pin is such a leaf. A pin that is another
    rule's result is walked, and one always-real leaf anywhere in that walk
    is enough.
    """
    rule_id = str(rule.get("id"))
    if rule_id in seen:
        return False
    nodes = _publishing(rule)
    if not nodes:
        return True

    def node_blocked(node: dict[str, Any]) -> bool:
        pins = rule.get("pins") or [] if node is rule else node.get("pins") or []
        for pin in pins:
            if pin.get("role") not in {"input", "choice"}:
                continue
            pin_id = pin.get("id")
            if pin_id not in rules:
                return True
            child = rules.get(pin_id)
            if child is not None and _closure_blocked(child, rules, seen | {rule_id}):
                return True
        return False

    if "selection" in rule:
        return all(node_blocked(node) for node in nodes)
    return node_blocked(rule)


def _selects(rule: dict[str, Any], code: str, rules: dict[str, dict[str, Any]]) -> bool:
    if code == "guard_inapplicable":
        return _when_false(rule.get("when"))
    if code == "blocked":
        return True
    if not _publishing(rule):
        return False
    if code == "published_value":
        return rule.get("value") not in (0, 0.0)
    if code == "computed_zero":
        return True
    if code == "closure_backed_zero":
        return not _closure_blocked(rule, rules)
    return False


def test_selectable_explains_are_not_generic_sentences() -> None:
    index = _index()
    package = core_v1.load_content(core_v1.PACKAGE.name)
    producers = _producers(package, index)
    rules = {symbol: found[-1] for symbol, found in producers.items()}
    failures: list[str] = []
    for member in package["members"]:
        if member["role"] != "form-field":
            continue
        field = index[(member["id"], member["version"])]
        for code in DISPOSITIONS:
            text = field["dispositions"][code]["explain"]
            if not any(_selects(rule, code, rules) for rule in producers[field["binds_symbol"]]):
                continue
            if _classify(text, 1) == "generic" or JARGON.search(text):
                failures.append(f"{member['id']} {code}: {text}")
    assert failures == []
