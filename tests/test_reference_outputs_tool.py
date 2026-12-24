"""Stage 2B corpus review uses whole rows and exact declared names."""

from pathlib import Path
from typing import Any

import pytest

from tools import reference_outputs as ro


def report(before: ro.Json, after: ro.Json) -> ro.Json:
    changes = ro.diff_records(before, after)
    ro.classify_paths(before, after, changes, {
        "retired": {"demo.old"}, "added": {"demo.new"}, "pinned": {"demo.pin"},
    })
    result = ro.summary({"demo/example": changes})
    assert sum(sum(c.values()) for c in result["paths_by_rule"].values()) == len(changes)
    return result


def test_five_classes_and_before_after_values() -> None:
    row = {"symbol": "demo.same", "value": 1}
    result = report(
        {"rows": {"demo.a": row, "demo.old|demo.x": {"value": 1},
                  "demo.keep": {"depends_on": ["derived:finding~demo.old"], "value": 1}},
         "publications": {"demo.old": {"value": 1}}},
        {"rows": {"demo.b": row, "demo.new": {"value": 1},
                  "demo.keep": {"depends_on": ["assertion:demo.pin"], "value": 2}},
         "publications": {"demo.new": {"value": 1}}},
    )
    assert result["paths_by_rule"] == {
        "producer move": {"demo.a": 2, "demo.b": 2},
        "added": {"demo.new": 2}, "retired": {"demo.old": 2},
        "dependency change": {"demo.keep": 1}, "value change": {"demo.keep": 1},
    }
    assert [(d["path"], d["expected"], d["actual"]) for d in result["details"]] == [
        ("rows/demo.keep/depends_on", ["derived:finding~demo.old"], ["assertion:demo.pin"]),
        ("rows/demo.keep/value", 1, 2),
    ]


def test_move_pairs_once_and_requires_equal_fields_and_symbol() -> None:
    row = {"symbol": "demo.x", "value": 1}
    result = report({"rows": {"demo.a": row, "demo.b": row, "demo.c": row}},
                    {"rows": {"demo.d": row, "demo.e": dict(row, value=True),
                              "demo.f": dict(row, symbol="demo.y")}})
    assert result["paths_by_rule"]["producer move"] == {"demo.a": 2, "demo.d": 2}
    assert len(result["details"]) == 8


def test_partial_removal_and_undeclared_dependencies_are_values() -> None:
    result = report({"rows": {"demo.old": {"value": 1, "missing": ["demo.old"]}}},
                    {"rows": {"demo.old": {"missing": ["demo.unknown"]}}})
    assert result["paths_by_rule"]["value change"] == {"demo.old": 2}


def test_unclassified_path_fails() -> None:
    with pytest.raises(ValueError, match="unclassified path"):
        report({}, {"rows": {"demo.rule": {"unknown": 1}}})


def test_add_preserves_existing_pool_and_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inputs, records = tmp_path / "inputs.xz", tmp_path / "records.xz"
    monkeypatch.setattr(ro, "INPUTS", inputs)
    monkeypatch.setattr(ro, "RECORDS", records)
    act = {"act_id": "demo.act"}
    ro._dump_xz(inputs, {"format": ro.INPUT_FORMAT, "pool": [act],
                         "lists": {"demo/a": {"acts": [0], "bundles": []}}})
    existing: dict[str, Any] = {"demo/a": {"value": 1}}
    ro._dump_xz(records, {"format": ro.RECORD_FORMAT, "records": existing})
    monkeypatch.setattr(ro, "person_acts", lambda acts: {"acts": acts, "bundles": []})
    monkeypatch.setattr(ro, "_rerun", lambda person: {"value": len(person["acts"])})
    ro.add({"demo/b": [act, {"act_id": "demo.second"}]})
    assert ro._load_xz(inputs)["lists"]["demo/b"]["acts"] == [0, 1]
    assert ro.load_inputs(inputs)["demo/a"]["acts"] == [act]
    assert ro._load_xz(records)["records"] == {**existing, "demo/b": {"value": 2}}
    with pytest.raises(ValueError, match="new demo"):
        ro.add({"demo/a": []})


@pytest.mark.parametrize("path", ["run/unknown", "outcome/unknown", "unknown"])
def test_unknown_paths_fail_closed(path: str) -> None:
    with pytest.raises(ValueError, match="unclassified path"):
        ro.classify_paths({}, {}, [{"path": path}], {})


def test_run_outcome_and_multiset_publication_are_value_changes() -> None:
    old = [{"value": 1}, {"value": 1}]
    new = [{"value": 1}, {"value": 2}]
    result = report(
        {"outcome": "success", "run": {"current": True}, "publications": {"demo.multi": old}},
        {"outcome": "refused", "run": {"current": False}, "publications": {"demo.multi": new}},
    )
    assert result["paths_by_rule"]["value change"] == {"run/current": 1, "outcome": 1, "demo.multi": 1}
    assert [(d["path"], d["expected"], d["actual"]) for d in result["details"]] == [
        ("outcome", "success", "refused"), ("publications/demo.multi", old, new), ("run/current", True, False),
    ]


@pytest.fixture
def tiny_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    inputs, records = tmp_path / "inputs.xz", tmp_path / "records.xz"
    monkeypatch.setattr(ro, "INPUTS", inputs)
    monkeypatch.setattr(ro, "RECORDS", records)
    ro._dump_xz(inputs, {"format": ro.INPUT_FORMAT, "pool": [], "lists": {
        "demo/b": {"acts": [], "bundles": ["demo.bundle"]}, "demo/a": {"acts": [], "bundles": []},
    }})
    ro._dump_xz(records, {"format": ro.RECORD_FORMAT, "records": {"demo/b": {"value": 1}, "demo/a": {"value": 0}}})
    return inputs, records


def test_refresh_is_canonical_and_idempotent(tiny_corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    inputs, records = tiny_corpus
    original = inputs.read_bytes(), records.read_bytes()
    monkeypatch.setattr(ro, "_rerun", lambda person: {"value": len(person["bundles"])})
    ro.refresh(1)
    assert (inputs.read_bytes(), records.read_bytes()) == original
    monkeypatch.setattr(ro, "_rerun", lambda person: {"value": 2 * len(person["bundles"])})
    ro.refresh(1)
    expected = records.with_name("expected.xz")
    ro._dump_xz(expected, {"records": {"demo/b": {"value": 2}, "demo/a": {"value": 0}}, "format": ro.RECORD_FORMAT})
    assert inputs.read_bytes() == original[0]
    assert records.read_bytes() == expected.read_bytes() != original[1]


def test_add_stages_both_outputs_before_replacement(
    tiny_corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs, records = tiny_corpus
    original = inputs.read_bytes(), records.read_bytes()
    monkeypatch.setattr(ro, "person_acts", lambda acts: {"acts": acts, "bundles": []})
    monkeypatch.setattr(ro, "_rerun", lambda person: {"value": object()})
    with pytest.raises(TypeError, match="JSON serializable"):
        ro.add({"demo/c": []})
    assert (inputs.read_bytes(), records.read_bytes()) == original
    assert set(inputs.parent.iterdir()) == {inputs, records}


def test_materialize_can_leave_the_settings_to_the_package() -> None:
    person: dict[str, Any] = {"bundles": [], "acts": []}
    facts = [str(act["payload"].get("finding", {}).get("fact_id")) for act in ro.materialize(person)]
    assert [fact.partition("|")[0].rpartition(".")[2] for fact in facts if ".posture." in fact] == [
        "ordinary-defaults", "source-completeness",
    ]
    assert not any(".posture." in str(act) for act in ro.materialize(person, record_settings=False))


def test_materialize_appends_ordinary_defaults_posture_only_when_absent() -> None:
    without_posture = ro.materialize({"bundles": [], "acts": []})
    posture_acts = [
        act for act in without_posture
        if act["kind"] == "assertion"
        and str(act["payload"].get("finding", {}).get("fact_id", "")).startswith(
            "tax.us.2025.posture.ordinary-defaults|"
        )
    ]
    assert len(posture_acts) == 1
    assert posture_acts[0]["payload"]["finding"]["value"] == {
        "default": "off",
        "overrides": [
            {"scope": "f1098-statement", "value": "on"},
            {"scope": "f1099k-statement", "value": "on"},
            {"scope": "itemized-deductions", "value": "on"},
        ],
    }
    bundle_ids = [
        act["payload"]["bundle"]["id"]
        for act in without_posture
        if act["kind"] == "bundle-adoption"
    ]
    assert "tax.us.2025.workspace-posture.vocabulary" in bundle_ids

    own_posture = {
        "act_id": "demo.own.posture",
        "kind": "assertion",
        "payload": {
            "finding": {
                "schema": "finding.v1",
                "id": "demo.own.posture.finding",
                "fact_id": "tax.us.2025.posture.ordinary-defaults|tax-year=2025",
                "value": {"default": "on", "overrides": []},
                "basis": "attested",
                "evidence_ids": [],
            }
        },
    }
    with_posture = ro.materialize({
        "bundles": ["tax.us.2025.workspace-posture.vocabulary"],
        "acts": [own_posture],
    })
    posture_acts_2 = [
        act for act in with_posture
        if act["kind"] == "assertion"
        and str(act["payload"].get("finding", {}).get("fact_id", "")).startswith(
            "tax.us.2025.posture.ordinary-defaults|"
        )
    ]
    assert len(posture_acts_2) == 1
    assert posture_acts_2[0]["payload"]["finding"]["id"] == "demo.own.posture.finding"
    assert posture_acts_2[0]["payload"]["finding"]["value"] == {"default": "on", "overrides": []}
