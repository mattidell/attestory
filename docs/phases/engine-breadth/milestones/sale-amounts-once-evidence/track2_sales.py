"""Live agreeing twins, member-constraint cases and sale-only recording on v110."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from collection_probe import ATTACHMENT, run
from track1_probe import row_for, checked_attachment
from packages.derivation import package_validation
from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import _Run, derived_finding_id
from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.findings import FindingModelError
from packages.kernel.schema_registry import SchemaValidationError
from packages.tax.loader import tax_registry, domain_package_companion_declarations
from packages.tax.sale_recording import BOX_1G_FLAG, CORE, correct_sale, correct_sale_amount, correct_sale_field, record_sale, sale_field_target
from tools import recorded_replay as rr
from tools.package_successor import SuccessorError, build_successor, load_corpus

PREFIX = "tax.us.2025."
SCHEDULE_D = PREFIX + "rule.attachment.schedule-d"
KINDS = ("covered", "w", "noncovered", "no1099b", "codeb")
TERMS = ("st", "lt")
LINES = {"covered": ("1a-gain", "8a-gain"), "w": ("1b", "8b"), "codeb": ("1b", "8b"),
         "noncovered": ("2", "9"), "no1099b": ("3", "10")}
CONSTRAINTS = {
    "covered": ("BASIS_NOT_REPORTED_ON_COVERED", "TERM_ADMISSION"),
    "w": ("BOX_1G_AMOUNT_WITHOUT_FLAG", "BOX_1G_FLAG_WITHOUT_AMOUNT", "CODE_W_ON_GAIN",
          "ADJUSTMENT_EXCEEDS_LOSS", "IDENTITY_EXCLUSIVITY_COLLISION"),
    "noncovered": ("BASIS_WAS_REPORTED", "HOLDING_PERIOD_MISMATCH", "CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS"),
    "no1099b": ("HOLDING_PERIOD_MISMATCH", "CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS"),
    "codeb": ("CODE_B_WITHOUT_CORRECTION", "HOLDING_PERIOD_MISMATCH", "CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS"),
}
Json = dict[str, Any]


@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    term: str
    defect: str = ""
    counterpart: tuple[str, str] | None = None


def cases() -> list[Case]:
    sales = [
        Case(f"{kind}.{term}.{defect or 'valid'}", kind, term, defect)
        for kind in KINDS for term in TERMS for defect in ("", *CONSTRAINTS[kind])
    ]
    identity = [
        Case(f"{kind}.{term}.excludes.{other_kind}.{other_term}", kind, term,
             "IDENTITY_EXCLUSIVITY_COLLISION", (other_kind, other_term))
        for kind in ("noncovered", "codeb") for term in TERMS
        for other_kind in ("covered", "w", "noncovered")
        for other_term in TERMS
        if kind == "codeb" or (other_kind != "noncovered" and other_term == term)
    ]
    eligibility = [
        Case(f"{kind}.{term}.eligibility-{answer}", kind, term, f"eligibility-{answer}")
        for kind in ("noncovered", "no1099b", "codeb") for term in TERMS
        for answer in ("denied", "missing")
    ]
    return sales + identity + eligibility + [
        Case("mixed", "no1099b", "st"), Case("real-zero", "no1099b", "st"),
        Case("closed-empty", "no1099b", "st"), Case("unclosed", "no1099b", "st"),
        Case("superseded", "no1099b", "st"), Case("removed", "no1099b", "st"),
        Case("replaced", "no1099b", "st"), Case("ordered", "no1099b", "st"),
    ]


@cache
def members(version: str) -> dict[str, Json]:
    core = rr.resolve_core(version)
    corpus, _ = load_corpus(core.content)
    return {pin["id"]: corpus[(pin["id"], pin["version"])]
            for pin in json.loads(core.package_path.read_bytes())["members"]}


def bundle_facts(bodies: dict[str, Json]) -> set[str]:
    return {fact["id"] for member in bodies.values() for fact in member.get("fact_types", [])}


def sale_only(acts: rr.Acts) -> rr.Acts:
    """Use the v110 bundle surface and omit every retired assertion and horizon."""
    before, after = members("v109"), members("v110")
    retired = bundle_facts(before) - bundle_facts(after)
    removed = before.keys() - after.keys()
    retained = []
    for source in acts:
        act = deepcopy(source)
        payload = act["payload"]
        bundle = payload.get("bundle")
        if bundle and bundle["id"] in before:
            if bundle["id"] in removed:
                continue
            payload["bundle"] = after[bundle["id"]]
        if payload.get("family", {}).get("id") in removed:
            continue
        finding = payload.get("finding") or payload.get("member", {}).get("finding") or {}
        if finding.get("fact_id", "").partition("|")[0] in retired:
            continue
        retained.append(act)
    return rr._get_harness().renumber(retained)


def make_acts(case: Case) -> rr.Acts:
    h = rr._get_harness()
    acts = h.opened()
    kinds = set() if case.name == "closed-empty" else {case.kind}
    if case.name == "mixed":
        kinds = set(KINDS)
        for kind in KINDS:
            for term in TERMS:
                acts = h.sale(acts, kind, term, tag=f"demo.track2.mixed.{kind}.{term}", proceeds=1000, basis=2000,
                              wash=20 if kind != "covered" else 0, corrected=2200)
    elif kinds:
        defect = case.defect
        proceeds, basis = (0, 0) if case.name == "real-zero" else (1000, 2000)
        corrected = 2200
        wash = 0 if case.kind == "covered" or case.name == "real-zero" else 20
        fields = {}
        if defect == "CODE_W_ON_GAIN":
            proceeds = 3000
        if defect == "ADJUSTMENT_EXCEEDS_LOSS":
            wash = 1300
        if defect in {"BASIS_WAS_REPORTED", "BASIS_NOT_REPORTED_ON_COVERED"}:
            fields["basis_reported_to_irs"] = "yes" if defect == "BASIS_WAS_REPORTED" else "no"
        if defect in {"HOLDING_PERIOD_MISMATCH", "TERM_ADMISSION"}:
            fields["long_term"] = "yes" if case.term == "st" else "no"
        if defect == "CODE_B_WITHOUT_CORRECTION":
            corrected = basis
        if defect == "BOX_1G_AMOUNT_WITHOUT_FLAG":
            fields["box_1g_wash_sale_adjustment"] = "no"
        rows = {"adjustment": wash} if case.kind in {"no1099b", "noncovered"} else {}
        if defect == "BOX_1G_FLAG_WITHOUT_AMOUNT":
            rows["adjustment"] = None
        tag = f"demo.track2.{case.name}"
        acts = h.sale(acts, case.kind, case.term, tag=tag, proceeds=proceeds, basis=basis,
                      wash=wash, corrected=corrected, rows=rows, **fields)
        if defect == "BOX_1G_FLAG_WITHOUT_AMOUNT":
            sale = next(act["payload"]["member"]["finding"] for act in acts
                        if act["kind"] == "member-transition"
                        and act["payload"]["family"]["id"] == h.family_id(case.kind, case.term))
            sale["value"].pop("box_1g_wash_sale_disallowed_amount")
        if defect == "IDENTITY_EXCLUSIVITY_COLLISION":
            other_kind, other_term = case.counterpart or ("covered", case.term)
            kinds.add(other_kind)
            other_wash = 0 if other_kind == "covered" else 20
            rows = {"adjustment": other_wash} if other_kind == "noncovered" else None
            acts = h.sale(acts, other_kind, other_term, tag=tag, proceeds=proceeds, basis=basis,
                          wash=other_wash, rows=rows)
        if case.name in {"superseded", "removed", "replaced"}:
            acts = revise_box_c(acts, case.name)
            if case.name == "removed":
                kinds.clear()
        if case.name == "ordered":
            acts = h.sale(acts, case.kind, case.term, tag="demo.track2.earlier-sort-key",
                          proceeds=1400, basis=2000, wash=40, rows={"adjustment": 40})
    answers = h.honest(kinds, loss=bool(kinds))
    if case.name == "unclosed":
        answers["q2"] = None
    if case.defect.startswith("eligibility-"):
        question = {"noncovered": "ic79", "no1099b": "ic80", "codeb": "ic81"}[case.kind]
        answers[question] = "no" if case.defect == "eligibility-denied" else None
    return h.answer(acts, **answers)


def revise_box_c(acts: rr.Acts, operation: str) -> rr.Acts:
    h = rr._get_harness()
    for column in ("proceeds", "basis", "adjustment", None):
        family_id = h.family_id("no1099b", "st", column)
        member = next(act["payload"] for act in acts if act["kind"] == "member-transition"
                      and act["payload"]["family"]["id"] == family_id)
        finding = member["member"]["finding"]
        if operation == "superseded":
            if column not in (None, "proceeds"):
                continue
            value = {**finding["value"], "proceeds": 1300} if column is None else 1300
            h._add(acts, "assertion", {"finding": {
                **finding, "id": finding["id"] + ".corrected", "value": value,
            }})
        else:
            h._add(acts, "member-transition", {
                "family": member["family"], "scope": member["scope"],
                "member": {"action": "remove", "fact_id": finding["fact_id"]},
                "successor": {
                    "id": member["successor"]["id"] + ".remove",
                    "predecessor": h.horizons(acts, family_id)[-1],
                },
            })
    if operation == "replaced":
        acts = h.sale(acts, "no1099b", "st", proceeds=1400, basis=2000, wash=20,
                      tag="demo.track2.new-member", rows={"adjustment": 20})
    return h.renumber(acts)


def finding_for(result: Json, row: Json) -> Json:
    return result["findings"].get(row.get("finding_id"), {})


def numeric_line(result: Json, artifact: str) -> tuple[str, str | None, Decimal | None]:
    row = row_for(result, artifact)
    value = finding_for(result, row).get("value")
    return row["disposition"], row.get("code"), Decimal(value) if value is not None else None


def part_amounts(result: Json, attachment: str) -> list[tuple[str, Decimal, tuple[Decimal, ...]]]:
    row = row_for(result, attachment)
    value = finding_for(result, row).get("value", {})
    return [
        (part["part_id"], Decimal(rows["row_sum"]), tuple(sorted(Decimal(r["value"]) for r in rows["rows"])))
        for part in value.get("itemizations", []) for rows in part["row_sets"]
    ]


def assert_derived_rows(result: Json, acts: rr.Acts) -> int:
    findings = result["findings"]
    recorded = {}
    for act in acts:
        payload = act["payload"]
        member = payload.get("member", {})
        finding = member.get("finding") or payload.get("finding")
        if finding:
            recorded[finding["fact_id"]] = finding
        if member.get("action") == "remove":
            recorded.pop(member["fact_id"], None)
    count = 0
    for attachment in (ATTACHMENT, SCHEDULE_D):
        declaration = members("v110")[attachment]
        attachment_row = row_for(result, attachment)
        if attachment_row["disposition"] != "published":
            continue
        publication = finding_for(result, attachment_row)
        parts = publication["value"]["itemizations"]
        assert [part["part_id"] for part in parts] == [part["part_id"] for part in declaration["itemizations"]]
        for part, declared_part in zip(parts, declaration["itemizations"], strict=True):
            spec = declared_part["row_sets"][0]["rows"]
            if spec["op"] != "collect_subject_results":
                continue
            type_id = spec["subject"]["id"]
            subjects = sorted(fact_id for fact_id in recorded if fact_id.startswith(type_id + "|"))
            rows = part["row_sets"][0]["rows"]
            rows_found = [findings[row["finding_id"]] for row in rows]
            assert [finding["symbol"] for finding in rows_found] == [f"{spec['symbol']}|{subject}" for subject in subjects]
            for row, finding, subject in zip(rows, rows_found, subjects, strict=True):
                assert row["value"] == finding["value"]
                sale = recorded[subject]["value"]
                column = spec["symbol"].rsplit(".derived-", 1)[1]
                if column == "adjustment":
                    amount = Decimal(str(sale.get("box_1g_wash_sale_disallowed_amount", sale.get("wash_disallowed"))))
                    if "corrected_basis" in sale:
                        amount += Decimal(str(sale["basis"])) - Decimal(str(sale["corrected_basis"]))
                else:
                    amount = Decimal(str(sale[column]))
                assert Decimal(row["value"]) == amount
                assert {"role": "input", "id": recorded[subject]["id"],
                        "version": "v1", "origin": "assertion"} in finding["pins"]
                assert {"role": "computation", **spec["publisher"]} in finding["pins"]
                assert {"role": "adoption", "id": CORE[0], "version": CORE[1]} in finding["pins"]
                count += 1
    return count


def compare_case(case: Case) -> tuple[str, int, dict[str, str]]:
    base, candidate = rr.resolve_core("v109"), rr.resolve_core("v110")
    acts = make_acts(case)
    successor = sale_only(acts)
    before, after = run(base, acts, case.name), run(candidate, successor, case.name)
    compare_rule_outcomes(before, after, case.name)
    line = PREFIX + "rule.schedule-d-line" + LINES[case.kind][TERMS.index(case.term)]
    assert numeric_line(before, line) == numeric_line(after, line), (
        case, numeric_line(before, line), numeric_line(after, line),
    )
    def published_schedule_d(result: Json) -> dict[str, Decimal]:
        return {
            row["artifact_id"]: Decimal(finding_for(result, row)["value"])
            for row in result["report"]["dispositions"]
            if row["artifact_id"].startswith(PREFIX + "rule.schedule-d-line") and row["disposition"] == "published"
        }
    assert published_schedule_d(before) == published_schedule_d(after), case
    h = rr._get_harness()
    validation = h.family_id(case.kind, case.term) + ".member-validation.synthesized"
    if case.defect and case.kind != "covered" and not case.defect.startswith("eligibility-"):
        for result in (before, after):
            gate = row_for(result, validation)
            assert gate["disposition"] == "blocked" and case.defect in gate["missing"], (case, gate)
            if case.defect == "IDENTITY_EXCLUSIVITY_COLLISION":
                family = members("v110")[h.family_id(case.kind, case.term)]
                other_kind, other_term = case.counterpart or ("covered", case.term)
                authority, = [
                    rule["id"] for rule in family["identity_exclusivity"]
                    if rule["incompatible_family"]["id"] == h.family_id(other_kind, other_term)
                ]
                assert f"identity_exclusivity:{authority}" in gate["missing"], (case, gate)
        derived = h.member_fact(case.kind, case.term) + ".derived-"
        assert all(not f["symbol"].startswith(derived) for f in after["findings"].values()), case
    for attachment in (ATTACHMENT, SCHEDULE_D):
        expected, result = part_amounts(before, attachment), part_amounts(after, attachment)
        assert expected == result, (case, attachment, expected, result)
    if case.defect.startswith("eligibility-"):
        h = rr._get_harness()
        family = h.family_id(case.kind, case.term)
        proceeds = next(m["id"] for m in members("v110").values() if m.get("publishes") == family + "-proceeds-subtotal")
        assert numeric_line(after, proceeds) == ("blocked", "DEPENDENCY_ABSENT", None)
    count = assert_derived_rows(after, successor)
    expected_rows = {
        "mixed": 28, "real-zero": 3, "closed-empty": 0, "unclosed": 0,
        "superseded": 3, "removed": 0, "replaced": 3, "ordered": 6,
    }
    if case.name in expected_rows:
        assert count == expected_rows[case.name], (case, count)
    if case.name in {"closed-empty", "unclosed"}:
        total = PREFIX + "rule.f8949-no1099b-st-proceeds-subtotal"
        expected_total = (
            ("published", None, Decimal(0)) if case.name == "closed-empty"
            else ("blocked", "DEPENDENCY_ABSENT", None)
        )
        assert numeric_line(after, total) == expected_total, (case, numeric_line(after, total))
    pins = {
        core.version: rr.snapshot_sha256(rr.snapshot(output["model"], output["report"]))
        for core, output in ((base, before), (candidate, after))
    }
    return case.name, count, pins


def compare_rule_outcomes(before: Json, after: Json, name: str) -> None:
    """Compare the full sale subtotal, line and check outcome surfaces."""
    def outcomes(result: Json) -> dict[str, list[tuple[str, str, str]]]:
        rows: dict[str, list[tuple[str, str, str]]] = {}
        for row in result["report"]["dispositions"]:
            rule = row["artifact_id"].removeprefix(PREFIX)
            sale_check = any(stem in rule for stem in ("1099b", "no1099b")) and (
                rule.endswith(("-subtotal", ".admission", ".box7-verdict", "check", "-gain"))
                or rule.startswith("rule.closure-check.")
            )
            if not sale_check and not rule.startswith("rule.schedule-d-"):
                continue
            if ".derived-" in rule or rule.endswith(".identity-check"):
                continue
            symbol = row.get("symbol") or ""
            rows.setdefault(row["artifact_id"], []).append((
                symbol.partition("|")[2], row["disposition"], row.get("code") or "",
            ))
        return {rule: sorted(entries) for rule, entries in rows.items()}

    left, right = outcomes(before), outcomes(after)
    retired = members("v109").keys() - members("v110").keys()
    assert right.keys() == left.keys() - retired, (name, left.keys() ^ right.keys())
    differences = {rule: (left[rule], right[rule]) for rule in right if left[rule] != right[rule]}
    assert not differences, (name, differences)
    for rule in right:
        if rule.endswith("-subtotal") and left[rule] == [("", "published", "")]:
            assert numeric_line(before, rule) == numeric_line(after, rule), (name, rule)


def inventory_and_admission_control() -> None:
    old, new = members("v109"), members("v110")
    h = rr._get_harness()
    companions = {
        h.member_fact(kind, term, column)
        for kind in KINDS for term in TERMS for column in h.SALE_KINDS[kind]["kinds"]
    }
    families = {
        h.family_id(kind, term, column)
        for kind in KINDS for term in TERMS for column in h.SALE_KINDS[kind]["kinds"]
    }
    assert len(companions) == len(families) == 28
    assert companions <= bundle_facts(old) - bundle_facts(new)
    assert families <= old.keys() - new.keys()
    assert {f"{family}.source-closure" for family in families}.isdisjoint(bundle_facts(new))
    old_questions = {m["id"] for m in old.values() if m["schema"] == "input-question.v1"
                     and m["fact_type"]["id"] in companions}
    assert len(old_questions) == 20 and old_questions.isdisjoint(new)
    assert companions.isdisjoint(domain_package_companion_declarations()[CORE]["presence_pairs"])
    assert {PREFIX + "f1099b.statement-box4-withholding",
            PREFIX + "f1099b.statement-box7-loss-not-allowed"} <= bundle_facts(new)
    for family_id in h.SALE_FAMILIES:
        assert old[family_id] == new[family_id]
    for kind, codes in CONSTRAINTS.items():
        for term in TERMS:
            family = new[h.family_id(kind, term)]
            assert {rule["block_code"] for rule in family.get("member_constraints", [])} <= set(codes)
            expected_pairings = {rule["incompatible_family"]["id"] for rule in family.get("identity_exclusivity", [])}
            test_pairings = {
                h.family_id(*(case.counterpart or ("covered", case.term)))
                for case in cases()
                if (case.kind, case.term, case.defect) == (kind, term, "IDENTITY_EXCLUSIVITY_COLLISION")
            }
            assert expected_pairings == test_pairings

    core = rr.resolve_core("v110")
    corpus, _ = load_corpus(core.content)
    package = json.loads(core.package_path.read_bytes())
    attachment = deepcopy(new[ATTACHMENT])
    target = next(part for part in attachment["itemizations"] if part["part_id"] == "box-c-proceeds")
    duplicate = deepcopy(target)
    duplicate["part_id"] += "-asserted"
    family = {"id": h.family_id("no1099b", "st", "proceeds"), "version": "v1"}
    duplicate["authority"]["source_family"] = family
    duplicate["row_sets"][0]["rows"] = {
        "op": "collect_members", "source_family": family,
        "member_fact_type": {"id": h.member_fact("no1099b", "st", "proceeds"), "version": "v1"},
    }
    attachment["itemizations"].append(duplicate)
    attachment["version"] = "v9"
    corpus[(ATTACHMENT, "v9")] = attachment
    old_pin = next(pin for pin in package["members"] if pin["id"] == ATTACHMENT)
    try:
        build_successor(
            package, (core.content / f"published-packages.{core.registry}.json").read_bytes(),
            json.loads(core.release_path.read_bytes()), corpus,
            {"package_version": "v111", "release_version": "v109",
             "members": [{"op": "replace", "old": old_pin, "new": {**old_pin, "version": "v9"}}],
             "entrypoints": [{"op": "replace", "old": {"id": ATTACHMENT, "version": old_pin["version"]},
                              "new": {"id": ATTACHMENT, "version": "v9"}}]},
        )
    except SuccessorError as exc:
        assert "ATTACHMENT_ROW_SOURCE_CONFLICT" in str(exc), str(exc)
    else:
        raise AssertionError("a column admitted both asserted and derived itemization")

    publisher = target["row_sets"][0]["rows"]["publisher"]["id"]
    prerequisite = target["authority"]["source_family"]["id"] + ".member-validation"
    compile_graph = package_validation.compile_validation_graph

    def omit_compiled_edge(*args: Any, **kwargs: Any) -> list[Json]:
        graph = compile_graph(*args, **kwargs)
        consumer, = [member for member in graph if member["id"] == publisher]
        assert prerequisite in consumer["requires"]
        consumer["requires"] = [entry for entry in consumer["requires"] if entry != prerequisite]
        return graph

    checksums = package_validation.load_published_citizen_checksums(
        core.content / f"published-packages.{core.registry}.json",
    )
    with patch.object(package_validation, "compile_validation_graph", omit_compiled_edge):
        outcome = package_validation.validate_package(package, corpus, DerivationSchemas(), checksums)
    assert not outcome.ok
    assert [(issue.member_id, issue.code) for issue in outcome.issues] == [
        (publisher, "SYNTHESIZED_PREREQUISITE_OMITTED"),
    ]


def coverage_controls() -> None:
    candidate = rr.resolve_core("v110")
    case = Case("coverage", "no1099b", "st")
    acts = sale_only(make_acts(case))
    path = next(part for part in members("v110")[ATTACHMENT]["itemizations"] if part["part_id"] == "box-c-proceeds")
    subtotal = path["row_sets"][0]["subtotal_symbol"]
    total_rule = next(m["id"] for m in members("v110").values() if m.get("publishes") == subtotal)
    publisher = path["row_sets"][0]["rows"]["publisher"]["id"]
    publisher_subject = path["row_sets"][0]["rows"]["subject"]["id"]
    sale_id, = [
        act["payload"]["member"]["finding"]["fact_id"] for act in acts
        if act["kind"] == "member-transition"
        and act["payload"]["member"]["finding"]["fact_id"].startswith(publisher_subject + "|")
    ]
    original_init = _Run.__init__

    def drop_result(state: _Run, context: Any, schemas: Any) -> None:
        context.rules[:] = [{**rule, "when": False} if rule["id"] == publisher else rule for rule in context.rules]
        original_init(state, context, schemas)

    record = _Run._record_derived_publication

    def duplicate_result(state: _Run, finding: Json, *, rule_id: str) -> None:
        record(state, finding, rule_id=rule_id)
        if rule_id == publisher:
            duplicate = {**finding, "value": "1001"}
            duplicate["id"] = derived_finding_id(duplicate)
            record(state, duplicate, rule_id=rule_id)

    unmutated = run(candidate, acts, "track2.coverage")
    assert row_for(unmutated, ATTACHMENT)["disposition"] == "published"
    controls = (
        ("missing", patch.object(_Run, "__init__", drop_result)),
        ("ambiguous", patch.object(_Run, "_record_derived_publication", duplicate_result)),
    )
    for label, control in controls:
        with control:
            result = run(candidate, acts, f"track2.{label}-result")
        row = row_for(result, total_rule)
        assert (row["disposition"], row["code"], row["missing"]) == (
            "blocked", "DEPENDENCY_INVALID", [sale_id],
        ), row
        assert row_for(result, ATTACHMENT)["disposition"] == "blocked"


def recording_control() -> None:
    candidate = rr.resolve_core("v110")
    h = rr._get_harness()
    case = Case("recording", "no1099b", "st", "ADJUSTMENT_EXCEEDS_LOSS")
    acts = sale_only(make_acts(case))
    result = run(candidate, acts, "track2.recorded-invalid")
    target_type = h.member_fact("no1099b", "st")
    group, = [group for group in result["model"]["questionGroups"]
              if group["answerTarget"]["factTypeId"] == target_type]
    target = sale_field_target(group)
    assert target.field == "wash_disallowed"
    member = next(act["payload"] for act in acts if act["kind"] == "member-transition"
                  and act["payload"]["family"]["id"] == h.family_id("no1099b", "st"))
    assert target.fact_id == member["member"]["finding"]["fact_id"]

    sibling = h.sale(make_acts(case), "no1099b", "st", proceeds=0, basis=0, wash=0,
                     tag="demo.track2.recording-sibling", rows={"adjustment": 0})
    sibling = h.answer(sibling, **h.honest({"no1099b"}, loss=True))
    target_run = run(candidate, sale_only(sibling), "track2.recorded-invalid-with-sibling")
    target_groups = [group for group in target_run["model"]["questionGroups"]
                     if group["answerTarget"]["factTypeId"] == target_type]
    assert [sale_field_target(group) for group in target_groups] == [target]

    base = durable_seed(candidate, acts, member)
    with TemporaryDirectory() as directory:
        log = ActLog(Path(directory), tax_registry())
        revision = log.append_batch(base, expected_revision=0)
        at = base[-1]["at"]
        snapshot = log.read()
        for amount, code in ((-1, None), (1300, "ADJUSTMENT_EXCEEDS_LOSS")):
            try:
                correct_sale_amount(
                    log, question_group=group, amount=amount, submission_id=f"demo.track2.refused.{amount}",
                    actor=base[-1]["actor"], at=at, expected_revision=revision,
                )
            except (ActLogError, FindingModelError, SchemaValidationError) as exc:
                if code:
                    assert code in str(exc)
            else:
                raise AssertionError("an invalid replacement was written")
            assert log.read() == snapshot and log.read().revision == revision
        changed = correct_sale_amount(
            log, question_group=group, amount=20, submission_id="demo.track2.amount-correction",
            actor=base[-1]["actor"], at=at, expected_revision=revision,
        )
        assert changed == revision + 1
        amended = log.read().acts[-1]
        assert amended["payload"]["finding"]["value"] == {**member["member"]["finding"]["value"], "wash_disallowed": 20}
        corrected = run(candidate, h.renumber([*acts, amended]), "track2.recorded-correction")
        checked_attachment(corrected, [1000])
        assert numeric_line(corrected, PREFIX + "rule.schedule-d-line3") == ("published", None, Decimal(-980))

        empty = h.renumber([act for act in base if act.get("payload") != member])
        new_log = ActLog(Path(directory) / "entry", tax_registry())
        revision = new_log.append_batch(empty, expected_revision=0)
        identity = tuple((key["name"], key["value"]) for key in group["answerTarget"]["identityKeys"])
        entry_args = {
            "identity": identity, "scope": member["scope"], "submission_id": "demo.track2.new-sale",
            "actor": base[-1]["actor"], "at": at, "expected_revision": revision,
        }
        original_value = member["member"]["finding"]["value"]
        try:
            record_sale(new_log, fact_type=target_type + ".proceeds", value=original_value, **entry_args)
        except ValueError as exc:
            assert str(exc) == "enter amounts on the sale object"
        else:
            raise AssertionError("v110 entry accepted a retired companion")
        new_revision = record_sale(new_log, fact_type=target_type, value=original_value, **entry_args)
        assert new_revision == revision + 1
        entry = new_log.read().acts[-1]
        recorded = entry["payload"]["member"]["finding"]
        assert recorded["fact_id"] == target.fact_id and recorded["value"] == original_value
        new_value = {**original_value, "proceeds": 1500, "wash_disallowed": 20}
        final_revision = correct_sale(
            new_log, fact_id=target.fact_id, value=new_value,
            submission_id="demo.track2.object-correction", actor=base[-1]["actor"], at=at,
            expected_revision=new_revision,
        )
        assert final_revision == new_revision + 1
        assert new_log.read().acts[-1]["payload"]["finding"]["value"] == new_value
        try:
            correct_sale(
                new_log, fact_id=target.fact_id, value=original_value,
                submission_id="demo.track2.stale-correction", actor=base[-1]["actor"], at=at,
                expected_revision=new_revision,
            )
        except ActLogError as exc:
            assert "different workspace revision" in str(exc)
        else:
            raise AssertionError("sale edit accepted a stale revision")
        assert new_log.read().revision == final_revision


def durable_seed(candidate: rr.ReplayCore, acts: rr.Acts, member: Json) -> rr.Acts:
    """Seed the durable surface without historical non-sale fixture assertions."""
    h = rr._get_harness()
    seed = h.renumber([
        act for act in acts
        if act["kind"] in {"bundle-adoption", "entity-introduced", "evidence-submitted", "horizon-genesis"}
        or act["payload"] == member
    ])
    return h._finish(seed, package_path=candidate.package_path, package_version=candidate.version,
                     release_path=candidate.release_path, release_version=candidate.release_version,
                     note="demo.track2.recording")


def legacy_companion_control() -> None:
    h = rr._get_harness()
    candidate = rr.resolve_core("v110")
    acts = sale_only(make_acts(Case("legacy-companion", "no1099b", "st")))
    legacy_id = PREFIX + "f8949.no1099b-st.vocabulary"
    adoption = next(act for act in acts if act["kind"] == "bundle-adoption"
                    and act["payload"]["bundle"]["id"] == legacy_id)
    adoption["payload"]["bundle"] = members("v109")[legacy_id]
    sale = next(act["payload"]["member"]["finding"] for act in acts if act["kind"] == "member-transition"
                and act["payload"]["family"]["id"] == h.family_id("no1099b", "st"))
    assert sale["value"]["proceeds"] == 1000
    sid, _, keys = sale["fact_id"].partition("|")
    h._add(acts, "assertion", {"finding": h._attested("demo.track2.legacy-proceeds", f"{sid}.proceeds|{keys}", 9999)})
    result = rr.saved_output(candidate, h.renumber(acts), "demo.track2.legacy-companion")
    assert result == {"outcome": "refused", "error": "refusal", "message": "RETIRED_SALE_COMPANION"}, result


def flag_correction_control() -> None:
    h = rr._get_harness()
    candidate = rr.resolve_core("v110")
    for term, line in zip(TERMS, ("1b", "8b"), strict=True):
        case = Case(f"flag-correction.{term}", "w", term, "BOX_1G_AMOUNT_WITHOUT_FLAG")
        acts = sale_only(make_acts(case))
        result = run(candidate, acts, case.name)
        target_type = h.member_fact("w", term)
        group, = [group for group in result["model"]["questionGroups"]
                  if group["answerTarget"]["factTypeId"] == target_type]
        target = sale_field_target(group)
        assert target.field == BOX_1G_FLAG
        member = next(act["payload"] for act in acts if act["kind"] == "member-transition"
                      and act["payload"]["family"]["id"] == h.family_id("w", term))
        base = durable_seed(candidate, acts, member)
        with TemporaryDirectory() as directory:
            log = ActLog(Path(directory), tax_registry())
            revision = log.append_batch(base, expected_revision=0)
            commit_args = {
                "actor": base[-1]["actor"], "at": base[-1]["at"], "expected_revision": revision,
                "submission_id": f"demo.track2.flag-correction.{term}",
            }
            assert correct_sale_field(log, question_group=group, value="yes", **commit_args) == revision + 1
            edit = log.read().acts[-1]
            before = member["member"]["finding"]
            assert edit["payload"]["finding"]["fact_id"] == before["fact_id"] == target.fact_id
            assert edit["payload"]["finding"]["value"] == {**before["value"], BOX_1G_FLAG: "yes"}
        corrected = run(candidate, h.renumber([*acts, edit]), case.name + ".fixed")
        gate = row_for(corrected, h.family_id("w", term) + ".member-validation.synthesized")
        assert gate["disposition"] == "published"
        assert numeric_line(corrected, PREFIX + "rule.schedule-d-line" + line) == ("published", None, Decimal(-980))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--capture-pins", type=Path)
    args = parser.parse_args()
    if args.controls:
        inventory_and_admission_control()
        coverage_controls()
        recording_control()
        legacy_companion_control()
        flag_correction_control()
        print("passed inventory, legacy companion refusal, coverage and correction controls")
        return
    selected = [case for case in cases() if args.case is None or case.name in args.case]
    assert selected
    pins = {}
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for name, columns, snapshots in executor.map(compare_case, selected):
            pins[name] = snapshots
            print(f"{name}: {columns} derived attachment rows", flush=True)
    changed = [name for name, snapshots in pins.items() if snapshots["v109"] != snapshots["v110"]]
    assert changed == [case.name for case in selected]
    if args.capture_pins:
        assert args.case is None, "capture the entire synthetic corpus together"
        with args.capture_pins.open("x", encoding="utf-8") as output:
            output.write(json.dumps(pins, sort_keys=True, indent=2) + "\n")
    else:
        expected = json.loads(Path(__file__).with_name("track2-synthetic-pins.json").read_bytes())
        if args.case is None:
            assert set(expected) == set(pins)
        assert all(snapshots == expected[name] for name, snapshots in pins.items())
    print(f"{len(pins)} agreeing pairs, {2 * len(pins)} saved runs, zero errors, "
          f"{len(changed)} expected cross-core surface changes", flush=True)


if __name__ == "__main__":
    main()
