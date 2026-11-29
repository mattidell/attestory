"""Probe sale-field collection and the attachment row boundary on demo acts."""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO))

from packages.derivation import live
from packages.derivation.live_session import _render_page
from packages.derivation.loader import DerivationSchemas
from packages.derivation.presentation_projection import PresentationModelError
from packages.derivation.publication_correspondence import matches_publication_act
from packages.kernel.facts import fact_id_for
from packages.kernel.schema_registry import SchemaValidationError
from tools import recorded_replay as rr
from tools.package_successor import build_successor, load_corpus

PREFIX = "demo.sale-amounts-once"
SALE = {"id": "tax.us.2025.f8949.no1099b-st-txn", "version": "v1"}
FAMILY = {"id": "tax.us.2025.f8949.no1099b-st", "version": "v1"}
MEMBER_AMOUNT = PREFIX + ".proceeds"
TOTAL = PREFIX + ".proceeds-total"
MEMBER_RULE = PREFIX + ".rule.proceeds"
TOTAL_RULE = PREFIX + ".rule.total"
ATTACHMENT = "tax.us.2025.rule.attachment.f8949"
SCALAR = SALE["id"] + ".proceeds"
BASELINE = "1aa46de4c"
SUBJECTS = [
    fact_id_for(SALE["id"], (("sale", f"demo.sfa.{PREFIX}.{suffix}.sale"), ("tax-year", "2025")))
    for suffix in ("first", "second")
]


def scratch_core(content: Path, releases: Path, *, loader_from: str) -> rr.ReplayCore:
    """A scratch core in ``content`` at the next unused core, registry and release version.

    The version is read from the published corpus when the probe runs, so a
    scratch package never shares an identity with a published one.
    """
    latest = max(
        int(path.stem.rsplit(".v", 1)[1]) for path in rr.CONTENT.glob("package.core-calculations.v*.json")
    )
    return replace(rr.resolve_core(f"v{latest + 1}"), content=content, releases=releases, loader_from=loader_from)


def next_version(corpus: dict[tuple[str, str], Any], citizen_id: str) -> str:
    """The next unused version of ``citizen_id`` in ``corpus``."""
    return f"v{max((int(version[1:]) for name, version in corpus if name == citizen_id), default=0) + 1}"


def successor(root: Path, *, amount_symbol: str = MEMBER_AMOUNT) -> rr.ReplayCore:
    """Add test-only result rules, leaving the published attachment unmodified."""
    base = rr.resolve_core("v109")
    content, releases = root / "content", root / "releases"
    copytree(base.content, content)
    copytree(base.releases, releases)
    candidate = scratch_core(content, releases, loader_from=base.version)
    corpus, _ = load_corpus(base.content)
    package = json.loads(base.package_path.read_bytes())
    rule = {
        "schema": "rule-artifact.v17", "version": "v1", "scope": package["scope"],
        "role": "computation", "requires": [], "pins": [], "when": True,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
    }
    sale_amount = {"op": "ref", "name": SALE["id"], "field": "proceeds"}
    member = {
        **rule, "id": MEMBER_RULE, "publishes": amount_symbol,
        "subject": SALE, "requires": [SALE["id"]],
        # This synthetic fault injection gives exactly one subject a block.
        "value": {
            "op": "choose",
            "when": {"op": "compare", "cmp": "eq", "left": sale_amount, "right": 123},
            "then": {"op": "block", "code": "DEPENDENCY_INVALID", "missing": [PREFIX + ".fault"]},
            "else": sale_amount,
        },
    }
    total = {
        **rule, "id": TOTAL_RULE, "publishes": TOTAL,
        "selection": {
            "mode": "exclusive_presence", "conflict": "refuse",
            "paths": [{
                "id": "sales",
                "activity": {"kind": "source_nonempty", "source_family": FAMILY, "member_fact_types": [SALE]},
                "reads_subject_results": [{"symbol": amount_symbol, "subject": SALE}],
                "requires": [], "pins": [], "when": True,
                "value": {"op": "add", "args": [
                    {"op": "collect", "name": amount_symbol, "source_set": FAMILY["id"]},
                ]},
            }],
            "default": {
                "id": "neither", "reads_subject_results": [], "requires": [], "pins": [],
                "when": {"op": "require_closed", "source_set": FAMILY["id"]}, "value": 0,
            },
            "refusal": {"code": "DEPENDENCY_INVALID", "missing": [PREFIX + ".conflict"], "pins": []},
        },
        "blocked": {"code": "SOURCE_SET_UNCLOSED", "missing": [FAMILY["id"]]},
    }
    rules = (member, total)
    edits = []
    for body in rules:
        pin = {key: body[key] for key in ("id", "version", "schema", "role")}
        corpus[(body["id"], body["version"])] = body
        (content / f"{body['id']}.json").write_text(json.dumps(body), encoding="utf-8")
        edits.append({"op": "add", "new": pin})

    result = build_successor(
        package, (base.content / f"published-packages.{base.registry}.json").read_bytes(),
        json.loads(base.release_path.read_bytes()), corpus,
        {
            "package_version": candidate.version, "release_version": candidate.release_version,
            "members": edits, "entrypoints": [{"op": "add", "value": {"id": total["id"], "version": "v1"}}],
        },
    )
    candidate.package_path.write_bytes(result.package)
    (content / f"published-packages.{candidate.registry}.json").write_bytes(result.registry)
    candidate.release_path.write_bytes(result.release)
    return candidate


def sales(first_proceeds: int, *, first_row: int | None, second_row: int | None = 3300) -> rr.Acts:
    h = rr._get_harness()
    acts = h.sale(h.opened(), "no1099b", "st", proceeds=first_proceeds, basis=4000,
                  rows={"proceeds": first_row}, tag=PREFIX + ".first")
    acts = h.sale(acts, "no1099b", "st", proceeds=3300, basis=5000,
                  rows={"proceeds": second_row}, tag=PREFIX + ".second")
    return h.answer(acts, **h.honest({"no1099b"}, loss=True))


def run(core: rr.ReplayCore, acts: rr.Acts, case: str, *, render_page: bool = False) -> dict[str, Any]:
    h = rr._get_harness()
    run_id = f"{PREFIX}.{case}"
    with h.loader_entries(core), TemporaryDirectory() as output:
        finished = h._finish(
            acts, package_path=core.package_path, package_version=core.version,
            release_path=core.release_path, release_version=core.release_version, note=run_id,
        )
        finished = h._handover(finished, surface=core.surface(), reconfirm=True)
        workspace = h.WorkspaceCapability(Path(output) / "L")
        outcome = h.live_coordinate_run(
            workspace, repo_root=REPO, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
            scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id=run_id,
            governance_pins=[], surface=core.surface(), output_name="out.json",
        )
        assert outcome.refusal is None, outcome.refusal
        assert outcome.publications is not None and outcome.output_path is not None
        assert outcome.presentation_path is not None
        report = json.loads(outcome.output_path.read_bytes())
        model = json.loads(outcome.presentation_path.read_bytes())
        act_ids = {
            row["finding_id"]: row["act_id"] for row in report["dispositions"]
            if row["disposition"] == "published" and "act_id" in row
        }
        findings = {}
        for publication in outcome.publications:
            finding = publication.finding
            assert finding["id"] not in findings
            if finding["id"] in act_ids:
                assert matches_publication_act(finding, publication.act, run_id, act_ids[finding["id"]])
            else:
                assert publication.act["finding"] == finding
            findings[finding["id"]] = finding
        result = {"findings": findings, "report": report, "model": model}
        if render_page:
            page_path = outcome.presentation_path.with_name("page.html")
            page_path.write_bytes(_render_page(REPO, workspace, outcome.presentation_path))
            result["page"] = page_path.read_text(encoding="utf-8")
        return result


def amount_findings(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in result["findings"].values() if f["symbol"].startswith(MEMBER_AMOUNT + "|")]


def published_total(result: dict[str, Any], expected_amounts: list[int]) -> None:
    amounts = amount_findings(result)
    assert [Decimal(f["value"]) for f in amounts] == expected_amounts
    rows = [row for row in result["report"]["dispositions"] if row.get("symbol") == TOTAL]
    assert len(rows) == 1 and rows[0]["disposition"] == "published"
    total, = (f for f in result["findings"].values() if f["symbol"] == TOTAL)
    assert Decimal(total["value"]) == sum(expected_amounts)
    actual = [pin for pin in total["pins"] if pin.get("origin") == "derived"]
    expected = [
        {"role": "input", "id": f["id"], "version": f["version"], "origin": "derived"}
        for f in sorted(amounts, key=lambda f: f["id"])
    ]
    assert actual == expected
    for amount in amounts:
        source = [pin for pin in amount["pins"] if pin["role"] == "input"]
        assert len(source) == 1 and source[0]["origin"] == "assertion"
    if actual:
        assert total["schema"] == "derived-finding.v3"


def compare_positive(before: dict[str, Any], after: dict[str, Any]) -> int:
    """Name the precise new ledger rows and preserve observable return outcomes."""
    def ledger(result: dict[str, Any], probe: bool) -> list[tuple[Any, ...]]:
        return [
            (row["artifact_id"], row.get("symbol"), row["disposition"], row.get("code"), tuple(row.get("missing", [])))
            for row in result["report"]["dispositions"]
            if row["artifact_id"].startswith(PREFIX + ".") == probe
        ]

    def page(result: dict[str, Any]) -> list[tuple[Any, ...]]:
        return [
            (item["id"], resolved["disposition"], resolved.get("value"), resolved.get("activeCodes"))
            for section in ("sections", "attachments") for item in result["model"][section]
            for resolved in [item["resolved"]]
        ]

    assert page(before) == page(after)
    assert Counter(ledger(before, False)) == Counter(ledger(after, False))
    assert ledger(before, True) == []
    assert ledger(after, True) == [
        *((MEMBER_RULE, f"{MEMBER_AMOUNT}|{subject}", "published", None, ()) for subject in SUBJECTS),
        (TOTAL_RULE, TOTAL, "published", None, ()),
    ]
    return int(ledger(before, True) != ledger(after, True))


def proceeds_rows(finding: dict[str, Any], expected_values: list[int]) -> list[dict[str, Any]]:
    part, = (part for part in finding["value"]["itemizations"] if part["part_id"] == "box-c-proceeds")
    row_set, = part["row_sets"]
    assert [Decimal(row["value"]) for row in row_set["rows"]] == expected_values, row_set["rows"]
    assert Decimal(row_set["row_sum"]) == sum(expected_values)
    return row_set["rows"]


def checked_attachment(result: dict[str, Any], expected_values: list[int]) -> None:
    row, = (r for r in result["report"]["dispositions"] if r["artifact_id"] == ATTACHMENT)
    assert row["disposition"] == "published", (row["disposition"], row.get("code"), row.get("missing"))
    records = proceeds_rows(result["findings"][row["finding_id"]], expected_values)
    assert {row["finding_id"] for row in records}.isdisjoint(f["id"] for f in amount_findings(result))


def same_symbol_control(root: Path) -> str:
    """Try the existing positive row shape with the per-sale producer's bare name."""
    core = successor(root, amount_symbol=SCALAR)
    projector = live.build_presentation_model
    seen = {}

    def observe(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return projector(**kwargs)

    with patch.object(live, "build_presentation_model", observe):
        try:
            run(core, sales(2100, first_row=None, second_row=None), "same-symbol")
        except PresentationModelError as exc:
            dispositions = seen["dispositions"]
            row, = (r for r in dispositions if r["artifact_id"] == ATTACHMENT)
            pubs = {pub.finding["id"]: pub for pub in seen["publications"]}
            attachment = pubs[row["finding_id"]]
            assert matches_publication_act(attachment.finding, attachment.act, seen["run_id"], row["act_id"])
            itemized = proceeds_rows(attachment.finding, [2100, 3300])
            ids = {r["finding_id"] for r in itemized}
            assert len(ids) == 2
            assert all(pubs[fid].finding["symbol"].startswith(SCALAR + "|") for fid in ids)
            assert all(any(p["id"] == fid and p.get("origin") == "assertion" for p in attachment.finding["pins"])
                       for fid in ids)
            assert any(str(exc) == f"citation lineage references unrecorded finding {fid!r}" for fid in ids)
            return "derived rows total; attachment pins label them assertion; citation resolution rejects them"
        else:
            raise AssertionError("same-name derived row unexpectedly reached the saved presentation")


def rejects_derived_itemization() -> list[str]:
    """Exercise both known attachment row constructors at their schema boundary."""
    schemas = DerivationSchemas()
    attachment = json.loads((rr.CONTENT / "attachment.f8949.v7.json").read_bytes())
    schemas.validate_declared(attachment)
    part, = (part for part in attachment["itemizations"] if part["part_id"] == "box-c-proceeds")
    originals = part["row_sets"]
    alternatives = {
        "collect-field": {**originals[0]["rows"], "field": "proceeds"},
        "enumerate-published": {"op": "enumerate_published", "fact_type": {"id": MEMBER_AMOUNT, "version": "v1"}},
    }
    rejected = []
    # v10 and v11 use the same positive-row shape as v8. v12 has a different
    # itemization wrapper, so use its row_set definition directly for that case.
    from jsonschema import Draft202012Validator

    for version in ("v8", "v10", "v11", "v12"):
        schema = schemas.get(f"attachment-rule.{version}")
        validate_row = Draft202012Validator(schema).evolve(schema={"$ref": "#/$defs/row_set"})
        validate_row.validate(originals[0])
        for name, replacement in alternatives.items():
            row = {**originals[0], "rows": replacement}
            assert not validate_row.is_valid(row), (version, name)
            if version == "v8":
                changed = deepcopy(attachment)
                target, = (p for p in changed["itemizations"] if p["part_id"] == "box-c-proceeds")
                target["row_sets"][0] = row
                try:
                    schemas.validate_declared(changed)
                except SchemaValidationError:
                    pass
                else:
                    raise AssertionError(name)
            rejected.append(f"{version}/{name}")
    return rejected


def exercise(root: Path) -> dict[str, Any]:
    core = successor(root / "separate-symbol")
    valid = sales(2100, first_row=2100)
    baseline = {version: run(rr.resolve_core(version), valid, "valid") for version in ("v108", "v109")}
    for result in baseline.values():
        checked_attachment(result, [2100, 3300])
        assert not amount_findings(result)
        assert all(f["symbol"] != TOTAL for f in result["findings"].values())
    positive = run(core, valid, "valid")
    published_total(positive, [2100, 3300])
    checked_attachment(positive, [2100, 3300])
    changed = compare_positive(baseline["v109"], positive)
    assert changed == 1

    missing = run(core, sales(2100, first_row=None), "missing-row")
    published_total(missing, [2100, 3300])
    row, = (r for r in missing["report"]["dispositions"] if r["artifact_id"] == ATTACHMENT)
    assert (row["disposition"], row["code"]) == ("blocked", "DEPENDENCY_ABSENT")

    blocked = run(core, sales(123, first_row=123), "blocked-subject")
    blocked_amount, = (r for r in blocked["report"]["dispositions"]
                       if r.get("symbol", "").startswith(MEMBER_AMOUNT + "|") and r["disposition"] == "blocked")
    assert blocked_amount["missing"] == [PREFIX + ".fault"]
    blocked_total, = (r for r in blocked["report"]["dispositions"] if r["artifact_id"] == TOTAL_RULE)
    assert (blocked_total["disposition"], blocked_total["code"], blocked_total["missing"]) == (
        "blocked", "DEPENDENCY_INVALID", [blocked_amount["symbol"].partition("|")[2]],
    )
    assert [Decimal(f["value"]) for f in amount_findings(blocked)] == [3300]
    assert all(f["symbol"] != TOTAL for f in blocked["findings"].values())
    checked_attachment(blocked, [123, 3300])
    return {
        "baseline_cores": list(baseline), "baseline_probe_outcomes": {"success": len(baseline), "error": 0},
        "baseline_probe_error_keys": [], "scratch_core": core.version, "changed_paired_probe_lists": changed,
        "derived_proceeds": [2100, 3300], "derived_total": 5400,
        "missing_scalar_attachment_code": row["code"], "blocked_subject_total_code": blocked_total["code"],
        "rejected_attachment_row_forms": rejects_derived_itemization(),
        "same_symbol_control": same_symbol_control(root / "same-symbol"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    subprocess.run(["git", "merge-base", "--is-ancestor", BASELINE, "HEAD"],
                   cwd=REPO, check=True, timeout=15)
    with TemporaryDirectory(prefix="sale-amounts-collection-") as scratch:
        print(json.dumps(exercise(Path(scratch)), indent=2))


if __name__ == "__main__":
    main()
