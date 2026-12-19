"""Parsed citizens, parsed once per process and keyed by content.

A live run reads the same immutable core citizens in authorization closure,
in marshalling and in the runner, and the resolver hands each run fresh
copies of them. So the cache is keyed by what a citizen says, never by which
dict says it: the citizen's exact ``(id, version)`` pin plus the SHA-256 of
its ``marshal`` (format 2) bytes.

Why not ``citizen_checksum`` (canonical JSON): it is about three times slower
here, and it cannot tell a tuple from a list or a ``str`` subclass from a
``str``, which the parse does tell apart (``_strs`` refuses a tuple). Format 2
accepts only exact builtin types, so a dict holding anything else is parsed
directly and never cached; it writes no back-references, so equal content
gives equal bytes however the dicts share objects. Key order is part of the
bytes, so the same content in another order only misses.

The cache holds no raw dict. An entry is the parsed citizen with every
``raw`` field emptied: frozen nodes and precomputed symbol sets. A hit
re-attaches the caller's own citizen and its own nested selection arms and
itemizations, so no caller ever receives another caller's mutable data. A
citizen without a string ``id`` and ``version`` (a fixture-built rule) is
parsed directly, as before. A citizen that fails to parse is never stored, so
it fails on every call.

Format 2 also writes sets, bytes and tuples, so a miss stores its parse only
when the citizen holds exact JSON types alone (dict, list, str, int, float,
bool, None) and the emptied parse reaches no dict, list or set (the parser
does not type every field: an attachment's subtotals are copied as found).
Marshal bytes are self-delimiting and tagged by type, so content whose bytes
equal a stored entry's is JSON of the same shape, and the check need not run
on a hit.
"""

from __future__ import annotations

import hashlib
import marshal
import threading
from collections import OrderedDict
from dataclasses import replace
from types import MappingProxyType
from typing import Any, Mapping, NamedTuple, cast

from packages.derivation.rule_ast.parse import (
    ParsedAttachmentRule,
    ParsedCitizen,
    ParsedRuleArtifact,
    parse_attachment,
    parse_citizen,
    parse_rule,
)
from packages.derivation.shapes import ATTACHMENT_RULE_SCHEMA, RULE_ARTIFACT_SCHEMA

# About eight times the core corpus, so fixture variants do not evict it.
_LIMIT = 4096
_ENTRIES: OrderedDict[tuple[str, str, bytes], ParsedCitizen] = OrderedDict()
_LOCK = threading.Lock()
_hits = 0
_misses = 0

_NO_RAW: Mapping[str, Any] = MappingProxyType({})


class ParseCacheInfo(NamedTuple):
    hits: int
    misses: int
    size: int


def parse_cache_info() -> ParseCacheInfo:
    """Hits, misses (parses stored) and entries since the last clear."""
    return ParseCacheInfo(_hits, _misses, len(_ENTRIES))


def clear_parse_cache() -> None:
    """Forget every cached parse and reset the counts."""
    global _hits, _misses
    with _LOCK:
        _ENTRIES.clear()
        _hits = _misses = 0


def _key(raw: dict[str, Any]) -> tuple[str, str, bytes] | None:
    ident, version = raw.get("id"), raw.get("version")
    if type(ident) is not str or type(version) is not str:
        return None
    try:
        content = marshal.dumps(raw, 2)
    except ValueError:  # a type outside marshal's exact builtins
        return None
    return ident, version, hashlib.sha256(content).digest()


_JSON_SCALARS = (str, int, float, bool, type(None))


def _is_json(value: object) -> bool:
    """Whether ``value`` is built from exact JSON types only."""
    kind = type(value)
    if kind is dict:
        return all(type(key) is str and _is_json(item) for key, item in cast(dict[Any, Any], value).items())
    if kind is list:
        return all(_is_json(item) for item in cast(list[Any], value))
    return kind in _JSON_SCALARS


def _is_frozen(value: object) -> bool:
    """Whether ``value`` reaches no dict, list or set (an emptied ``raw`` is a proxy)."""
    if isinstance(value, (dict, list, set)):
        return False
    if isinstance(value, (tuple, frozenset)):
        return all(_is_frozen(item) for item in value)
    slots = getattr(type(value), "__slots__", None)
    if slots is None or isinstance(value, (str, bytes, MappingProxyType)):
        return True
    return all(_is_frozen(getattr(value, name)) for name in slots)


def _dict_items(raw: object) -> list[Mapping[str, Any]]:
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _strip(parsed: ParsedCitizen) -> ParsedCitizen:
    """``parsed`` with every ``raw`` field emptied: what the cache holds."""
    if isinstance(parsed, ParsedAttachmentRule):
        return replace(
            parsed, raw=cast(dict[str, Any], _NO_RAW),
            itemizations=tuple(replace(item, raw=_NO_RAW) for item in parsed.itemizations),
        )
    selection = parsed.selection
    if selection is not None:
        selection = replace(
            selection, raw=_NO_RAW,
            paths=tuple(replace(arm, raw=_NO_RAW) for arm in selection.paths),
            default=None if selection.default is None else replace(selection.default, raw=_NO_RAW),
        )
    return replace(parsed, raw=cast(dict[str, Any], _NO_RAW), selection=selection)


def _attach(parsed: ParsedCitizen, raw: dict[str, Any]) -> ParsedCitizen:
    """A stripped entry with the caller's ``raw`` and its nested parts attached.

    ``raw`` has the content the entry was parsed from, so the walks below
    (the ones ``parse.py`` makes) line up with the entry's parts one to one.
    """
    if isinstance(parsed, ParsedAttachmentRule):
        return replace(
            parsed, raw=raw,
            itemizations=tuple(
                replace(item, raw=item_raw)
                for item, item_raw in zip(parsed.itemizations, _dict_items(raw.get("itemizations", [])))
            ),
        )
    selection = parsed.selection
    if selection is not None:
        selection_raw = raw["selection"]
        default = selection_raw.get("default")
        selection = replace(
            selection, raw=selection_raw,
            paths=tuple(
                replace(arm, raw=path)
                for arm, path in zip(selection.paths, _dict_items(selection_raw.get("paths", [])))
            ),
            default=None if selection.default is None else replace(selection.default, raw=default),
        )
    return replace(parsed, raw=raw, selection=selection)


def _lookup(key: tuple[str, str, bytes]) -> ParsedCitizen | None:
    global _hits
    with _LOCK:
        entry = _ENTRIES.get(key)
        if entry is not None:
            _ENTRIES.move_to_end(key)
            _hits += 1
        return entry


def cached_citizen(raw: dict[str, Any]) -> ParsedCitizen | None:
    """The cached parse of ``raw`` with ``raw`` attached, or ``None`` without parsing."""
    key = _key(raw)
    entry = None if key is None else _lookup(key)
    return None if entry is None else _attach(entry, raw)


def parsed_citizen(raw: dict[str, Any]) -> ParsedCitizen:
    """``parse_citizen(raw)``, parsing a pinned citizen at most once per content."""
    global _misses
    key = _key(raw)
    if key is None:
        return parse_citizen(raw)
    entry = _lookup(key)
    if entry is not None:
        return _attach(entry, raw)
    parsed = parse_citizen(raw)
    stripped = _strip(parsed)
    try:
        storable = _is_json(raw) and _is_frozen(stripped)
    except RecursionError:  # nesting deeper than the walk; parsed, just not stored
        storable = False
    if storable:
        with _LOCK:
            _ENTRIES[key] = stripped
            _misses += 1
            while len(_ENTRIES) > _LIMIT:
                _ENTRIES.popitem(last=False)
    return parsed


def parsed_rule(raw: dict[str, Any]) -> ParsedRuleArtifact:
    """``parse_rule(raw)`` through the cache."""
    if raw.get("schema") != RULE_ARTIFACT_SCHEMA:
        return parse_rule(raw)  # raises, as it always has
    return cast(ParsedRuleArtifact, parsed_citizen(raw))


def parsed_attachment(raw: dict[str, Any]) -> ParsedAttachmentRule:
    """``parse_attachment(raw)`` through the cache."""
    if raw.get("schema") != ATTACHMENT_RULE_SCHEMA:
        return parse_attachment(raw)  # raises, as it always has
    return cast(ParsedAttachmentRule, parsed_citizen(raw))
