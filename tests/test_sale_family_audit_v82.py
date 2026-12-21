"""Historical sale audit checks against the committed v81 and v82 tables."""

import json
from pathlib import Path
from typing import Any, cast

REPO = Path(__file__).resolve().parents[1]
EXPECTED_PATH = REPO / "tests/fixtures/sale_family_audit_v82/expected.json"
V81_TABLE = REPO / "tests/fixtures/code_b_sales_v81/expected.json"
V81_GROUPS = ("case", "v80", "neighbour")
EXPECTED = json.loads(EXPECTED_PATH.read_bytes())


def v81_names() -> list[tuple[str, str]]:
    table = json.loads(V81_TABLE.read_text(encoding="utf-8"))
    return [(group, name) for group in V81_GROUPS for name in sorted(table[group])]


# How each v81 return's v82 run differs from its v81 run (both on the corrected act list).
CLASSES = {
    "recorded": {
        "identical": 16,
        "F2 line 7b is not checked beside a recorded sale": 168,
        "D5 line 25b waits on an unclosed family + F2 line 7b waits on an unclosed family": 18,
        "D5 line 25b waits on an unclosed family + F2 line 7b is not checked beside a recorded sale": 5,
        "D1 a count row waits on an unclosed family + F2 line 7b waits on an unclosed family": 4,
        "D1 a count row waits on an unclosed family + F2 line 7b is not checked beside a recorded sale": 1,
        "D3 a direct or code W sale with no rows of its own + F2 line 7b is not checked beside a recorded sale": 1,
    },
}




def test_no_v81_return_changes_class_beyond_the_decisions() -> None:
    for mode, classes in CLASSES.items():
        got: dict[str, int] = {}
        for key, entry in EXPECTED["v81"].items():
            if key.endswith("/" + mode):
                got[entry["class"]] = got.get(entry["class"], 0) + 1
        for duplicate, kept in EXPECTED["duplicates"]["v81"].items():
            if duplicate.endswith("/" + mode):
                label = EXPECTED["v81"][kept]["class"]
                got[label] = got.get(label, 0) + 1
        assert got == classes, (mode, got)


def _lines(entry: dict[str, Any]) -> dict[str, Any]:
    return cast(dict[str, Any], entry.get("lines") or {})


def test_no_published_v81_number_changes_on_v82() -> None:
    """Against the committed v81 table: a line that publishes a number on both cores publishes the same number."""
    table = json.loads(V81_TABLE.read_text(encoding="utf-8"))
    checked = 0
    for group, name in v81_names():
        key = f"{group}/{name}/recorded"
        key = EXPECTED["duplicates"]["v81"].get(key, key)
        pinned = table[group][name] if group == "case" else table[group][name]["v81"]
        if "error" in pinned:
            assert "error" in EXPECTED["v81"][key]["v82"], key
            continue
        now = _lines(EXPECTED["v81"][key]["v82"])
        for line, (_disposition, value) in (pinned.get("lines") or {}).items():
            if isinstance(value, (int, float)) and isinstance(now.get(line), (int, float)):
                assert now[line] == value, (key, line, value, now[line])
                checked += 1
    assert checked == 2035
