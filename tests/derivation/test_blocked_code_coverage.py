"""A disposition code the runner or evaluator can emit is recorded or named as a collapse.

The engine list is read from source the way the P0 census read its static
inventory: constants and the arguments passed into a blocked disposition in
every ``packages/derivation`` and ``packages/tax`` module that calls one of
those sinks, the ``block`` op codes the evaluator raises from rule content,
and the ``selection.refusal`` codes the runner reads from rule content. It is
not a second hand list of the codes. Every code in ``RECORD_CODES`` must be
found by the scan, so a path the scan cannot see fails the test. Every code found is in
``RECORD_CODES`` or in ``DELIBERATE_COLLAPSE``, which names why it collapses
to ``DEPENDENCY_INVALID``. Every recorded code the page can draw has
``BLOCKED_CODE_COPY`` on the product page.
"""

from __future__ import annotations

import ast
import functools
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

# Codes the record keeps that an earlier record schema collapsed to
# DEPENDENCY_INVALID.
KEPT_BLOCK_CODES = frozenset({
    "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES",
    "FAMILY_VALIDATION_BLOCKED",
    "LOOKUP_MISS",
    "EXCLUSIVE_PRESENCE_CONFLICT",
})
from packages.derivation.runner import RECORD_CODES
from packages.tax.loader import COVERED_FLAG_REFUSAL_CODE

REPO = Path(__file__).resolve().parents[2]
ENGINE_DIRS = (REPO / "packages/derivation", REPO / "packages/tax")
# Refusals the runner folds onto its own ledger. Their rows bind the
# association symbol, which no form field binds, so the page does not draw them.
ASSOCIATION = REPO / "packages/tax/identity_association.py"
CONTENT = REPO / "packages/content"
PAGES = (
    REPO / "packages/presentation/pages/citation-walk.v1.html",
    REPO / "tools/presentation_harness/examples/pages/citation-walk.v1.html",
)
DELIBERATE_COLLAPSE = {
    # ADR 0084 Decision 3: the covered-flag row stays DEPENDENCY_INVALID.
    # The token stays in missing and is not a recorded disposition code.
    COVERED_FLAG_REFUSAL_CODE: "ADR 0084 Decision 3",
    # Declared only by rule.schedule1-top-entry v1 and v2, which core v117
    # no longer adopts. Rows that earlier cores record keep DEPENDENCY_INVALID.
    "MULTIPLE_F1099K_OUT_OF_SCOPE": "superseded rule versions only",
}
_SINK_POSITION = {
    "EvalBlocked": 0,
    "_record_blocked": 2,
    "_attachment_block": 1,
    "AssocRefusal": 0,
}
_KEYWORD_SINKS = {
    "record_named_block",
    "_selection_block",
    "PairingBlock",
    "PairingScopedBlocked",
    "SubjectBlocked",
}
_SINKS = frozenset(_SINK_POSITION) | _KEYWORD_SINKS
_COPY_KEYS = ("sentence", "lineHeading", "lineRemedy", "attachmentHeading", "attachmentRemedy")


def _module_constants(tree: ast.AST) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in tree.body if isinstance(tree, ast.Module) else []:
        target = None
        value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        if isinstance(target, str) and isinstance(value, ast.Constant) and isinstance(value.value, str):
            found[target] = value.value
    return found


def _imported(tree: ast.AST, cache: dict[Path, dict[str, str]]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module or not node.module.startswith("packages."):
            continue
        path = REPO.joinpath(*node.module.split(".")).with_suffix(".py")
        if path not in cache:
            if not path.is_file():
                cache[path] = {}
            else:
                cache[path] = _module_constants(ast.parse(path.read_text(encoding="utf-8")))
        for alias in node.names:
            if alias.name in cache[path]:
                aliases[alias.asname or alias.name] = cache[path][alias.name]
    return aliases


def _resolve(node: ast.AST | None, consts: dict[str, set[str]], seen: set[str]) -> set[str]:
    if node is None:
        return set()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.Name):
        if node.id in seen:
            return set()
        return set(consts.get(node.id, set()))
    if isinstance(node, ast.IfExp):
        return _resolve(node.body, consts, seen) | _resolve(node.orelse, consts, seen)
    if isinstance(node, ast.BoolOp):
        found: set[str] = set()
        for value in node.values:
            found |= _resolve(value, consts, seen)
        return found
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "get" and len(node.args) >= 2:
            return _resolve(node.args[1], consts, seen)
        if isinstance(func, ast.Name) and func.id == "str" and node.args:
            return _resolve(node.args[0], consts, seen)
    return set()


def _locals(fn: ast.AST, consts: dict[str, set[str]]) -> dict[str, set[str]]:
    """Every string a name assigned in the function can hold."""
    values: dict[str, list[ast.AST]] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            values.setdefault(node.targets[0].id, []).append(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            values.setdefault(node.target.id, []).append(node.value)
    resolved: dict[str, set[str]] = {}
    for name, exprs in values.items():
        found: set[str] = set()
        for expr in exprs:
            found |= _resolve(expr, {**consts, **resolved}, {name})
        if found:
            resolved[name] = found
    return resolved


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _code_arg(node: ast.Call, name: str) -> ast.AST | None:
    for keyword in node.keywords:
        if keyword.arg == "code":
            return keyword.value
    index = _SINK_POSITION.get(name)
    if index is not None and len(node.args) > index:
        return node.args[index]
    return None


def _covered_flag_token_is_returned(tree: ast.AST) -> bool:
    for node in tree.body if isinstance(tree, ast.Module) else []:
        if not isinstance(node, ast.FunctionDef) or node.name != "covered_flag_block":
            continue
        for child in ast.walk(node):
            if isinstance(child, ast.Return) and isinstance(child.value, ast.Tuple) and child.value.elts:
                first = child.value.elts[0]
                if isinstance(first, ast.Name) and first.id == "token":
                    return True
    return False


@functools.cache
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


@functools.cache
def _source_codes(paths: tuple[Path, ...]) -> frozenset[str]:
    """Codes these modules can place on a blocked disposition."""
    cache: dict[Path, dict[str, str]] = {}
    found: set[str] = set()
    for path in paths:
        tree = _tree(path)
        consts = {name: {value} for name, value in {**_imported(tree, cache), **_module_constants(tree)}.items()}
        returns_token = path.name == "source_authority.py" and _covered_flag_token_is_returned(tree)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                consts = {**consts, **_locals(node, consts)}
            if not isinstance(node, ast.Call):
                continue
            name = _call_name(node)
            if name is None:
                continue
            if returns_token and name == "covered_flag_block" and len(node.args) >= 4:
                found |= _resolve(node.args[3], consts, set())
                continue
            if name not in _SINK_POSITION and name not in _KEYWORD_SINKS:
                continue
            found |= _resolve(_code_arg(node, name), consts, set())
        if path.name == "source_authority.py" and not returns_token:
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef) or node.name != "covered_flag_block":
                    continue
                for child in ast.walk(node):
                    if isinstance(child, ast.Return) and isinstance(child.value, ast.Tuple) and child.value.elts:
                        found |= _resolve(child.value.elts[0], consts, set())
    return frozenset(found)


def _calls_a_sink(path: Path) -> bool:
    # A module whose text names no sink cannot call one; skip parsing it.
    text = path.read_text(encoding="utf-8")
    if not any(name in text for name in _SINKS):
        return False
    return any(isinstance(node, ast.Call) and _call_name(node) in _SINKS for node in ast.walk(_tree(path)))


@functools.cache
def engine_modules() -> tuple[Path, ...]:
    """Every engine module that places a code on a blocked row, except association."""
    found = []
    for directory in ENGINE_DIRS:
        for path in sorted(directory.rglob("*.py")):
            # source_authority.py returns the covered-flag row code itself.
            if path != ASSOCIATION and (_calls_a_sink(path) or path.name == "source_authority.py"):
                found.append(path)
    return tuple(found)


def _selection_refusals(doc: dict[str, Any]) -> Iterator[str]:
    selection = doc.get("selection")
    if isinstance(selection, dict):
        refusal = selection.get("refusal")
        if isinstance(refusal, dict) and isinstance(refusal.get("code"), str):
            yield refusal["code"]


def _block_ops(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        if node.get("op") == "block" and isinstance(node.get("code"), str):
            yield node["code"]
        for value in node.values():
            yield from _block_ops(value)
    elif isinstance(node, list):
        for value in node:
            yield from _block_ops(value)


@functools.cache
def _content() -> tuple[dict[str, Any], ...]:
    docs = []
    for path in sorted(CONTENT.rglob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            docs.append(doc)
    return tuple(docs)


@functools.cache
def content_block_codes(*, drawn_only: bool = False) -> frozenset[str]:
    """Codes rule content raises: ``block`` ops and ``selection.refusal`` codes.

    With ``drawn_only``, only rules whose published symbol a form field binds.
    """
    docs = _content()
    bound = {doc["binds_symbol"] for doc in docs if isinstance(doc.get("binds_symbol"), str)}
    found: set[str] = set()
    for doc in docs:
        if not str(doc.get("schema", "")).startswith("rule-artifact"):
            continue
        if drawn_only and doc.get("publishes") not in bound:
            continue
        found |= set(_block_ops(doc)) | set(_selection_refusals(doc))
    return frozenset(found)


def engine_disposition_codes() -> frozenset[str]:
    """Every code the runner or evaluator can place on a blocked disposition."""
    return _source_codes(engine_modules()) | _source_codes((ASSOCIATION,)) | content_block_codes()


def drawable_codes() -> frozenset[str]:
    """Recorded codes that can reach a form-field line or an attachment on the page."""
    return (_source_codes(engine_modules()) | content_block_codes(drawn_only=True)) & RECORD_CODES


def _copy_block(text: str) -> dict[str, dict[str, str]]:
    body = text.split("const BLOCKED_CODE_COPY = Object.freeze({", 1)[1].split("\n});", 1)[0]
    entries: dict[str, dict[str, str]] = {}
    current: str | None = None
    for line in body.splitlines():
        key = re.match(r"\s{2}([A-Z0-9_]+):\s*\{", line)
        if key:
            current = key.group(1)
            entries[current] = {}
            continue
        field = re.match(r'\s+(sentence|lineHeading|lineRemedy|attachmentHeading|attachmentRemedy):\s+"(.*)",\s*$', line)
        if field and current is not None:
            entries[current][field.group(1)] = field.group(2)
    return entries


def _drawable(entry: dict[str, str]) -> bool:
    line = {"sentence", "lineHeading", "lineRemedy"} <= entry.keys()
    attachment = {"sentence", "attachmentHeading", "attachmentRemedy"} <= entry.keys()
    return line or attachment


def test_emitted_disposition_codes_are_recorded_or_a_named_collapse() -> None:
    assert COVERED_FLAG_REFUSAL_CODE == "BASIS_NOT_REPORTED_ON_COVERED"
    assert set(DELIBERATE_COLLAPSE).isdisjoint(RECORD_CODES)
    emitted = engine_disposition_codes()
    # The scan sees each kept code through the path that raises it: a
    # content block op, an evaluator constant, a runner local and a
    # family-validation call.
    assert KEPT_BLOCK_CODES <= emitted, sorted(KEPT_BLOCK_CODES - emitted)
    missing = sorted(emitted - RECORD_CODES - set(DELIBERATE_COLLAPSE))
    assert missing == []


@pytest.mark.live  # source scan: 1.1 s on a CI verify shard, up to 3x that in quick; runs in verify
def test_every_recorded_code_is_found_by_the_scan() -> None:
    # RECORD_CODES lists codes some path emits. A recorded code the scan
    # does not find is a path the scan cannot see, except the four below.
    # They stay in the record enum so an older record still validates.
    # No current content JSON and no other engine source emits them; the
    # mortgage rules block with DEPENDENCY_ABSENT or DEPENDENCY_INVALID, and
    # a mortgage scope answer against a statement with LAYER_CONFLICT.
    emitted = engine_disposition_codes()
    for code in ("SUPPORTABILITY_NOT_ESTABLISHED", "AGGREGATE_ACCRUED_EXCEEDS_REPORT"):
        assert code in emitted, code
    assert sorted(RECORD_CODES - emitted) == [
        "F1098_SCOPE_CONTRADICTION",
        "MULTIPLE_F1098_OUT_OF_SCOPE",
        "SLI_SCHEDULE1_PART_II_OUT_OF_SCOPE",
        "VALUE_INVALID",
    ]


def test_recorded_codes_the_page_draws_have_copy() -> None:
    product, harness = [_copy_block(path.read_text(encoding="utf-8")) for path in PAGES]
    drawable = drawable_codes()
    assert KEPT_BLOCK_CODES <= drawable, sorted(KEPT_BLOCK_CODES - drawable)
    for code in sorted(drawable):
        assert code in product and _drawable(product[code]), code
    # The harness copy has its own generic text for every other code and
    # the same words for each kept code.
    for code in sorted(KEPT_BLOCK_CODES):
        assert code in harness and _drawable(harness[code]), code
        assert product[code] == harness[code], code
    shared = set(product) & set(harness)
    for code in sorted(shared):
        for key in _COPY_KEYS:
            if key in product[code] or key in harness[code]:
                assert product[code].get(key) == harness[code].get(key), (code, key)


def test_kept_code_copy_is_in_filer_words() -> None:
    product = _copy_block(PAGES[0].read_text(encoding="utf-8"))
    for code in sorted(KEPT_BLOCK_CODES):
        for key, text in product[code].items():
            lowered = text.lower()
            for word in ("dependency", "invalid", "authority", "tax.us.", "rule"):
                assert word not in lowered, (code, key, word)
            assert not re.search(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b", text), (code, key)
