"""Fast checks of the reference-output normalizer, diff and allowlist.

The oracle itself (running the committed inputs) is in
tests/test_reference_outputs.py. These tests run no derivation.
"""

from __future__ import annotations

import copy
from functools import cache
import json
import lzma
import re
from pathlib import Path
from typing import Any

import pytest

from tools import reference_outputs as ro

PKG = "tax.us.2025.package.core-calculations"
F1 = "finding:derived:" + "a" * 24
F2 = "finding:derived:" + "b" * 24
ACT = "act:publication:" + "c" * 24


def saved(package_version: str = "v125", f1: str = F1, f2: str = F2, run_id: str = "demo.run.1") -> dict[str, Any]:
    adoption = {"id": PKG, "role": "adoption", "version": package_version}
    return {
        "outcome": "success",
        "findings": {
            f1: {"schema": "derived-finding.v2", "id": f1, "symbol": "demo.sym.a", "value": "10", "version": "v2",
                 "pins": [adoption, {"id": "demo.finding.wages", "origin": "assertion", "role": "input", "version": "v1"},
                          {"id": "demo.parameter.rate", "role": "parameter", "version": "v3"},
                          {"id": "demo.rule.a", "role": "computation", "version": "v7"}]},
            f2: {"schema": "derived-finding.v2", "id": f2, "symbol": "demo.sym.default", "value": "0", "version": "v2",
                 "pins": [adoption], "resolved_input": {"fact_id": "demo.sym.default", "origin": "declared_default"}},
        },
        "report": {
            "run_id": run_id, "stop_reason": "saturated", "current": False,
            "authorization_status": "AUTHORIZATION_ABSENT", "authorization_grant_id": None,
            "dispositions": [
                {"artifact_id": "demo.rule.a", "disposition": "published", "symbol": "demo.sym.a",
                 "finding_id": f1, "act_id": ACT, "pins": [adoption]},
                {"artifact_id": "demo.rule.b", "disposition": "blocked", "code": "DEPENDENCY_ABSENT",
                 "missing": ["demo.z", "demo.y"],
                 "pins": [adoption, {"id": f1, "origin": "derived", "role": "input", "version": "v2"},
                          {"id": "demo.citation.b", "role": "citation", "version": "v1"}]},
            ],
        },
        "model": {
            "runId": run_id,
            "sections": [
                {"id": "line-1", "field": {"id": "demo.form.line-1", "label": "Line 1", "version": "v4"},
                 "resolved": {"disposition": "published_value", "value": 10, "act": {"run_id": run_id}}},
                {"id": "line-2", "field": {"id": "demo.form.line-2", "label": "Line 2", "version": "v4"},
                 "resolved": {"disposition": "blocked", "value": None, "activeCodes": ["Z_CODE", "A_CODE"],
                              "reasons": [{"sentence": "Any wording at all."}]}},
            ],
            "attachments": [{"id": "demo.rule.attachment.x", "title": "X",
                             "resolved": {"act": None, "activeCodes": [], "disposition": "guard_inapplicable"}}],
        },
    }


def test_record_keeps_invariants() -> None:
    record = ro.normalize(saved())
    assert record["run"] == {"stop_reason": "saturated", "authorization_status": "AUTHORIZATION_ABSENT",
                             "current": False}
    assert record["rows"]["demo.rule.a"] == {
        "disposition": "published", "symbol": "demo.sym.a", "value": "10",
        "depends_on": ["assertion:demo.finding.wages", "parameter:demo.parameter.rate"],
    }
    assert record["rows"]["demo.rule.b"] == {
        "disposition": "blocked", "code": "DEPENDENCY_ABSENT", "missing": ["demo.y", "demo.z"],
        "depends_on": ["derived:finding~demo.sym.a"],
    }
    assert record["publications"] == {
        "demo.sym.default": {"value": "0", "depends_on": [], "origin": "declared_default"},
    }
    assert record["lines"] == {
        "demo.form.line-1": {"disposition": "published_value", "value": 10},
        "demo.form.line-2": {"disposition": "blocked", "value": None, "codes": ["A_CODE", "Z_CODE"]},
    }
    assert record["attachments"] == {"demo.rule.attachment.x": {"disposition": "guard_inapplicable"}}


def test_versions_generated_ids_run_ids_and_wording_are_normalized_away() -> None:
    base = ro.normalize(saved())
    other = saved(package_version="v1", f1="finding:derived:" + "d" * 24, f2="finding:derived:" + "e" * 24,
                  run_id="demo.run.2")
    for pin in other["findings"]["finding:derived:" + "d" * 24]["pins"]:
        pin["version"] = "v1"
    other["model"]["sections"][1]["resolved"]["reasons"] = [{"sentence": "Rewritten."}]
    other["model"]["sections"][0]["field"]["label"] = "Renamed"
    other["report"]["dispositions"].reverse()
    other["model"]["sections"].reverse()
    assert ro.normalize(other) == base


def test_behavior_changes_are_seen() -> None:
    base = ro.normalize(saved())
    changed = saved()
    changed["findings"][F1]["value"] = "11"
    changed["report"]["dispositions"][1]["code"] = "DEPENDENCY_INVALID"
    changed["findings"][F1]["pins"].append({"id": "demo.finding.extra", "origin": "assertion", "role": "input"})
    changed["model"]["sections"][0]["resolved"]["disposition"] = "computed_zero"
    paths = {d["path"]: d["change"] for d in ro.diff_records(base, ro.normalize(changed))}
    assert paths == {
        "rows/demo.rule.a/value": "changed",
        "rows/demo.rule.a/depends_on": "changed",
        "rows/demo.rule.b/code": "changed",
        "lines/demo.form.line-1/disposition": "changed",
    }


def test_removed_row_and_failure_outcome() -> None:
    base = ro.normalize(saved())
    fewer = saved()
    del fewer["report"]["dispositions"][1]
    removed = ro.diff_records(base, ro.normalize(fewer))
    assert {d["path"] for d in removed} == {"rows/demo.rule.b/disposition", "rows/demo.rule.b/code",
                                             "rows/demo.rule.b/missing", "rows/demo.rule.b/depends_on"}
    assert all(d["change"] == "removed" for d in removed)
    failed = ro.normalize({"outcome": "error", "error": "ValueError", "message": "at /Users/x/y v12"})  # envelope-scan: allow
    assert failed == {"format": ro.RECORD_FORMAT, "outcome": "error", "error": "ValueError"}
    refused = ro.normalize({"outcome": "refused", "error": "refusal", "message": "package v125 at /tmp/a"})
    assert refused["reason"] == "package v# at <path>"


def test_row_naming_an_unpublished_finding_is_an_error() -> None:
    broken = saved()
    del broken["findings"][F1]
    with pytest.raises(ValueError, match="not published"):
        ro.normalize(broken)


def test_allowlist_matches_and_reports_unused(tmp_path: Path) -> None:
    path = tmp_path / "allowed.json"
    path.write_text(json.dumps({"allowed": [
        {"list": "recorded/v83/*", "path": "rows/demo.rule.a/*", "reason": "rule a retired on purpose"},
        {"list": "demo/*", "path": "lines/*", "reason": "never used"},
    ]}))
    allowed = ro.load_allowed(path)
    diff = {"path": "rows/demo.rule.a/value", "change": "changed", "expected": "1", "actual": "2"}
    other = {"path": "rows/demo.rule.b/code", "change": "changed", "expected": "A", "actual": "B"}
    unexpected, unused = ro.classify({"recorded/v83/x": [diff, other], "recorded/v84/y": [diff]}, allowed)
    assert unexpected == {"recorded/v83/x": [other], "recorded/v84/y": [diff]}
    assert unused == [allowed[1]]
    report = ro.format_report(unexpected, unused)
    assert "rows/demo.rule.b/code" in report and "never used" in report


def test_allowlist_entry_needs_a_reason(tmp_path: Path) -> None:
    path = tmp_path / "allowed.json"
    path.write_text(json.dumps({"allowed": [{"list": "*", "path": "*", "reason": " "}]}))
    with pytest.raises(ValueError, match="reason"):
        ro.load_allowed(path)


def test_committed_allowlist_is_well_formed() -> None:
    ro.load_allowed()


def test_xz_dump_is_reproducible(tmp_path: Path) -> None:
    value = {"b": [1, 2], "a": {"c": "d"}}
    first, second = tmp_path / "1.json.xz", tmp_path / "2.json.xz"
    ro._dump_xz(first, value)
    ro._dump_xz(second, copy.deepcopy(value))
    assert first.read_bytes() == second.read_bytes()
    assert ro._load_xz(first) == value


def test_structured_values_lose_generated_ids_and_versions() -> None:
    def with_itemization(f1: str, version: str) -> dict[str, Any]:
        run = saved(f1=f1)
        run["findings"][f1]["value"] = {
            "rows": [{"finding_id": f1, "value": "5"}],
            "source_family": {"id": "demo.family", "version": version},
            "note": f"see {f1}",
        }
        return run

    record = ro.normalize(with_itemization(F1, "v3"))
    assert record["rows"]["demo.rule.a"]["value"] == {
        "rows": [{"finding_id": "finding~demo.sym.a", "value": "5"}],
        "source_family": {"id": "demo.family"},
        "note": "see finding~demo.sym.a",
    }
    assert ro.normalize(with_itemization("finding:derived:" + "f" * 24, "v1")) == record


def test_every_row_of_a_multi_row_rule_is_keyed_by_symbol() -> None:
    first = saved()
    rows = first["report"]["dispositions"]
    rows.append({"artifact_id": "demo.rule.b", "disposition": "published", "symbol": "demo.sym.b2",
                 "finding_id": F2, "act_id": ACT, "pins": []})
    record = ro.normalize(first)
    assert "demo.rule.b" not in record["rows"]
    assert {"demo.rule.b|None", "demo.rule.b|demo.sym.b2"} <= record["rows"].keys()
    rows.reverse()
    assert ro.normalize(first) == record


def test_materialize_pins_the_current_tree() -> None:
    person: dict[str, Any] = {"bundles": ["tax.us.2025.w2-vocabulary"], "acts": [
        {"act_id": "demo.genesis", "kind": "horizon-genesis", "payload": {
            "family": {"id": "tax.us.2025.w2"}, "scope": {"tax-year": "2025", "subject": "demo.primary"},
            "horizon_id": "demo.h0"}},
        {"act_id": "demo.assert", "kind": "assertion", "payload": {"finding": {
            "schema": "finding.v1", "id": "demo.finding", "fact_id": "rounding.convention|tax-year=2025",
            "value": "half_up", "basis": "attested", "evidence_ids": []}}},
    ]}
    acts = ro.materialize(person)
    assert [act["kind"] for act in acts] == [
        "bundle-adoption", "horizon-genesis", "assertion",
        "bundle-adoption", "assertion", "assertion", "package-adoption",
    ]
    assert [act["committed_against"] for act in acts] == [0, 1, 2, 3, 4, 5, 6]
    newest = max((ro.KERNEL_SCHEMAS).glob("finding.v*.schema.json"), key=lambda p: int(p.name.split(".v")[1].split(".")[0]))
    assert acts[2]["payload"]["finding"]["schema"] == newest.name.removesuffix(".schema.json")
    package = ro.current_package()
    assert acts[1]["payload"]["family"] == {
        "id": "tax.us.2025.w2",
        "version": next(m["version"] for m in package["members"] if m["id"] == "tax.us.2025.w2"),
    }
    assert acts[6]["payload"]["package"]["version"] == package["version"]
    assert person["acts"][0]["payload"]["family"] == {"id": "tax.us.2025.w2"}
    assert person["acts"][1]["payload"]["finding"]["schema"] == "finding.v1"
    with pytest.raises(ValueError, match="not a member"):
        ro.materialize({"bundles": ["demo.no-such-bundle"], "acts": []})


# Ids the committed fixtures may carry: synthetic person data, the product's
# own generated box 4 ids, and current-tree content ids.
ALLOWED_ID = re.compile(r"^(?:demo[.-]|f\.closure\.demo\.|f1099k\.|tax\.us\.2025\.)")
ID_KEYS = ("id", "act_id", "horizon_id", "predecessor", "evidence_id", "contribution_id", "finding_id")


def _ids(node: Any, key: str = "") -> list[str]:
    if isinstance(node, dict):
        return [found for k, v in node.items() for found in _ids(v, k)]
    if isinstance(node, list):
        return [found for item in node for found in _ids(item, key)]
    return [node] if isinstance(node, str) and key in ID_KEYS else []


@cache
def _fixture_text(path: Path) -> str:
    return lzma.decompress(path.read_bytes()).decode("utf-8")


DEPENDS_ON = re.compile(r'"depends_on":\[([^\]]*)\]')


def test_committed_fixtures_hold_no_local_paths_and_only_synthetic_ids() -> None:
    # envelope_scan cannot read inside the .xz files, so check them here.
    # The records are scanned as text: parsing 100 MB of JSON would cost
    # most of the fast-lane budget.
    for path in (ro.INPUTS, ro.RECORDS):
        text = _fixture_text(path)
        assert not ro.LOCAL_PATH.search(text), path.name
        assert "@" not in text, path.name
    inputs = json.loads(_fixture_text(ro.INPUTS))
    bad = sorted({i for i in _ids(inputs["pool"]) if not ALLOWED_ID.match(i)})
    assert not bad, bad[:10]
    refs = {
        ref.split(":", 1)[1].removeprefix("finding~")
        for listed in set(DEPENDS_ON.findall(_fixture_text(ro.RECORDS)))
        for ref in json.loads(f"[{listed}]")
    }
    assert refs
    bad = sorted(ref for ref in refs if not ALLOWED_ID.match(ref))
    assert not bad, bad[:10]
