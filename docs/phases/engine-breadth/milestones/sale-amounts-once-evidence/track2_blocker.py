"""Prove derived Box C subtotals keep the Schedule D validation gate."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from shutil import copytree
import subprocess
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from collection_probe import ATTACHMENT, FAMILY, REPO, SALE, next_version, run, scratch_core
from packages.derivation.runner import _Run
from track1_probe import BASELINE_REF, row_for
from tools import recorded_replay as rr
from tools.package_successor import build_successor, load_corpus

Json = dict[str, Any]
PREFIX = "tax.us.2025."
LINE = PREFIX + "rule.schedule-d-line3"
VALIDATION = FAMILY["id"] + ".member-validation"
COLUMNS = (
    ("proceeds", "proceeds"), ("basis", "basis"), ("adjustment", "wash_disallowed"),
)


def scratch_successor(base: rr.ReplayCore, root: Path) -> rr.ReplayCore:
    content, releases = root / "content", root / "releases"
    copytree(base.content, content)
    copytree(base.releases, releases)
    scratch = scratch_core(content, releases, loader_from=base.version)
    corpus, _ = load_corpus(base.content)
    package = json.loads(base.package_path.read_bytes())
    registry_path = base.content / f"published-packages.{base.registry}.json"
    for path in (base.package_path, registry_path, base.release_path):
        relative = path.relative_to(REPO)
        assert path.read_bytes() == subprocess.check_output(
            ["git", "show", f"{BASELINE_REF}:{relative}"], cwd=REPO, timeout=15,
        )

    edits: list[Json] = []
    entrypoints: list[Json] = []

    def install(body: Json, role: str, old_version: str | None = None) -> None:
        ref = {key: body[key] for key in ("id", "version")}
        new = {**ref, "schema": body["schema"], "role": role}
        if old_version is None:
            edits.append({"op": "add", "new": new})
        else:
            old = next(
                pin for pin in package["members"]
                if pin["id"] == body["id"] and pin["version"] == old_version
            )
            edits.append({"op": "replace", "old": old, "new": new})
            old_ref = {"id": body["id"], "version": old_version}
            if old_ref in package["entrypoints"]:
                entrypoints.append({"op": "replace", "old": old_ref, "new": ref})
        corpus[(body["id"], body["version"])] = body
        (content / f"{body['id']}.{body['version']}.json").write_text(
            json.dumps(body), encoding="utf-8",
        )

    common = {"schema": "rule-artifact.v17", "scope": package["scope"],
              "role": "computation", "requires": [], "pins": [], "when": True}
    closed = {"op": "require_closed", "source_set": FAMILY["id"]}
    attachment = deepcopy(corpus[(ATTACHMENT, "v7")])
    attachment.update(schema="attachment-rule.v13", version=next_version(corpus, ATTACHMENT))
    attachment.setdefault("accounts_for", []).append(
        {"relationship": "itemizes_members", "family": FAMILY},
    )
    for column, field in COLUMNS:
        symbol = f"demo.track2.box-c.{column}"
        publisher = {"id": f"demo.track2.rule.box-c.{column}", "version": "v1"}
        install({
            **common, **publisher, "publishes": symbol, "subject": SALE,
            "requires": [SALE["id"]], "value": {"op": "ref", "name": SALE["id"], "field": field},
            "blocked": {"code": "DEPENDENCY_ABSENT", "missing": [SALE["id"]]},
        }, "computation")
        total_symbol = f"{FAMILY['id']}-{column}-subtotal"
        subtotal_id = f"{PREFIX}rule.f8949-no1099b-st-{column}-subtotal"
        install({
            **common, "id": subtotal_id, "version": next_version(corpus, subtotal_id),
            "publishes": total_symbol,
            "selection": {
                "mode": "exclusive_presence", "conflict": "refuse",
                "paths": [{
                    "id": "sales", "requires": [], "pins": [], "when": closed,
                    "activity": {"kind": "source_nonempty", "source_family": FAMILY, "member_fact_types": [SALE]},
                    "reads_subject_results": [{"symbol": symbol, "subject": SALE}],
                    "value": {"op": "add", "args": [{"op": "collect", "name": symbol, "source_set": FAMILY["id"]}]},
                }],
                "default": {"id": "neither", "reads_subject_results": [], "requires": [], "pins": [],
                            "when": closed, "value": 0},
                "refusal": {"code": "DEPENDENCY_INVALID", "missing": [FAMILY["id"]], "pins": []},
            },
            "blocked": {"code": "SOURCE_SET_UNCLOSED", "missing": [FAMILY["id"]]},
        }, "computation", "v2")
        part = next(p for p in attachment["itemizations"] if p["part_id"] == f"box-c-{column}")
        part["authority"]["source_family"] = FAMILY
        part["row_sets"][0]["rows"] = {
            "op": "collect_subject_results", "source_family": FAMILY, "subject": SALE,
            "publisher": publisher, "symbol": symbol,
        }

    line = deepcopy(corpus[(LINE, "v3")])
    line.update(version=next_version(corpus, LINE), when=closed, requires=[
        requirement for requirement in line["requires"] if not requirement.endswith(".amounts-check")
    ])
    line.pop("notes", None)
    install(line, "computation", "v3")
    install(attachment, "attachment-rule", "v7")

    successor = build_successor(
        package, registry_path.read_bytes(), json.loads(base.release_path.read_bytes()), corpus,
        {
            "package_version": scratch.version, "release_version": scratch.release_version,
            "schema": "artifact-package.v46",
            "members": edits, "entrypoints": entrypoints,
            "admitted_schemas": [{"op": "add", "value": "attachment-rule.v13"}],
        },
    )
    scratch.package_path.write_bytes(successor.package)
    (content / f"published-packages.{scratch.registry}.json").write_bytes(successor.registry)
    scratch.release_path.write_bytes(successor.release)
    return scratch


def line_outcome(result: Json) -> tuple[str, str | None, str | None]:
    row = row_for(result, LINE)
    finding = result["findings"].get(row.get("finding_id"), {})
    return row["disposition"], row.get("code"), finding.get("value")


def main() -> None:
    harness = rr._get_harness()
    base = rr.resolve_core("v109")
    with TemporaryDirectory() as directory:
        scratch = scratch_successor(base, Path(directory))
        outcomes = {}
        for label, wash in (("valid", 20), ("invalid", 1100)):
            acts = harness.sale(
                harness.opened(), "no1099b", "st", proceeds=1000, basis=2000, wash=wash,
                tag=f"demo.track2.{label}", rows={"adjustment": wash},
            )
            acts = harness.answer(acts, **harness.honest({"no1099b"}, loss=True))
            companion_families = {f"{FAMILY['id']}-{column}" for column, _ in COLUMNS}
            sale_only = harness.renumber([
                act for act in acts if act["payload"].get("family", {}).get("id") not in companion_families
                or act["kind"] != "member-transition"
            ])
            before = run(base, acts, f"track2.{label}")
            after = run(scratch, sale_only, f"track2.{label}")
            agreement = row_for(before, f"{PREFIX}rule.f8949.no1099b-st-txn.amounts-agree")
            assert before["findings"][agreement["finding_id"]]["value"] == "agree"
            outcomes[label] = [line_outcome(before), line_outcome(after)]
            if label == "invalid":
                for result in (before, after):
                    validation = row_for(result, VALIDATION + ".synthesized")
                    assert (validation["disposition"], validation["code"], validation["missing"]) == (
                        "blocked", "DEPENDENCY_INVALID", ["ADJUSTMENT_EXCEEDS_LOSS"],
                    )
                    assert row_for(result, ATTACHMENT)["disposition"] == "blocked"
                invalid_sale = sale_only
            else:
                validation = row_for(after, VALIDATION + ".synthesized")
                for column, _ in COLUMNS:
                    row = row_for(after, f"demo.track2.rule.box-c.{column}")
                    finding = after["findings"][row["finding_id"]]
                    assert {"role": "composition", "id": validation["finding_id"], "version": "v2"} in finding["pins"]

        original_init = _Run.__init__

        def remove_gate(state: _Run, context: Any, schemas: Any) -> None:
            rules = []
            removed = []
            for rule in context.rules:
                if rule["id"].startswith("demo.track2.rule.box-c."):
                    assert VALIDATION in rule["requires"]
                    removed.append(rule["id"].removeprefix("demo.track2.rule.box-c."))
                    rule = {**rule, "requires": [name for name in rule["requires"] if name != VALIDATION]}
                if rule.get("publishes") in {f"{FAMILY['id']}-{column}-subtotal" for column, _ in COLUMNS}:
                    assert rule["validation_requires"] == [VALIDATION]
                    rule = {**rule, "validation_requires": []}
                rules.append(rule)
            assert sorted(removed) == sorted(column for column, _ in COLUMNS)
            context.rules[:] = rules
            original_init(state, context, schemas)

        with patch.object(_Run, "__init__", remove_gate):
            bypassed = run(scratch, invalid_sale, "track2.removed-validation")
        assert line_outcome(bypassed) == ("published", None, "100")
        assert row_for(bypassed, VALIDATION + ".synthesized")["missing"] == ["ADJUSTMENT_EXCEEDS_LOSS"]
        assert row_for(bypassed, ATTACHMENT)["disposition"] == "blocked"
    assert outcomes == {
        "valid": [("published", None, "-980"), ("published", None, "-980")],
        "invalid": [("blocked", "DEPENDENCY_ABSENT", None)] * 2,
    }
    assert all(before == after for before, after in outcomes.values())
    print(json.dumps(outcomes, indent=2))


if __name__ == "__main__":
    main()
