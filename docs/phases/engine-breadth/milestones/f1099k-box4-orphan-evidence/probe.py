"""P0 probe: Form 1099-K box 4 findings with no matching statement on core v120.

Builds synthetic demo.* returns the way tests/test_f1099k_box4_withholding_live.py
builds them, runs the real coordinator, and tries each recorder the product
offers against each route. Prints a JSON summary with dispositions, question
kinds, refusal messages and display labels only.

    python3 docs/phases/engine-breadth/milestones/f1099k-box4-orphan-evidence/probe.py
"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import json
from os import devnull
from pathlib import Path
import sys
import tempfile
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO))

from packages.kernel.act_log import ActLog  # noqa: E402
from packages.kernel.currency import compute_currency  # noqa: E402
from packages.kernel.facts import fact_id_for, facts_of  # noqa: E402
from packages.kernel.findings import companion_registry_for_package, package_in_force, project  # noqa: E402
from packages.tax import f1099k_box4 as box4  # noqa: E402
from packages.tax.f1099k_statement_recording import (  # noqa: E402
    FAMILY_ID,
    record_f1099k_box4_durably,
    record_f1099k_no_statements_durably,
    record_f1099k_statement_durably,
    retract_f1099k_statement_durably,
    withdraw_f1099k_statement_answer_durably,
)
from packages.tax.f1099k_statement_review import prepare_f1099k_statement_review  # noqa: E402
from tests.helpers.current_core_returns import state_taxpayer_facts  # noqa: E402
from tests.test_f1099k_box4_withholding_live import (  # noqa: E402
    AMOUNT_QUESTION,
    AT,
    CLOSURE_QUESTION,
    KEYS_A,
    REVIEW_QUESTION,
    adoption,
    answer,
    close,
    journal,
    line,
    provenance,
    saved,
)
from tests.test_form_1099_k_income import _splice_many, _supported_answers  # noqa: E402
from tests.test_form_1099_withholding import USER  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402
from tools.sale_amounts_migration import act_finding  # noqa: E402

LEGACY_ID = "demo.fk.f1099k.box4"
DERIVED_STATEMENT = "stmt.demo.platform.a.2025.demo.k1"
KEYS_DERIVED = {**KEYS_A, "statement": DERIVED_STATEMENT}


def base() -> list[dict[str, Any]]:
    harness = rr._get_harness()
    acts = harness.answer(harness.opened(), **harness.honest(set()))
    acts = harness.say(acts, "tax.us.2025.f1099b.no-sale-box4-present", "no", "demo.f1099k-box4.no-b")
    return state_taxpayer_facts(acts, core="v88")


def orphan(statement: str = "demo.stmt.a") -> list[dict[str, Any]]:
    """Entities and a legacy box 4 assertion with no box 1a, as the live test builds them."""
    acts = [
        act for act in _splice_many([], statements=[(150.0, None)])
        if act["kind"] == "entity-introduced" or act_finding(act).get("fact_id", "").startswith(box4.LEGACY_BOX4 + "|")
    ]
    return [json.loads(json.dumps(act).replace("demo.stmt.a", statement)) for act in acts]


def page(run: dict[str, Any]) -> dict[str, Any]:
    field = line(run, "25b")
    out: dict[str, Any] = {"disposition": field["disposition"]}
    if "value" in field:
        out["value"] = str(field["value"])
    if field.get("activeCodes"):
        out["codes"] = field["activeCodes"]
    reasons = []
    for reason in field.get("reasons", []):
        sentence = reason["sentence"]
        kind = ("review" if sentence.startswith(REVIEW_QUESTION) else "amount" if sentence.startswith(AMOUNT_QUESTION)
                else "closure" if sentence.startswith(CLOSURE_QUESTION) else None)
        if kind is not None:
            reasons.append({"kind": kind, **({"statementLabel": reason["statementLabel"]} if "statementLabel" in reason else {})})
    out["box4Questions"] = reasons
    refs = {ref["groupId"] for ref in field.get("questionRefs", [])}
    targets = sorted(
        group["answerTarget"]["factId"] for group in run["model"]["questionGroups"]
        if group["id"] in refs and group["question"].startswith((REVIEW_QUESTION, AMOUNT_QUESTION))
    )
    if targets:
        out["answerTargets"] = targets
    return out


def attempt(call: Callable[[], Any]) -> dict[str, Any]:
    try:
        result = call()
    except Exception as exc:  # the recorders refuse with ValueError subclasses
        return {"result": "refused", "error": type(exc).__name__, "message": str(exc)}
    if isinstance(result, dict) and "schema" in result:
        statement = result.get("statement")
        return {"result": "shown", "closedEmpty": bool(result.get("closedEmpty")),
                "statementKeys": statement["keys"] if isinstance(statement, dict) else None}
    return {"result": "saved", "revision": result.get("revision") if isinstance(result, dict) else None}


def statement(log: ActLog, note: str, ref: str, **options: Any) -> Any:
    answers = _supported_answers()
    return record_f1099k_statement_durably(
        log, log.registry, payer_id="demo.platform.a", statement_ref=ref, box1a=880.0,
        evidence_id=f"demo.f1099k-box4-orphan.{note}.evidence",
        answers=answers,
        answer_evidence_ids={fact: f"demo.f1099k-box4-orphan.{note}.{i}" for i, fact in enumerate(answers)},
        **{"box4": 150.0, **options}, **provenance(log, f"orphan.{note}"),
    )


def recorders(log: ActLog, keys: dict[str, str], note: str) -> dict[str, Any]:
    reg = log.registry
    return {
        "prepare_f1099k_statement_review(statement_keys=orphan keys)": attempt(lambda: prepare_f1099k_statement_review(
            log, reg, review_id=f"demo.{note}.review", shown_at=AT, statement_keys=keys)),
        "prepare_f1099k_statement_review(no keys)": attempt(lambda: prepare_f1099k_statement_review(
            log, reg, review_id=f"demo.{note}.review", shown_at=AT)),
        "record_f1099k_box4_durably": attempt(lambda: answer(log, [(keys, 150.0)], f"orphan.{note}.amount")),
        "record_f1099k_box4_durably(corrected=True)": attempt(
            lambda: answer(log, [(keys, 150.0)], f"orphan.{note}.amount-corrected", corrected=True)),
        "retract_f1099k_statement_durably": attempt(lambda: retract_f1099k_statement_durably(
            log, reg, statement_keys=keys, **provenance(log, f"orphan.{note}.remove"))),
        "withdraw_f1099k_statement_answer_durably": attempt(lambda: withdraw_f1099k_statement_answer_durably(
            log, reg, current_findings=[current_box4(log, keys)], **provenance(log, f"orphan.{note}.withdraw"))),
        "record_f1099k_no_statements_durably": attempt(lambda: record_f1099k_no_statements_durably(
            log, reg, evidence_id=f"demo.f1099k-box4-orphan.{note}.none", **provenance(log, f"orphan.{note}.none"))),
    }


def current_box4(log: ActLog, keys: dict[str, str]) -> str:
    contents = log.read()
    state = project(contents.acts, companion_registry_for_package(log.registry, package_in_force(contents.acts)))
    current = compute_currency(state).current_finding_ids
    identity = tuple(sorted(keys.items()))
    wanted = {fact_id_for(box4.LEGACY_BOX4, identity), fact_id_for(box4.BOX4, identity)}
    found, = (fid for fid in current if state.findings[fid]["fact_id"] in wanted)
    return found


def raw_box1a_removal(log: ActLog, keys: dict[str, str]) -> None:
    """A box 1a member removal written outside the recorder, leaving box 4 current."""
    contents = log.read()
    state = project(contents.acts, companion_registry_for_package(log.registry, package_in_force(contents.acts)))
    (family, version, scope), head = next(
        (chain, head) for chain, head in state.horizon_state.current_by_chain.items() if chain[0] == FAMILY_ID)
    log.append_batch([{
        "schema": "act.v1", "act_id": "demo.f1099k-box4-orphan.raw-remove", "kind": "member-transition",
        "actor": USER, "at": AT, "committed_against": contents.revision,
        "payload": {
            "family": {"id": family, "version": version}, "scope": dict(scope),
            "member": {"action": "remove", "fact_id": fact_id_for(box4.BOX1A, tuple(sorted(keys.items())))},
            "successor": {"id": "demo.f1099k-box4-orphan.h-removed", "predecessor": head},
        },
    }], expected_revision=contents.revision)


def run(tmp: Path, log: ActLog, version: str, note: str) -> dict[str, Any]:
    return saved(tmp / note, log.read().acts, version, note)


def probe(tmp: Path) -> dict[str, Any]:
    start = base()
    empty = _splice_many(start, statements=[])
    out: dict[str, Any] = {}

    # Route 1: a v119-recorded box 4 assertion with no box 1a, keys outside the recorder's shape.
    log = journal(tmp / "r1", [*empty, *orphan()], "v120")
    close(log, "r1")
    case: dict[str, Any] = {"page": page(run(tmp, log, "v120", "r1"))}
    case["recorders"] = recorders(log, KEYS_A, "r1")
    case["recorders"]["record_f1099k_statement_durably(payer, ref=demo.stmt.a)"] = attempt(
        lambda: statement(log, "r1.record", "demo.stmt.a"))
    close(log, "r1.after")
    case["pageAfterNewStatement"] = page(run(tmp, log, "v120", "r1.after"))
    out["route1-legacy-box4-only"] = case

    # Route 1, keys in the recorder's own shape: re-recording the statement binds the amount today.
    log = journal(tmp / "r1d", [*empty, *orphan(DERIVED_STATEMENT)], "v120")
    close(log, "r1d")
    case = {"page": page(run(tmp, log, "v120", "r1d"))}
    case["recorders"] = {"record_f1099k_statement_durably(payer, ref=demo.k1)": attempt(
        lambda: statement(log, "r1d.record", "demo.k1"))}
    close(log, "r1d.after")
    case["pageAfterRecord"] = page(run(tmp, log, "v120", "r1d.after"))
    out["route1-legacy-box4-only-recorder-keys"] = case

    # Route 1 before upgrade: a v119 log holding the orphan, then the v120 upgrade save.
    log = journal(tmp / "r1u", [*empty, *orphan()], "v119")
    case = {"pageV119": page(run(tmp, log, "v119", "r1u"))}
    old = log.read()
    case["recorders"] = {"record_f1099k_box4_durably(adoption=v120, amounts=[])": attempt(
        lambda: answer(log, [], "orphan.r1u.upgrade", adoption=adoption(old.acts, "v120")))}
    out["route1-upgrade-from-v119"] = case

    # Route 2: a statement removed through the product after its box 4 was entered on v120.
    log = journal(tmp / "r2", _splice_many(start, statements=[(0.0, None)]), "v120")
    answer(log, [(KEYS_A, 150.0)], "orphan.r2")
    close(log, "r2")
    case = {"pageBefore": page(run(tmp, log, "v120", "r2.before"))}
    case["recorders"] = {"retract_f1099k_statement_durably": attempt(lambda: retract_f1099k_statement_durably(
        log, log.registry, statement_keys=KEYS_A, **provenance(log, "orphan.r2.remove")))}
    case["pageAfterRemoval"] = page(run(tmp, log, "v120", "r2.removed"))
    close(log, "r2.after")
    case["pageAfterClosure"] = page(run(tmp, log, "v120", "r2.after"))
    out["route2-product-removal"] = case

    # Route 2b: a box 1a removal written outside the recorder leaves the successor box 4.
    log = journal(tmp / "r2b", _splice_many(start, statements=[(0.0, None)]), "v120")
    answer(log, [(KEYS_A, 150.0)], "orphan.r2b")
    close(log, "r2b")
    raw_box1a_removal(log, KEYS_A)
    case = {"page": page(run(tmp, log, "v120", "r2b"))}
    case["recorders"] = recorders(log, KEYS_A, "r2b")
    case["pageAfterNoStatementsAnswer"] = page(run(tmp, log, "v120", "r2b.after"))
    out["route2b-raw-box1a-removal"] = case

    # Route 3: a corrected statement through the product keeps its identity and box 4.
    log = journal(tmp / "r3", _splice_many(start, statements=[]), "v120")
    statement(log, "r3", "demo.k1")
    statement(log, "r3.corrected", "demo.k1", corrected=True, box4=151.0)
    close(log, "r3")
    out["route3-product-correction"] = {"page": page(run(tmp, log, "v120", "r3"))}
    return out


def append(log: ActLog, rows: list[tuple[str, dict[str, Any]]], note: str) -> None:
    contents = log.read()
    log.append_batch([
        {"schema": "act.v1", "act_id": f"demo.f1099k-box4-orphan.{note}.{index}", "kind": kind, "actor": USER,
         "at": AT, "committed_against": contents.revision + index, "payload": payload}
        for index, (kind, payload) in enumerate(rows)
    ], expected_revision=contents.revision)


def no_statement_evidence(note: str, keys: dict[str, str], finding_id: str, value: float) -> tuple[str, dict[str, Any]]:
    return ("evidence-submitted", {"evidence": {
        "schema": "evidence.v1", "id": f"demo.f1099k-box4-orphan.{note}.evidence",
        "kind": "tax.personal-item-sale.f1099k-statement-answer",
        "label": "Box 4 amount reviewed: no matching Form 1099-K",
        "content": {"submission_id": f"demo.f1099k-box4-orphan.{note}", "statement": keys,
                    "target": finding_id, "shown": value, "answer": "no-matching-statement"},
    }})


def design(tmp: Path) -> dict[str, Any]:
    """The acts the proposed recorder would stage, written directly; no product code changes."""
    from unittest import mock

    from packages.tax import f1099k_statement_recording as recording

    start = base()
    empty = _splice_many(start, statements=[])
    out: dict[str, Any] = {}

    # Answer 1 on route 1: no Form 1099-K shows this amount. Retract the legacy plain assertion.
    log = journal(tmp / "d1", [*empty, *orphan()], "v120")
    close(log, "d1")
    append(log, [no_statement_evidence("d1", KEYS_A, LEGACY_ID, 150.0),
                 ("finding-retracted", {"finding_id": LEGACY_ID})], "d1")
    result = run(tmp, log, "v120", "d1")
    state = project(log.read().acts, companion_registry_for_package(log.registry, package_in_force(log.read().acts)))
    out["route1-answer-no-statement"] = {
        "page": page(result),
        "legacyFindingKeptInHistory": LEGACY_ID in state.findings,
        "legacyFindingCurrent": LEGACY_ID in compute_currency(state).current_finding_ids,
    }

    # Answer 2 on route 1: here is the matching statement. The recorder body, handed the orphan's own keys.
    log = journal(tmp / "d2", [*empty, *orphan()], "v120")
    close(log, "d2")
    with mock.patch.object(recording, "statement_entity_id", lambda key: KEYS_A["statement"]):
        saved_statement = statement(log, "d2.record", "demo.stmt.a")
    close(log, "d2.after")
    result = run(tmp, log, "v120", "d2")
    new_box4 = next(fid for fid in saved_statement["finding_ids"] if fid.startswith("f1099k.b4.finding."))
    state = saved_statement["state"]
    out["route1-answer-matching-statement"] = {
        "page": page(result),
        "statementKeys": saved_statement["statement_keys"],
        "newBox4Reachable": new_box4 in reachable_ids(result),
        "legacyFindingCurrent": LEGACY_ID in compute_currency(state).current_finding_ids,
    }

    # Route 2b: retract the successor member, which advances the box 4 horizon.
    log = journal(tmp / "d3", _splice_many(start, statements=[(0.0, None)]), "v120")
    answer(log, [(KEYS_A, 150.0)], "orphan.d3")
    close(log, "d3")
    raw_box1a_removal(log, KEYS_A)
    successor = current_box4(log, KEYS_A)
    contents = log.read()
    state = project(contents.acts, companion_registry_for_package(log.registry, package_in_force(contents.acts)))
    b4 = {"id": box4.FAMILY, "version": "v1"}
    (_, _, scope), head = next((chain, head) for chain, head in state.horizon_state.current_by_chain.items()
                               if chain[0] == box4.FAMILY)
    append(log, [no_statement_evidence("d3", KEYS_A, successor, 150.0), ("member-transition", {
        "family": b4, "scope": dict(scope),
        "member": {"action": "remove", "fact_id": fact_id_for(box4.BOX4, tuple(sorted(KEYS_A.items())))},
        "successor": {"id": "demo.f1099k-box4-orphan.d3.h", "predecessor": head},
    })], "d3")
    case: dict[str, Any] = {"pageAfterRetraction": page(run(tmp, log, "v120", "d3"))}
    close(log, "d3.after")
    case["pageAfterClosure"] = page(run(tmp, log, "v120", "d3.after"))
    out["route2b-answer-no-statement"] = case

    # Route 1 on upgrade: adopt v120 without the coverage refusal, then answer 1.
    log = journal(tmp / "d4", [*empty, *orphan()], "v119")
    log.append_batch([adoption(log.read().acts, "v120")], expected_revision=log.read().revision)
    close(log, "d4")
    case = {"pageAfterAdoption": page(run(tmp, log, "v120", "d4"))}
    append(log, [no_statement_evidence("d4", KEYS_A, LEGACY_ID, 150.0),
                 ("finding-retracted", {"finding_id": LEGACY_ID})], "d4")
    case["pageAfterAnswer"] = page(run(tmp, log, "v120", "d4.after"))
    out["route1-upgrade-then-answer"] = case
    return out


def reachable_ids(run_result: dict[str, Any]) -> set[str]:
    model = run_result["model"]
    graph = model["explanationGraph"]
    pending = [graph["roots"][model["sectionRoots"]["line-25b"]["root"]]["target"]]
    visited: set[str] = set()
    while pending:
        key = pending.pop()
        if key not in visited:
            visited.add(key)
            pending.extend(edge["target"] for edge in graph["nodes"][key]["edges"])
    return {graph["nodes"][key]["id"] for key in visited}


def labels(tmp: Path) -> dict[str, Any]:
    """Two statements that share both statement and payer labels, and what else is recorded for each."""
    out: dict[str, Any] = {}
    start = base()
    for note, build in (
        ("two-payers-same-labels", lambda log: answer(log, [(KEYS_A, 0.29), ({**KEYS_A, "payer": "demo.platform.b",
                                                                              "statement": "demo.stmt.b"}, 0.29)], "lab")),
        ("one-payer-two-statements", None),
    ):
        if build is not None:
            log = journal(tmp / note, _splice_many(start, statements=[(0.0, None), (0.0, None)]), "v120")
            build(log)
        else:
            log = journal(tmp / note, _splice_many(start, statements=[]), "v120")
            statement(log, "lab1", "demo.k1", box4=0.29)
            statement(log, "lab2", "demo.k2", box4=0.29)
        close(log, note)
        result = run(tmp, log, "v120", note)
        contents = log.read()
        state = project(contents.acts, companion_registry_for_package(log.registry, package_in_force(contents.acts)))
        facts = facts_of(state.fact_state)
        current = compute_currency(state).current_finding_ids
        order = [eid for eid, entity in state.fact_state.entities.items()
                 if entity.status == "current" and entity.entity.get("kind") == "tax.us.1099k-statement"]
        rows = []
        for fid in sorted(current):
            fact = facts.get(state.findings[fid]["fact_id"])
            if fact is None or fact.fact_type_id != box4.BOX4:
                continue
            keys = dict(fact.keys)
            box1a = fact_id_for(box4.BOX1A, tuple(sorted(keys.items())))
            box1a_value, = (state.findings[g]["value"] for g in current if state.findings[g]["fact_id"] == box1a)
            rows.append({
                "pinLabel": result["model"]["pinLabels"].get(fid),
                "statementLabel": state.fact_state.entities[keys["statement"]].entity["label"],
                "payerLabel": state.fact_state.entities[keys["payer"]].entity["label"],
                "samePayerEntityAsOther": None,
                "entryOrder": order.index(keys["statement"]) + 1,
                "box1a": box1a_value,
                "box4": state.findings[fid]["value"],
                "_payer": keys["payer"],
            })
        payers = [row.pop("_payer") for row in rows]
        for row, payer in zip(rows, payers):
            row["samePayerEntityAsOther"] = payers.count(payer) > 1
        out[note] = {"line25b": page(result)["disposition"], "value": page(result).get("value"), "statements": rows}
    return out


def main() -> None:
    with tempfile.TemporaryDirectory() as directory, open(devnull, "w") as sink:
        tmp = Path(directory)
        with redirect_stdout(sink), redirect_stderr(sink):
            summary = {"routes": probe(tmp), "design": design(tmp), "labels": labels(tmp)}
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
