"""Live proof of derived attachment rows on a synthetic successor."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from shutil import copytree
import subprocess
from tempfile import TemporaryDirectory
from typing import Any, Callable
from unittest.mock import patch

from collection_probe import (
    ATTACHMENT, FAMILY, MEMBER_AMOUNT, MEMBER_RULE, PREFIX, REPO, SALE, SCALAR, SUBJECTS, TOTAL, TOTAL_RULE,
    amount_findings, checked_attachment, published_total, run, sales,
)
from packages.derivation import live
from packages.derivation.presentation_projection import PresentationModelError
from packages.derivation.publication_correspondence import matches_publication_act
from packages.derivation.runner import Publication, _Run, _content_id, _sorted_pins, derived_finding_id
from tools import recorded_replay as rr
from tools.package_successor import SuccessorError, build_successor, load_corpus

DEMO_ATTACHMENT = PREFIX + ".attachment"
DEMO_SYMBOL = PREFIX + ".attachment-result"
BASELINE_REF = "1aa46de4c21ef9a34edbd9e8d7d6d17f39e94a9d"
JsonObject = dict[str, Any]


def successor(
    root: Path,
    *,
    mutate: Callable[[JsonObject, JsonObject, JsonObject], None] | None = None,
) -> rr.ReplayCore:
    base = rr.resolve_core("v109")
    content, releases = root / "content", root / "releases"
    copytree(base.content, content)
    copytree(base.releases, releases)
    candidate = rr.ReplayCore("v111", "v108", "v108", content, releases, loader_from=base.version)
    corpus, _ = load_corpus(base.content)
    package = json.loads(base.package_path.read_bytes())
    rule = {
        "schema": "rule-artifact.v17", "version": "v1", "scope": package["scope"],
        "role": "computation", "requires": [], "pins": [], "when": True,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
    }
    sale_amount = {"op": "ref", "name": SALE["id"], "field": "proceeds"}
    member = {
        **rule, "id": MEMBER_RULE, "publishes": MEMBER_AMOUNT,
        "subject": SALE, "requires": [SALE["id"]],
        "when": {"op": "compare", "cmp": "ne", "left": sale_amount, "right": 124},
        "value": {
            "op": "choose",
            "when": {"op": "compare", "cmp": "eq", "left": sale_amount, "right": 123},
            "then": {"op": "block", "code": "DEPENDENCY_INVALID", "missing": [PREFIX + ".fault"]},
            "else": sale_amount,
        },
    }
    closed = {"op": "require_closed", "source_set": FAMILY["id"]}
    total = {
        **rule, "id": TOTAL_RULE, "publishes": TOTAL,
        "selection": {
            "mode": "exclusive_presence", "conflict": "refuse",
            "paths": [{
                "id": "sales",
                "activity": {"kind": "source_nonempty", "source_family": FAMILY, "member_fact_types": [SALE]},
                "reads_subject_results": [{"symbol": MEMBER_AMOUNT, "subject": SALE}],
                "requires": [], "pins": [], "when": closed,
                "value": {"op": "add", "args": [
                    {"op": "collect", "name": MEMBER_AMOUNT, "source_set": FAMILY["id"]},
                ]},
            }],
            "default": {
                "id": "neither", "reads_subject_results": [], "requires": [], "pins": [],
                "when": deepcopy(closed), "value": 0,
            },
            "refusal": {"code": "DEPENDENCY_INVALID", "missing": [PREFIX + ".conflict"], "pins": []},
        },
        "blocked": {"code": "SOURCE_SET_UNCLOSED", "missing": [FAMILY["id"]]},
    }
    incumbent = corpus[(ATTACHMENT, "v7")]
    part = deepcopy(next(p for p in incumbent["itemizations"] if p["part_id"] == "box-c-proceeds"))
    part["authority"]["source_family"] = FAMILY
    part["row_sets"] = [{"subtotal_symbol": TOTAL, "rows": {
        "op": "collect_subject_results", "source_family": FAMILY, "subject": SALE,
        "publisher": {"id": MEMBER_RULE, "version": "v1"}, "symbol": MEMBER_AMOUNT,
    }}]
    part["tie_out"].update(line_symbol=TOTAL, positive_subtotals=[TOTAL])
    attachment = {
        **incumbent,
        "id": DEMO_ATTACHMENT, "schema": "attachment-rule.v13", "version": "v1",
        "title": "Demo Form 8949 Box C proceeds", "publishes": DEMO_SYMBOL,
        "requirement": {**incumbent["requirement"], "subtotals": [
            TOTAL, "tax.us.2025.f8949.no1099b-st-count",
        ]},
        "itemizations": [part],
        "accounts_for": [
            {"relationship": relationship, "family": FAMILY}
            for relationship in ("itemizes_members", "reads_subtotal")
        ],
    }
    if mutate is not None:
        mutate(member, total, attachment)
    edits = []
    for body, role in ((member, "computation"), (total, "computation"), (attachment, "attachment-rule")):
        pin = {key: body[key] for key in ("id", "version", "schema")}
        pin["role"] = role
        corpus[(body["id"], body["version"])] = body
        (content / f"{body['id']}.json").write_text(json.dumps(body), encoding="utf-8")
        edits.append({"op": "add", "new": pin})
    result = build_successor(
        package, (base.content / f"published-packages.{base.registry}.json").read_bytes(),
        json.loads(base.release_path.read_bytes()), corpus,
        {
            "package_version": candidate.version, "release_version": candidate.release_version,
            "schema": "artifact-package.v46", "members": edits,
            "admitted_schemas": [{"op": "add", "value": attachment["schema"]}],
            "entrypoints": [
                {"op": "add", "value": {"id": citizen["id"], "version": "v1"}}
                for citizen in (total, attachment)
            ],
        },
    )
    candidate.package_path.write_bytes(result.package)
    (content / f"published-packages.{candidate.registry}.json").write_bytes(result.registry)
    candidate.release_path.write_bytes(result.release)
    return candidate


def row_for(result: JsonObject, artifact: str) -> JsonObject:
    row, = (row for row in result["report"]["dispositions"] if row["artifact_id"] == artifact)
    return row


def check_attachment(result: JsonObject, values: list[int]) -> None:
    published_total(result, values)
    attachment = result["findings"][row_for(result, DEMO_ATTACHMENT)["finding_id"]]
    part, = attachment["value"]["itemizations"]
    row_set, = part["row_sets"]
    findings = amount_findings(result)
    ordered = sorted(findings, key=lambda finding: finding["symbol"])
    assert row_set["rows"] == [
        {"finding_id": finding["id"], "value": str(value)}
        for finding, value in zip(ordered, values, strict=True)
    ]
    assert Decimal(row_set["row_sum"]) == sum(values)
    assert Decimal(part["tie_out"]["line_value"]) == sum(values)
    for finding in ordered:
        assert {"role": "input", "id": finding["id"], "version": "v2", "origin": "derived"} in attachment["pins"]
    group, = (group for group in result["model"]["citationGroups"] if group["id"] == DEMO_ATTACHMENT)
    citation_part, = group["parts"]
    assert citation_part["tieOutText"] == f"Reported subtotal: {sum(values)}"
    sources = sorted(
        (pin["id"], pin["version"]) for finding in ordered for pin in finding["pins"]
        if pin.get("origin") == "assertion" and pin.get("role") == "input"
    )
    assert [(site["pinId"], site["pinVersion"]) for site in citation_part["citationSites"]] == sources
    assert len(sources) == len(values)


def ledger_rows(result: JsonObject) -> list[tuple[Any, ...]]:
    return [
        (row["artifact_id"], row.get("symbol"), row["disposition"], row.get("code"), tuple(row.get("missing", [])))
        for row in result["report"]["dispositions"]
    ]


def compare_added_outputs(before: JsonObject, after: JsonObject) -> bool:
    def page_outcomes(result: JsonObject, field: str) -> list[tuple[Any, ...]]:
        return [
            (item["id"], resolved["disposition"], resolved.get("value"), resolved.get("activeCodes"))
            for item in result["model"][field] for resolved in [item["resolved"]]
        ]

    expected = [
        *((MEMBER_RULE, f"{MEMBER_AMOUNT}|{subject}", "published", None, ()) for subject in SUBJECTS),
        (TOTAL_RULE, TOTAL, "published", None, ()),
        (DEMO_ATTACHMENT, DEMO_SYMBOL, "published", None, ()),
    ]
    old, new = ledger_rows(before), ledger_rows(after)
    additions = [row for row in new if row[0].startswith(PREFIX + ".")]
    assert additions == expected
    assert Counter(row for row in new if row not in additions) == Counter(old)
    assert page_outcomes(before, "sections") == page_outcomes(after, "sections")
    attachments = page_outcomes(after, "attachments")
    assert [entry for entry in attachments if entry[0] != DEMO_ATTACHMENT] == page_outcomes(before, "attachments")
    assert [entry for entry in attachments if entry[0] == DEMO_ATTACHMENT] == [
        (DEMO_ATTACHMENT, "published", None, []),
    ]
    assert [group["id"] for group in after["model"]["citationGroups"]] == sorted([
        *(group["id"] for group in before["model"]["citationGroups"]), DEMO_ATTACHMENT,
    ])
    return bool(additions)


def check_replay_controls(before: JsonObject, after: JsonObject) -> list[str]:
    controls = ["missing-addition", "duplicate-addition", "reordered-addition", "changed-incumbent"]
    for mode in controls:
        changed = deepcopy(after)
        rows = changed["report"]["dispositions"]
        indexes = [index for index, row in enumerate(rows) if row["artifact_id"].startswith(PREFIX + ".")]
        if mode == "missing-addition":
            rows.pop(indexes[-1])
        elif mode == "duplicate-addition":
            rows.append(deepcopy(rows[indexes[-1]]))
        elif mode == "reordered-addition":
            first, second = indexes[:2]
            rows[first], rows[second] = rows[second], rows[first]
        else:
            next(row for row in rows if row["artifact_id"] == ATTACHMENT)["disposition"] = "inapplicable"
        try:
            compare_added_outputs(before, changed)
        except AssertionError:
            continue
        raise AssertionError(f"replay accepted {mode} control")
    return controls


def replace_sale(acts: rr.Acts, proceeds: int) -> tuple[rr.Acts, str]:
    h = rr._get_harness()
    corrected_id = PREFIX + ".corrected"
    source, = (
        act["payload"]["member"]["finding"] for act in acts
        if act["kind"] == "member-transition"
        and (act["payload"]["member"].get("finding") or {}).get("fact_id") == SUBJECTS[0]
    )
    corrected = deepcopy(acts)
    h._add(corrected, "assertion", {"finding": h._attested(
        corrected_id, SUBJECTS[0], {**source["value"], "proceeds": proceeds},
    )})
    return h.renumber(corrected), corrected_id


def duplicate_subject(run_state: Any, finding: JsonObject, *, rule_id: str) -> None:
    record = _RECORD_PUBLICATION
    record(run_state, finding, rule_id=rule_id)
    if finding["symbol"] == f"{MEMBER_AMOUNT}|{SUBJECTS[0]}":
        duplicate = {**finding, "value": "125"}
        duplicate["id"] = derived_finding_id(duplicate)
        record(run_state, duplicate, rule_id=rule_id)


_RECORD_PUBLICATION = _Run._record_derived_publication


def check_coverage_block(result: JsonObject) -> None:
    for rule in (TOTAL_RULE, DEMO_ATTACHMENT):
        row = row_for(result, rule)
        assert (row["disposition"], row["code"], row["missing"]) == (
            "blocked", "DEPENDENCY_INVALID", [SUBJECTS[0]],
        )
    assert {TOTAL, DEMO_SYMBOL}.isdisjoint(f["symbol"] for f in result["findings"].values())


def rehash_publication(
    publication: Publication, disposition: JsonObject, *, finding_id: str | None = None,
) -> str:
    finding = publication.finding
    finding["id"] = finding_id if finding_id is not None else derived_finding_id(finding)
    publication.act["finding"] = finding
    disposition.update(finding_id=finding["id"], act_id=_content_id("act:publication:", publication.act))
    return finding["id"]


def replace_pin(pins: list[JsonObject], previous: str, replacement: str) -> None:
    for pin in pins:
        if pin["id"] == previous:
            pin["id"] = replacement
    pins[:] = _sorted_pins(pins)


def forge_row_id(poisoned: JsonObject, amount_id: str, attachment: Publication, rows: list[JsonObject]) -> None:
    publications = poisoned["publications"]
    ledger = {row["finding_id"]: row for row in poisoned["dispositions"] if "finding_id" in row}
    amount = next(p for p in publications if p.finding["id"] == amount_id)
    subtotal = next(p for p in publications if p.finding["symbol"] == TOTAL)
    forged_id = derived_finding_id({**amount.finding, "value": "999"})
    rehash_publication(amount, ledger[amount_id], finding_id=forged_id)
    assert forged_id != derived_finding_id(amount.finding)
    old_subtotal_id = subtotal.finding["id"]
    replace_pin(subtotal.finding["pins"], amount_id, forged_id)
    replace_pin(ledger[old_subtotal_id]["pins"], amount_id, forged_id)
    subtotal_id = rehash_publication(subtotal, ledger[old_subtotal_id])
    replace_pin(attachment.finding["pins"], old_subtotal_id, subtotal_id)
    replace_pin(attachment.finding["pins"], amount_id, forged_id)
    next(row for row in rows if row["finding_id"] == amount_id)["finding_id"] = forged_id


def add_unselected_publication(poisoned: JsonObject, amount_id: str) -> None:
    publications = poisoned["publications"]
    duplicate = deepcopy(next(p for p in publications if p.finding["id"] == amount_id))
    duplicate.finding["value"] = "999"
    disposition = deepcopy(next(row for row in poisoned["dispositions"] if row.get("finding_id") == amount_id))
    second_id = rehash_publication(duplicate, disposition)
    assert second_id != amount_id
    assert matches_publication_act(duplicate.finding, duplicate.act, poisoned["run_id"], disposition["act_id"])
    publications.append(duplicate)
    poisoned["dispositions"].append(disposition)


def check_projection_controls(
    candidate: rr.ReplayCore,
    acts: rr.Acts,
    values: list[int],
    modes: tuple[str, ...],
    stale: JsonObject | None = None,
) -> list[str]:
    build = live.build_presentation_model
    rejected: list[str] = []

    def observe(**kwargs: Any) -> JsonObject:
        attachment_row = next(row for row in kwargs["dispositions"] if row["artifact_id"] == DEMO_ATTACHMENT)
        keep = attachment_row["finding_id"]
        amount, *_ = (p for p in kwargs["publications"] if p.finding["symbol"].startswith(MEMBER_AMOUNT + "|"))
        amount_id = amount.finding["id"]
        assert matches_publication_act(
            amount.finding, amount.act, kwargs["run_id"],
            next(row["act_id"] for row in kwargs["dispositions"] if row.get("finding_id") == amount_id),
        )
        for mode in modes:
            poisoned = {**kwargs, "publications": deepcopy(kwargs["publications"]),
                        "dispositions": deepcopy(kwargs["dispositions"])}
            attachment = next(p for p in poisoned["publications"] if p.finding["id"] == keep)
            rows = attachment.finding["value"]["itemizations"][0]["row_sets"][0]["rows"]
            if mode == "deleted":
                rows.pop()
            elif mode == "zero-deleted":
                assert rows[0]["value"] == "0"
                rows.pop(0)
            elif mode == "removed-row-restored":
                assert stale is not None
                rows.insert(0, stale)
            elif mode == "superseded-row-restored":
                assert stale is not None
                rows[0] = stale
            elif mode == "duplicated":
                rows.append(deepcopy(rows[0]))
            elif mode == "reordered":
                rows.reverse()
            elif mode == "misattributed":
                rows[0]["finding_id"], rows[1]["finding_id"] = rows[1]["finding_id"], rows[0]["finding_id"]
            elif mode == "replaced":
                rows[0]["value"] = "2101"
            elif mode == "false-part-tie-out":
                attachment.finding["value"]["itemizations"][0]["part_sum"] = "0"
            elif mode == "forged-row-id":
                forge_row_id(poisoned, amount_id, attachment, rows)
            elif mode == "unselected-duplicate":
                add_unselected_publication(poisoned, amount_id)
            elif mode == "act-mismatch":
                publication = next(p for p in poisoned["publications"] if p.finding["id"] == amount_id)
                publication.act["finding"] = {**publication.finding, "value": "999"}
            else:
                raise AssertionError(f"unknown projection control {mode}")
            if mode not in {"act-mismatch", "unselected-duplicate"}:
                row = next(row for row in poisoned["dispositions"] if row.get("finding_id") == keep)
                row["pins"] = attachment.finding["pins"]
                rehash_publication(attachment, row)
            try:
                build(**poisoned)
            except PresentationModelError as exc:
                expected = {
                    "act-mismatch": "disagrees with its publication",
                    "false-part-tie-out": "disagrees with its part tie-out",
                    "forged-row-id": f"derived attachment row {rows[0]['finding_id']!r} disagrees with its publication",
                    "unselected-duplicate": "ambiguous derived attachment publications for current subject",
                }.get(mode, "ordered subtotal coverage")
                assert expected in str(exc), (mode, exc)
                rejected.append(mode)
            else:
                raise AssertionError(f"projector accepted {mode} control")
        return build(**kwargs)

    with patch.object(live, "build_presentation_model", observe):
        check_attachment(run(candidate, acts, modes[0]), values)
    return rejected


def check_admission_controls(root: Path) -> list[str]:
    def include_assertion(_member: JsonObject, _total: JsonObject, attachment: JsonObject) -> None:
        part = deepcopy(attachment["itemizations"][0])
        part["part_id"] += "-asserted"
        part["row_sets"][0]["rows"] = {
            "op": "collect_members", "source_family": FAMILY, "member_fact_type": SALE,
        }
        attachment["itemizations"].append(part)

    def duplicate_column_id(_member: JsonObject, _total: JsonObject, attachment: JsonObject) -> None:
        attachment["itemizations"].append(deepcopy(attachment["itemizations"][0]))

    def remove_closure(_member: JsonObject, total: JsonObject, _attachment: JsonObject) -> None:
        total["selection"]["paths"][0]["when"] = True

    def replace_publisher(_member: JsonObject, _total: JsonObject, attachment: JsonObject) -> None:
        attachment["itemizations"][0]["row_sets"][0]["rows"]["publisher"]["version"] = "v2"

    def lose_tie_out(_member: JsonObject, _total: JsonObject, attachment: JsonObject) -> None:
        attachment["itemizations"][0]["tie_out"]["positive_subtotals"] = [TOTAL + ".wrong"]

    def lose_member_validation(_member: JsonObject, _total: JsonObject, attachment: JsonObject) -> None:
        attachment.pop("accounts_for")

    controls = [
        ("both-representations", include_assertion, "ATTACHMENT_ROW_SOURCE_CONFLICT"),
        ("duplicate-column-id", duplicate_column_id, "ATTACHMENT_ROW_PART_ID_CONFLICT"),
        ("lost-closure", remove_closure, "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH"),
        ("wrong-publisher", replace_publisher, "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH"),
        ("lost-tie-out", lose_tie_out, "ATTACHMENT_TIE_OUT_SURFACE_MISMATCH"),
        ("lost-member-validation", lose_member_validation, "FAMILY_ACCOUNTING_NOT_DECLARED"),
    ]
    for name, mutation, code in controls:
        try:
            successor(root / name, mutate=mutation)
        except SuccessorError as exc:
            assert code in str(exc), (name, exc)
        else:
            raise AssertionError(f"package admitted {name} control")
    return [name for name, _, _ in controls]


def check_closed_invalid_member(candidate: rr.ReplayCore, acts: rr.Acts) -> JsonObject:
    invalid = deepcopy(acts)
    sale, = (
        act["payload"]["member"]["finding"] for act in invalid
        if act["kind"] == "member-transition"
        and (act["payload"]["member"].get("finding") or {}).get("fact_id") == SUBJECTS[0]
    )
    sale["value"]["long_term"] = "yes"
    validation = FAMILY["id"] + ".member-validation"

    def assert_validation_failure(result: JsonObject) -> None:
        row = row_for(result, validation + ".synthesized")
        assert (row["disposition"], row["code"], row["missing"]) == (
            "blocked", "DEPENDENCY_INVALID", ["HOLDING_PERIOD_MISMATCH"],
        ), row
        witness, = (
            finding for finding in result["findings"].values()
            if finding["symbol"] == f"{validation}.synthesized.{SUBJECTS[0]}"
        )
        assert witness["value"]["member_fact_id"] == SUBJECTS[0]
        assert [violation["block_code"] for violation in witness["value"]["violations"]] == [
            "HOLDING_PERIOD_MISMATCH",
        ]

    result = run(candidate, invalid, "closed-invalid-member")
    assert_validation_failure(result)
    total = row_for(result, TOTAL_RULE)
    assert (total["disposition"], total["code"], total["missing"]) == (
        "blocked", "DEPENDENCY_ABSENT", [validation],
    ), total
    row = row_for(result, DEMO_ATTACHMENT)
    assert (row["disposition"], row["code"], row["missing"]) == (
        "blocked", "DEPENDENCY_ABSENT", [validation],
    ), row
    assert all(finding["symbol"] != DEMO_SYMBOL for finding in result["findings"].values())
    assert all(group["id"] != DEMO_ATTACHMENT for group in result["model"]["citationGroups"])

    original_init = _Run.__init__

    def remove_validation_gates(state: _Run, ctx: Any, schemas: Any) -> None:
        rules = []
        for rule in ctx.rules:
            if rule["id"] in {DEMO_ATTACHMENT, MEMBER_RULE}:
                assert validation in rule["requires"]
                rule = {**rule, "requires": [req for req in rule["requires"] if req != validation]}
            elif rule["id"] == TOTAL_RULE:
                assert rule["validation_requires"] == [validation]
                rule = {**rule, "validation_requires": []}
            rules.append(rule)
        ctx.rules[:] = rules
        original_init(state, ctx, schemas)

    with patch.object(_Run, "__init__", remove_validation_gates):
        bypassed = run(candidate, invalid, "closed-invalid-member-gate-removed")
    assert_validation_failure(bypassed)
    check_attachment(bypassed, [2100, 3300])
    return {
        "validation_code": "HOLDING_PERIOD_MISMATCH",
        "attachment_disposition": row["disposition"],
        "gate_removed_disposition": row_for(bypassed, DEMO_ATTACHMENT)["disposition"],
    }


def exercise(root: Path) -> JsonObject:
    versions = ("v108", "v109")
    baseline_cores = {version: rr.resolve_core(version) for version in versions}
    for core in baseline_cores.values():
        for path in (
            core.package_path, core.release_path, core.content / f"published-packages.{core.registry}.json",
            core.content / "attachment.f8949.v7.json",
        ):
            relative = path.relative_to(REPO)
            assert path.read_bytes() == subprocess.check_output(
                ["git", "show", f"{BASELINE_REF}:{relative}"], cwd=REPO, timeout=10,
            )
    candidate = successor(root / "candidate")
    valid = sales(2100, first_row=2100)
    baseline, errors = {}, {}
    for version, core in baseline_cores.items():
        try:
            baseline[version] = run(core, valid, "paired")
        except Exception as exc:
            errors[version] = type(exc).__name__
    assert (len(baseline), len(errors), errors) == (2, 0, {})
    for result in baseline.values():
        checked_attachment(result, [2100, 3300])
        assert not amount_findings(result)
    paired = run(candidate, valid, "paired")
    check_attachment(paired, [2100, 3300])
    comparisons = {"two-box-c-sales": (baseline["v109"], paired)}
    changed_lists = [name for name, pair in comparisons.items() if compare_added_outputs(*pair)]
    assert changed_lists == ["two-box-c-sales"]
    replay_controls = check_replay_controls(baseline["v109"], paired)

    no_scalar = sales(2100, first_row=None, second_row=None)
    assert all(
        not (act["payload"]["member"].get("finding") or {}).get("fact_id", "").startswith(SCALAR + "|")
        for act in no_scalar if act["kind"] == "member-transition"
    )
    initial = run(candidate, no_scalar, "derived-only", render_page=True)
    check_attachment(initial, [2100, 3300])
    embedded_model = json.dumps(initial["model"], ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    assert f"const MODEL = Object.freeze({embedded_model});" in initial["page"]
    assert row_for(initial, ATTACHMENT)["disposition"] == "blocked"
    first, *_ = amount_findings(initial)
    stale_row = {"finding_id": first["id"], "value": first["value"]}
    projection_controls = check_projection_controls(candidate, no_scalar, [2100, 3300], (
        "deleted", "duplicated", "reordered", "misattributed", "replaced", "act-mismatch", "false-part-tie-out",
        "forged-row-id", "unselected-duplicate",
    ))
    projection_controls += check_projection_controls(
        candidate, sales(0, first_row=None, second_row=None), [0, 3300], ("zero-deleted",),
    )
    blocked = run(candidate, sales(123, first_row=None, second_row=None), "blocked")
    check_coverage_block(blocked)
    uncovered = run(candidate, sales(124, first_row=None, second_row=None), "uncovered")
    check_coverage_block(uncovered)
    for result, disposition in ((blocked, "blocked"), (uncovered, "inapplicable")):
        subject, = (
            row for row in result["report"]["dispositions"]
            if row.get("symbol") == f"{MEMBER_AMOUNT}|{SUBJECTS[0]}"
        )
        assert subject["disposition"] == disposition
    with patch.object(_Run, "_record_derived_publication", duplicate_subject):
        ambiguous = run(candidate, no_scalar, "ambiguous")
    check_coverage_block(ambiguous)
    assert [
        finding["value"] for finding in amount_findings(ambiguous)
        if finding["symbol"] == f"{MEMBER_AMOUNT}|{SUBJECTS[0]}"
    ] == ["2100", "125"]

    h = rr._get_harness()
    open_acts = h.strip(no_scalar, h.Q2)
    unclosed = run(candidate, open_acts, "unclosed")
    assert (row_for(unclosed, TOTAL_RULE)["code"], row_for(unclosed, TOTAL_RULE)["missing"]) == (
        "DEPENDENCY_ABSENT", [FAMILY["id"] + ".member-validation"],
    )
    assert (row_for(unclosed, DEMO_ATTACHMENT)["code"], row_for(unclosed, DEMO_ATTACHMENT)["missing"]) == (
        "DEPENDENCY_ABSENT", [FAMILY["id"] + ".member-validation"],
    )
    empty = run(candidate, h.answer(h.opened(), **h.honest(set())), "closed-empty")
    assert not amount_findings(empty)
    assert row_for(empty, DEMO_ATTACHMENT)["disposition"] == "inapplicable"
    assert Decimal(empty["findings"][row_for(empty, TOTAL_RULE)["finding_id"]]["value"]) == 0

    audit = rr._module("track1_sale_audit", REPO / (
        "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/track0.py"
    ))
    removed = audit.remove_sale(no_scalar, "no1099b", "st", PREFIX + ".first")
    removed = h.answer(removed, q2="yes")
    projection_controls += check_projection_controls(
        candidate, removed, [3300], ("removed-row-restored",), stale_row,
    )

    corrected, source_id = replace_sale(no_scalar, 2200)
    corrected = h.answer(corrected, q2="yes")
    result = run(candidate, corrected, "correction")
    check_attachment(result, [2200, 3300])
    first, = (finding for finding in amount_findings(result) if finding["symbol"].endswith(SUBJECTS[0]))
    assert {"role": "input", "id": source_id, "version": "v1", "origin": "assertion"} in first["pins"]
    projection_controls += check_projection_controls(
        candidate, corrected, [2200, 3300], ("superseded-row-restored",), stale_row,
    )

    return {
        "baseline_outcomes": {"saved": len(baseline), "errors": len(errors)}, "baseline_error_keys": list(errors),
        "changed_paired_lists": len(changed_lists),
        "replay_controls": replay_controls,
        "projection_controls": projection_controls,
        "closed_invalid_member": check_closed_invalid_member(candidate, no_scalar),
        "admission_controls": check_admission_controls(root),
    }


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print(json.dumps(exercise(Path(directory)), indent=2))
