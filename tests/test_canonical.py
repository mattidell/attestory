"""``packages/kernel/canonical.py`` is ``json.dumps`` with exactly its options.

Every content checksum routes through it, so it must keep ``json.dumps``'s
acceptance, text and refusals byte for byte, including the hazards a faster
serializer would get wrong (Stage 7C-1; ``docs/archive/stage-7/native-lab.md``).
"""

from __future__ import annotations

import hashlib
import json
import math
import unittest

from packages.kernel.canonical import canonical_json, canonical_sha256


class Text(str):
    pass


class Integer(int):
    pass


class Number(float):
    pass


_VALUES: tuple[object, ...] = (
    None, True, False, 0, -1, 2**63, -(2**63) - 1, 2**200,
    0.0, -0.0, 1.0, 0.1, 1e15, 1e16, 1e22, 5e-324, 1.7976931348623157e308,
    "", "demo", '"\\\n\t\x00\x1f\x7f', "\u00e9\u2028\uffff\U0001f600", "\ud800",
    [], [1, [2, [3]]], (1, Text("demo")),
    {"b": 1, "a": 2, "\u00e9": 3, "\U0001f600": 4, "Z": 5},
    {"demo": Integer(7), "rate": Number(2.5), "nan": math.nan, "inf": math.inf, "-inf": -math.inf},
    {2: "demo", True: "flag", 1.5: "half"},
)


def _dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class CanonicalContract(unittest.TestCase):
    def test_text_and_digest_match_json_dumps(self) -> None:
        for value in _VALUES:
            with self.subTest(value=repr(value)[:40]):
                text = _dumps(value)
                self.assertEqual(canonical_json(value), text)
                self.assertEqual(
                    canonical_sha256(value), hashlib.sha256(text.encode("utf-8")).hexdigest()
                )

    def test_refusals_are_json_dumps_refusals(self) -> None:
        circular: list[object] = []
        circular.append(circular)
        for value in ({1: "demo", "a": 2}, {"demo"}, object(), circular):
            for function in (canonical_json, canonical_sha256):
                with self.subTest(kind=type(value).__name__, function=function.__name__):
                    with self.assertRaises(Exception) as expected:
                        _dumps(value)
                    with self.assertRaises(type(expected.exception)) as actual:
                        function(value)
                    self.assertEqual(actual.exception.args, expected.exception.args)


if __name__ == "__main__":
    unittest.main()
