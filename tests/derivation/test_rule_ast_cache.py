"""Each pinned citizen is parsed once per process, keyed by its content."""

from __future__ import annotations

import copy
import gc
import json
from collections import OrderedDict
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any, Iterator

import pytest

from packages.derivation import authorization_closure, marshal
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.rule_ast import (
    ParsedAttachmentRule,
    ParsedRuleArtifact,
    RuleAstError,
    cached_citizen,
    clear_parse_cache,
    parse_cache_info,
    parse_citizen,
    parsed_citizen,
    parsed_rule,
)
from packages.derivation.rule_ast import cache
from packages.derivation.runner import RunContext, run
from packages.derivation.runner_parts.parsed import ParsedExprs

CONTENT = Path(__file__).resolve().parents[2] / "packages" / "content"


def _core(schema: str) -> list[dict[str, Any]]:
    found = []
    for path in sorted(CONTENT.rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and document.get("schema") == schema:
            found.append(document)
    return found


RULES = _core("rule-artifact.v1")
ATTACHMENTS = _core("attachment-rule.v1")
SELECTION_RULE = next(r for r in RULES if r.get("selection", {}).get("default") and r["selection"].get("paths"))


@pytest.fixture(autouse=True)
def _empty_cache() -> Iterator[None]:
    clear_parse_cache()
    yield
    clear_parse_cache()


def _raws(parsed: ParsedRuleArtifact | ParsedAttachmentRule) -> list[object]:
    if isinstance(parsed, ParsedAttachmentRule):
        return [parsed.raw, *(item.raw for item in parsed.itemizations)]
    selection = parsed.selection
    if selection is None:
        return [parsed.raw]
    arms = [*selection.paths, *filter(None, [selection.default])]
    return [parsed.raw, selection.raw, *(arm.raw for arm in arms)]


def _reachable(value: object, seen: set[int] | None = None) -> Iterator[object]:
    seen = set() if seen is None else seen
    if id(value) in seen:
        return
    seen.add(id(value))
    yield value
    if is_dataclass(value) and not isinstance(value, type):
        children: list[object] = [getattr(value, f.name) for f in fields(value)]
    elif isinstance(value, (tuple, frozenset, list)):
        children = list(value)
    elif isinstance(value, dict):
        children = [*value.keys(), *value.values()]
    else:
        children = []
    for child in children:
        yield from _reachable(child, seen)


def test_a_hit_equals_a_fresh_parse_for_every_core_citizen() -> None:
    for citizen in [*RULES, *ATTACHMENTS]:
        parsed_citizen(citizen)
    assert parse_cache_info().misses == len(RULES) + len(ATTACHMENTS)
    for citizen in [*RULES, *ATTACHMENTS]:
        copied = copy.deepcopy(citizen)
        hit = parsed_citizen(copied)
        assert hit == parse_citizen(copied)
        assert all(raw is not None for raw in _raws(hit))
    info = parse_cache_info()
    assert (info.hits, info.misses) == (len(RULES) + len(ATTACHMENTS), len(RULES) + len(ATTACHMENTS))


def test_a_changed_citizen_with_the_same_pin_misses() -> None:
    original = copy.deepcopy(SELECTION_RULE)
    first = parsed_rule(original)
    changed = copy.deepcopy(SELECTION_RULE)
    changed["requires"] = [*changed.get("requires", []), "demo.symbol.added"]
    second = parsed_rule(changed)
    assert parse_cache_info().misses == 2
    assert "demo.symbol.added" in second.required_symbols
    assert "demo.symbol.added" not in first.required_symbols
    # A nested value changed in place on the same dict is new content too.
    original["selection"]["paths"][0]["requires"] = ["demo.symbol.nested"]
    assert "demo.symbol.nested" in parsed_rule(original).required_symbols
    assert parse_cache_info().misses == 3


def test_reordered_or_retyped_content_misses() -> None:
    parsed_rule(copy.deepcopy(SELECTION_RULE))
    reordered = dict(reversed(list(copy.deepcopy(SELECTION_RULE).items())))
    assert parsed_rule(reordered) == parse_citizen(reordered)
    assert parse_cache_info().misses == 2
    # A tuple serializes like a list in canonical JSON but parses differently.
    retyped = copy.deepcopy(SELECTION_RULE)
    retyped["requires"] = tuple(retyped.get("requires", ()))
    with pytest.raises(RuleAstError):
        parsed_rule(retyped)
    # Neither a tuple nor a dict subclass is cached.
    assert cached_citizen(retyped) is None
    assert cached_citizen(OrderedDict(SELECTION_RULE)) is None
    assert parse_cache_info().size == 2


def test_equal_citizens_get_their_own_raw_objects() -> None:
    for citizen in (SELECTION_RULE, ATTACHMENTS[0]):
        left, right = copy.deepcopy(citizen), copy.deepcopy(citizen)
        parsed_left, parsed_right = parsed_citizen(left), parsed_citizen(right)
        assert parse_cache_info().hits >= 1
        raws_left, raws_right = _raws(parsed_left), _raws(parsed_right)
        assert len(raws_left) == len(raws_right) > 1
        for mine, theirs in zip(raws_left, raws_right):
            assert mine is not theirs
        assert parsed_left.raw is left and parsed_right.raw is right
        # Mutating one caller's raw leaves the other and the cache unchanged.
        left["demo.mutated"] = True
        for part in raws_left[1:]:
            part["demo.mutated"] = True  # type: ignore[index]
        assert all("demo.mutated" not in part for part in raws_right)  # type: ignore[operator]
        assert parsed_citizen(copy.deepcopy(citizen)) == parsed_right
        assert cached_citizen(right) == parsed_right


def test_the_cache_holds_no_raw_dict() -> None:
    for citizen in [*RULES, *ATTACHMENTS]:
        parsed_citizen(citizen)
    for entry in cache._ENTRIES.values():
        reachable = list(_reachable(entry))
        assert not any(type(value) in (dict, list) for value in reachable)
    held = {id(citizen) for citizen in [*RULES, *ATTACHMENTS]}
    for entry in cache._ENTRIES.values():
        assert not held & {id(value) for value in gc.get_referents(entry)}


def test_content_outside_json_or_a_mutable_parse_is_not_stored() -> None:
    attachment = copy.deepcopy(ATTACHMENTS[0])
    # The parser copies subtotals as found, so a dict would reach the parse.
    attachment["requirement"]["subtotals"] = [{"demo": "subtotal"}]
    first = parsed_citizen(attachment)
    assert parse_cache_info().size == 0
    first.required_symbols[0]["demo"] = "mutated"  # type: ignore[index]
    untouched = copy.deepcopy(ATTACHMENTS[0])
    untouched["requirement"]["subtotals"] = [{"demo": "subtotal"}]
    assert parsed_citizen(untouched).required_symbols == ({"demo": "subtotal"}, *first.required_symbols[1:])
    # A set or bytes marshals, but its order or meaning is not JSON's.
    for odd in ({"demo.a", "demo.b"}, b"demo", (1, 2)):
        citizen = copy.deepcopy(ATTACHMENTS[0])
        citizen["requirement"]["subtotals"] = odd
        try:
            parsed_citizen(citizen)
        except RuleAstError:
            pass
        assert cached_citizen(citizen) is None
    assert parse_cache_info().size == 0


def test_deeply_nested_content_is_parsed_but_not_stored() -> None:
    # Deeper than the eligibility walk recurses, then deeper than marshal writes.
    for depth in (1500, 5000):
        nested: list[Any] = []
        for _ in range(depth):
            nested = [nested]
        attachment = copy.deepcopy(ATTACHMENTS[0])
        attachment["demo.nested"] = nested
        assert parsed_citizen(attachment) == parse_citizen(attachment)
        assert parse_cache_info().size == 0


def test_an_unpinned_citizen_is_parsed_every_time() -> None:
    unpinned = {k: v for k, v in copy.deepcopy(SELECTION_RULE).items() if k != "version"}
    assert parsed_rule(unpinned) == parse_citizen(unpinned)
    assert parse_cache_info() == (0, 0, 0)
    assert cached_citizen(unpinned) is None


def test_a_failing_parse_is_not_stored() -> None:
    bogus = copy.deepcopy(SELECTION_RULE)
    bogus["when"] = {"op": "bogus"}
    for _ in range(2):
        with pytest.raises(RuleAstError, match="bogus"):
            parsed_rule(bogus)
    assert parse_cache_info().size == 0
    with pytest.raises(RuleAstError):
        parsed_rule(ATTACHMENTS[0])


def test_the_cache_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache, "_LIMIT", 3)
    for citizen in RULES[:5]:
        parsed_citizen(citizen)
    assert parse_cache_info().size == 3
    assert cached_citizen(RULES[0]) is None
    assert cached_citizen(RULES[4]) is not None


def test_an_unknown_op_still_fails_the_run_at_start() -> None:
    parsed_rule(copy.deepcopy(SELECTION_RULE))  # the valid content is cached
    bogus = copy.deepcopy(SELECTION_RULE)
    bogus["selection"]["paths"][0]["value"] = {"op": "bogus"}
    context = RunContext(
        run_id="demo.run.parse-cache", rules=[bogus], parameters={},
        canon=load_canon(DerivationSchemas()), inputs=[], sources=[],
        adoption_pin={"role": "adoption", "id": "demo.package.parse-cache", "version": "v1"},
        governance_pins=[],
    )
    with pytest.raises(RuleAstError, match="bogus"):
        run(context, DerivationSchemas())


def test_parsed_exprs_takes_a_cached_parse_and_matches_a_fresh_one() -> None:
    rules = [copy.deepcopy(rule) for rule in RULES]
    fresh = ParsedExprs(rules)
    assert parse_cache_info() == (0, 0, 0)  # the runner does not fill the cache
    for rule in rules:
        parsed_rule(rule)
    warm = ParsedExprs(rules)
    assert parse_cache_info().hits == len(rules)
    for rule in rules:
        selection = rule.get("selection") or {}
        arms = [*(selection.get("paths") or []), selection.get("default")]
        for raw in [rule.get("when"), rule.get("value"),
                    *(arm.get(key) for arm in arms if isinstance(arm, dict) for key in ("when", "value"))]:
            if isinstance(raw, dict):
                assert warm.expr(raw) == fresh.expr(raw)
                assert warm._exprs[id(raw)][0] is raw


def test_closure_and_marshal_read_through_the_cache() -> None:
    corpus = {(rule["id"], rule["version"]): copy.deepcopy(rule) for rule in RULES}
    cold = authorization_closure.build_pinned_dependency_edges(corpus)
    assert parse_cache_info().misses == len(corpus)
    warm = authorization_closure.build_pinned_dependency_edges(
        {pin: copy.deepcopy(rule) for pin, rule in corpus.items()})
    assert warm == cold
    required = [marshal._rule_required_symbols(copy.deepcopy(rule)) for rule in RULES]
    assert required == [list(parse_citizen(rule).required_symbols) for rule in RULES]
    assert parse_cache_info().misses == len(corpus)
