"""Compare strict JSON admission with the original path-building walk."""

import math

import pytest

from packages.kernel.json_schema import InstanceError, Path, _not_json


def _original_walk(value: object, path: Path) -> InstanceError | None:
    """The first place ``value`` is not plain JSON data, or None."""
    if value is None or type(value) is str or isinstance(value, int):
        return None
    if type(value) is float:
        if math.isfinite(value):
            return None
        return InstanceError(path, f"{value!r} is not a JSON number")
    if isinstance(value, list):
        for index, item in enumerate(value):
            found = _original_walk(item, (*path, index))
            if found is not None:
                return found
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                return InstanceError(path, f"{key!r} is not a JSON object key")
            found = _original_walk(item, (*path, key))
            if found is not None:
                return found
        return None
    return InstanceError(path, f"{value!r} is not a JSON value")


class Text(str):
    pass


class Number(float):
    pass


class Integer(int):
    pass


@pytest.mark.parametrize("value", [
    None, True, False, 1, 1.25, "demo", [], {},
    {"demo": [1, {"nested": [False, None]}]},
    Integer(1), Text("demo"), Number(1.5), {Text("demo"): 1},
    (1, 2), {1: "demo"}, math.nan, math.inf, -math.inf,
    {"outer": [1, {"first": (2,), "later": math.nan}], "last": Text("demo")},
    [[], {"demo": [{1: False}, math.inf]}],
])
def test_same_first_json_fault(value: object) -> None:
    path = ("demo", 3)
    assert _not_json(value, path) == _original_walk(value, path)
