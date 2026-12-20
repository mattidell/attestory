"""Parity for the ``canonical`` native experiment (Stage 7C-1).

Two contracts, each tested native against its Python reference:

- the strict-JSON check, ``json_schema._not_json``: the same acceptance, the
  same first fault, path and message;
- canonical serialization, ``packages/kernel/canonical.py``: the same text as
  ``json.dumps(value, sort_keys=True, separators=(",", ":"))`` and the same
  SHA-256, with "not handled" for anything outside plain values, so
  ``json.dumps`` keeps its own acceptance and errors.

The values come from a seeded generator and from every citizen in
``packages/content/``. The native tests run where the module is built and are
skipped otherwise (``native-lab.yml`` sets ``NATIVE_LAB_EXPECT_BUILT=1`` so a
missing build fails); the pure tests run everywhere.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import random
import struct
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import ModuleType

from packages.kernel import canonical, json_schema, native

REPO = Path(__file__).resolve().parents[1]
BUILT = importlib.util.find_spec(native.MODULE_NAME) is not None
EXPECT_BUILT = os.environ.get("NATIVE_LAB_EXPECT_BUILT") == "1"

# Mirrors MAX_DEPTH in lab/native/src/canonical.rs.
MAX_DEPTH = 256
SEED = 20261219
PATH: json_schema.Path = ("demo", 0)


class Text(str):
    pass


class Integer(int):
    pass


class Number(float):
    pass


class Items(list[object]):
    pass


class Mapping(dict[object, object]):
    pass


# Characters that exercise every escape: quote, backslash, the short escapes,
# other controls, DEL (escaped: json's safe set is space through tilde), Latin,
# the top of the BMP, the first astral code point, an emoji, and a lone
# surrogate (not UTF-8, so native declines it).
_CHARACTERS = (
    "a", "Z", "0", " ", "~", "/", '"', "\\", "\n", "\r", "\t", "\b", "\f",
    "\x00", "\x1f", "\x7f", "\u00e9", "\u2028", "\uffff", "\U00010000", "\U0001f600",
)
_LONE_SURROGATE = "\ud800"
_FLOATS = (
    0.0, -0.0, 1.0, -1.5, 0.1, 1 / 3, 100.0, 1e15, 9999999999999998.0, 1e16, 1e17, 1e22, 1e23,
    0.0001, 0.00001, 1e-7, 5e-324, 2.2250738585072014e-308, 1.7976931348623157e308,
    123456789012345680.0, 1059438285926254.2,
)
_INTS = (0, 1, -1, 2**53, 2**63 - 1, -(2**63), 2**63, -(2**63) - 1, 2**200)


def _random_float(rng: random.Random) -> float:
    pick = rng.randrange(4)
    if pick == 0:
        return rng.choice(_FLOATS)
    if pick == 1:
        number: float = struct.unpack("<d", rng.getrandbits(64).to_bytes(8, "little"))[0]
        return number if math.isfinite(number) else 0.5
    if pick == 2:
        return rng.randrange(1, 10**6) / float(10 ** rng.randrange(0, 12))
    return rng.uniform(-1e6, 1e6)


def _random_text(rng: random.Random, *, hazards: bool) -> str:
    text = "".join(rng.choice(_CHARACTERS) for _ in range(rng.randrange(0, 8)))
    if hazards and rng.randrange(20) == 0:
        text += _LONE_SURROGATE
    return text


def _random_value(rng: random.Random, depth: int, *, hazards: bool) -> object:
    """A JSON-like value; with ``hazards``, also values json.dumps treats specially."""
    pick = rng.randrange(14 if hazards else 9) if depth < 5 else rng.randrange(6)
    if pick == 0:
        return None
    if pick == 1:
        return rng.random() < 0.5
    if pick == 2:
        return rng.choice(_INTS) if rng.random() < 0.3 else rng.randrange(-10**6, 10**6)
    if pick == 3:
        return _random_float(rng)
    if pick in (4, 5):
        return _random_text(rng, hazards=hazards)
    if pick in (6, 7):
        return [_random_value(rng, depth + 1, hazards=hazards) for _ in range(rng.randrange(0, 5))]
    if pick == 8:
        return {
            _random_text(rng, hazards=hazards): _random_value(rng, depth + 1, hazards=hazards)
            for _ in range(rng.randrange(0, 5))
        }
    # Hazards: subclasses, tuples, non-finite numbers and non-string keys.
    if pick == 9:
        return rng.choice((Text("demo"), Integer(7), Number(2.5), True))
    if pick == 10:
        return tuple(_random_value(rng, depth + 1, hazards=True) for _ in range(rng.randrange(0, 3)))
    if pick == 11:
        return rng.choice((math.nan, math.inf, -math.inf))
    if pick == 12:
        key = rng.choice((1, True, None, 1.5, Text("demo"), "demo"))
        return {key: _random_value(rng, depth + 1, hazards=True)}
    return rng.choice((Items([1, "demo"]), Mapping({"demo": 1})))


def _generated(count: int, *, hazards: bool) -> list[object]:
    rng = random.Random(SEED + hazards)
    return [_random_value(rng, 0, hazards=hazards) for _ in range(count)]


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _natively_handled(value: object, depth: int = 0) -> bool:
    """What ``canonical_json`` in Rust serializes itself, rather than declining."""
    if value is None or type(value) is bool:
        return True
    if type(value) is int:
        return -(2**63) <= value < 2**63
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is str:
        return _utf8(value)
    if depth == MAX_DEPTH:
        return False
    if type(value) is list:
        return all(_natively_handled(item, depth + 1) for item in value)
    if type(value) is dict:
        return all(
            type(key) is str and _utf8(key) and _natively_handled(item, depth + 1)
            for key, item in value.items()
        )
    return False


def _content_citizens() -> list[tuple[str, object]]:
    return [
        (path.relative_to(REPO).as_posix(), json.loads(path.read_text("utf-8")))
        for path in sorted((REPO / "packages" / "content").rglob("*.json"))
    ]


def _nested(levels: int) -> object:
    value: object = "demo"
    for _ in range(levels):
        value = [value]
    return value


def _dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _pure_strict(value: object) -> json_schema.InstanceError | None:
    """``_not_json`` with the switch off."""
    return None if json_schema._plain_json(value) else json_schema._json_fault(value, PATH)


def _native_strict(module: ModuleType, value: object) -> json_schema.InstanceError | None:
    """``_not_json`` under the ``canonical`` switch value."""
    return None if module.plain_json(value) else json_schema._json_fault(value, PATH)


def _original_not_json(value: object, path: json_schema.Path) -> json_schema.InstanceError | None:
    """``_not_json`` before the native seam, frame for frame."""
    if json_schema._plain_json(value):
        return None
    return json_schema._json_fault(value, path)


def _outcome(check: object, value: object) -> str:
    assert callable(check)
    try:
        return repr(check(value, ()))
    except RecursionError:
        return "RecursionError"


# Run in a fresh process under each native switch value, so the import-time
# binding in canonical.py and json_schema.py is what is exercised.
_SEAM_SCRIPT = """
import json, math
from packages.kernel import canonical, json_schema

def dumps(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))

class OneShot(list):
    # Its own __iter__ answers once: walking it twice would see two values.
    def __init__(self, items):
        super().__init__(items)
        self._items = iter(list(items))
    def __iter__(self):
        return self._items

class Text(str):
    pass

text = canonical.canonical_json({"b": 1, "a": [1.0, -0.0, 1e16]})
assert text == dumps({"b": 1, "a": [1.0, -0.0, 1e16]}), text
assert canonical.canonical_json((1, Text("x"))) == '[1,"x"]'
assert canonical.canonical_json(OneShot([()])) == dumps(OneShot([()]))
assert canonical.canonical_sha256(OneShot([()])) == canonical._sha256(OneShot([()]))
assert json_schema._not_json(OneShot([()]), ()) == json_schema._json_fault(OneShot([()]), ())
assert json_schema._not_json({"a": math.nan}, ()) == json_schema._json_fault({"a": math.nan}, ())

cycle = ["\\0" * 16384]
cycle.append(cycle)
circular = []
circular.append(circular)
for value in ({1: "demo", "a": 2}, {"demo"}, object(), cycle, circular, {"a": math.nan, 1: Text("x")}):
    for function in (canonical.canonical_json, canonical.canonical_sha256):
        try:
            dumps(value)
        except Exception as error:
            expected = error
        else:
            raise AssertionError("json.dumps accepted a refusal case")
        try:
            function(value)
        except Exception as error:
            assert type(error) is type(expected) and error.args == expected.args, (function, error)
        else:
            raise AssertionError("canonical accepted a refusal case")
try:
    json_schema._not_json(cycle, ())
except RecursionError:
    pass
else:
    raise AssertionError("a cycle passed the strict check")

# Near the recursion limit: check mode keeps the original outcome at every
# caller depth; native uses no Python frames, so it accepts (by design).
def original(value, path):
    if json_schema._plain_json(value):
        return None
    return json_schema._json_fault(value, path)

def at_depth(frames, check, value):
    try:
        if frames:
            return at_depth(frames - 1, check, value)
        return repr(check(value, ()))
    except RecursionError:
        return "RecursionError"

def nothing(value, path):
    return None

value = [0]
for _ in range(199):
    value = [value]
seen = set()
for frames in range(600, 1000, 3):
    if at_depth(frames, nothing, value) != "None":
        continue  # the caller's own frames reach the limit first
    expected = at_depth(frames, original, value)
    seen.add(expected)
    actual = at_depth(frames, json_schema._not_json, value)
    assert actual == (expected if MODE == "check" else "None"), (frames, expected, actual)
assert seen == {"None", "RecursionError"}, seen
"""


class PureContract(unittest.TestCase):
    """``canonical.py`` is ``json.dumps`` with exactly these options."""

    def test_text_and_digest_match_json_dumps(self) -> None:
        for value in [*_generated(300, hazards=False), {"b": (1, Text("x")), "a": math.nan, "c": Integer(3), Text("d"): -math.inf}]:
            text = _dumps(value)
            self.assertEqual(canonical._json(value), text)
            self.assertEqual(canonical._sha256(value), hashlib.sha256(text.encode("utf-8")).hexdigest())

    def test_refusals_are_json_dumps_refusals(self) -> None:
        circular: list[object] = []
        circular.append(circular)
        for value in ({1: "demo", "a": 2}, {"demo"}, object(), circular):
            with self.subTest(kind=type(value).__name__):
                with self.assertRaises(Exception) as expected:
                    _dumps(value)
                with self.assertRaises(type(expected.exception)) as actual:
                    canonical._json(value)
                self.assertEqual(actual.exception.args, expected.exception.args)

    def test_switch_off_binds_nothing(self) -> None:
        code = (
            "import sys\n"
            "from packages.kernel import canonical, json_schema\n"
            "assert canonical._MODULE is None and json_schema._STRICT_NATIVE is None\n"
            f"assert {native.MODULE_NAME!r} not in sys.modules\n"
        )
        env = {key: value for key, value in os.environ.items() if key != native.ENV_VAR}
        result = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(BUILT or EXPECT_BUILT, "the native module is not built here (lab/native/README.md)")
class NativeParity(unittest.TestCase):
    module: ModuleType
    values: list[object]

    @classmethod
    def setUpClass(cls) -> None:
        cls.module = native.load()
        assert "canonical" in cls.module.EXPERIMENTS
        cls.values = [
            *_generated(3000, hazards=False),
            *_generated(3000, hazards=True),
            *_FLOATS, *_INTS, *_CHARACTERS, _LONE_SURROGATE,
            {key: 1 for key in _CHARACTERS},
            {"\uffff": 1, "\U00010000": 2, "\U0001f600": 3, "\u00e9": 4, "z": 5},
            _nested(MAX_DEPTH), _nested(MAX_DEPTH + 1),
        ]

    def _check_canonical(self, where: str, value: object) -> None:
        text = self.module.canonical_json(value)
        digest = self.module.canonical_sha256(value)
        if _natively_handled(value):
            expected = _dumps(value)
            self.assertIs(type(text), str, where)
            self.assertEqual(text, expected, where)
            self.assertEqual(digest, hashlib.sha256(expected.encode("utf-8")).hexdigest(), where)
        else:
            self.assertIsNone(text, where)
            self.assertIsNone(digest, where)

    def _check_strict(self, where: str, value: object) -> None:
        self.assertEqual(_native_strict(self.module, value), _pure_strict(value), where)

    def test_generated_values(self) -> None:
        for index, value in enumerate(self.values):
            self._check_canonical(f"value {index}", value)
            self._check_strict(f"value {index}", value)

    def test_every_content_citizen(self) -> None:
        citizens = _content_citizens()
        self.assertGreater(len(citizens), 1000)
        for relpath, citizen in citizens:
            self.assertTrue(_natively_handled(citizen), relpath)
            self._check_canonical(relpath, citizen)
            self._check_strict(relpath, citizen)
            self.assertTrue(self.module.plain_json(citizen), relpath)

    def test_float_repr_on_random_bit_patterns(self) -> None:
        rng = random.Random(SEED)
        for _ in range(200_000):
            number: float = struct.unpack("<d", rng.getrandbits(64).to_bytes(8, "little"))[0]
            if math.isfinite(number):
                self.assertEqual(self.module.canonical_json(number), repr(number))

    def test_plain_json_matches_the_python_fast_path(self) -> None:
        # The last value nests past the limit; the next test covers it.
        for index, value in enumerate(self.values[:-1]):
            self.assertIs(self.module.plain_json(value), json_schema._plain_json(value), f"value {index}")

    def test_nesting_past_the_limit_is_left_to_python(self) -> None:
        deep = _nested(MAX_DEPTH + 1)
        self.assertTrue(json_schema._plain_json(deep))
        self.assertFalse(self.module.plain_json(deep))
        self.assertIsNone(_native_strict(self.module, deep))
        self.assertIsNone(self.module.canonical_json(deep))
        self.assertEqual(self.module.canonical_json(_nested(MAX_DEPTH)), _dumps(_nested(MAX_DEPTH)))

    def test_a_cycle_is_declined_at_once_and_shared_parts_are_not(self) -> None:
        # Declining only at the depth limit would first copy the 16 MiB
        # prefix 256 times (4 GiB); declining when the cycle closes copies it
        # once.
        cycle: list[object] = ["demo" * (4 << 20)]
        cycle.append(cycle)
        mapping: dict[str, object] = {"demo": 1}
        mapping["self"] = mapping
        for value in (cycle, mapping):
            started = time.perf_counter()
            self.assertIsNone(self.module.canonical_json(value))
            self.assertIsNone(self.module.canonical_sha256(value))
            self.assertFalse(self.module.plain_json(value))
            self.assertLess(time.perf_counter() - started, 0.5)
        shared: list[object] = [1, {"demo": 2.5}]
        value = [shared, shared, {"again": shared}]
        self.assertEqual(self.module.canonical_json(value), _dumps(value))
        self.assertTrue(self.module.plain_json(value))

    def test_the_seam_under_each_switch_value(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != native.ENV_VAR}
        for value in ("canonical", "canonical-check"):
            with self.subTest(switch=value):
                env[native.ENV_VAR] = value
                mode = "check" if value.endswith("-check") else "native"
                code = (
                    "from packages.kernel import canonical, json_schema\n"
                    f"MODE = {mode!r}\n"
                    "assert canonical._MODE == json_schema._STRICT_MODE == MODE\n"
                    + _SEAM_SCRIPT
                )
                result = subprocess.run(
                    [sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)


class RecursionBoundary(unittest.TestCase):
    """The strict check meets the recursion limit where it always did, in any mode."""

    def test_same_outcome_as_the_original_near_the_limit(self) -> None:
        limit = sys.getrecursionlimit()
        outcomes = set()
        for levels in range(limit - 200, limit + 5):
            value = _nested(levels)
            original = _outcome(_original_not_json, value)
            self.assertEqual(_outcome(json_schema._not_json, value), original, levels)
            outcomes.add(original)
        self.assertEqual(outcomes, {"None", "RecursionError"})


if __name__ == "__main__":
    unittest.main()
