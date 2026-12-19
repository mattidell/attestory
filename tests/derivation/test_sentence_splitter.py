"""Compare title splitting with the pre-7A implementation."""

import json
import random
from pathlib import Path

from packages.derivation.presentation.labels import (
    _AUTHOR_NOTE,
    _first_sentence,
    _plain_title_clause,
    _split_sentences,
)


def _original_split_sentences(text: str) -> list[str]:
    """Split on .?! only outside parentheses and quotes."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            quote = not quote
            buf.append(char)
            index += 1
            continue
        if not quote:
            if char == "(":
                depth += 1
            elif char == ")" and depth:
                depth -= 1
        nxt = text[index + 1 :] if index + 1 < len(text) else ""
        nxt_stripped = nxt.lstrip()
        # A sentence continues through "Pub. 970" and "U.S. citizen". A new
        # sentence in these titles starts with a capital letter.
        starts_sentence = bool(nxt_stripped) and (
            nxt_stripped[0].isupper()
            or nxt_stripped[0] in "\"("
            or _AUTHOR_NOTE.match(nxt_stripped) is not None
        )
        if (
            not quote
            and depth == 0
            and char in ".!?"
            and nxt[:1].isspace()
            and starts_sentence
        ):
            buf.append(char)
            sentence = "".join(buf).strip()
            if sentence:
                parts.append(sentence)
            buf = []
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            continue
        buf.append(char)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def test_content_strings() -> None:
    content = Path(__file__).resolve().parents[2] / "packages" / "content"
    strings: set[str] = set()

    def collect(value: object) -> None:
        if isinstance(value, str):
            strings.add(value)
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for path in content.rglob("*.json"):
        collect(json.loads(path.read_text(encoding="utf-8")))
    assert strings
    for text in sorted(strings):
        assert _split_sentences(text) == tuple(_original_split_sentences(text)), text


def test_generated_boundaries() -> None:
    rng = random.Random(970)
    fragments = (
        "", "Pub. 970", "U.S. citizen", "A. B", "Élan", '"A. B"', '"',
        "(", ")", "(A (B? C) D!)", "keyed by year", "ADR-1", "demo.fact",
        "value domain", "domain {yes}", "lower", "123", "!", "?", ".",
    )
    separators = ("", " ", ". ", "?\t", "!  \n", ".\u00a0", ".\r\n  ")
    for _ in range(2000):
        text = "".join(
            rng.choice(fragments) + rng.choice(separators)
            for _ in range(rng.randrange(12))
        )
        assert _split_sentences(text) == tuple(_original_split_sentences(text)), text


def test_title_caches_key_on_text() -> None:
    for function in (_split_sentences, _first_sentence, _plain_title_clause):
        function.cache_clear()
        first = function("Demo one. Next.")
        assert function("Demo one. Next.") == first
        assert function("Demo two. Next.") != first
        info = function.cache_info()
        assert (info.hits, info.misses) == (1, 2)
