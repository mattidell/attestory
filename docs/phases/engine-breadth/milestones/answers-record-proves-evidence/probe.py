"""P0 cases: the three proved answers on core v110 and on the scratch successor.

Every case is a real ``live_coordinate_run`` (``tools/recorded_replay.saved_output``)
on the committed v110 and on the scratch core ``scratch_core.py`` builds.
Synthetic demo.* data only. Run from the repository root:

    PYTHONPATH=. python3 <this file> --core effective=<dir> [--core NAME=<dir> ...] [--workers N]

Each ``--core`` names a scratch directory ``scratch_core.py`` built (it holds
core.json). Writes probe-output.json beside itself: per case, the v110 run
and one run per named core. Cases run in parallel worker processes.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import json
import multiprocessing
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
for entry in (str(REPO), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tools import recorded_replay as rr  # noqa: E402

OUT = HERE / "probe-output.json"
P = "tax.us.2025."
SCOPE = P + "f1098-scope.no-mortgage-statement"
INT = P + "line2a-scope.no-f1099int-tax-exempt"
OD = P + "ctc.no-other-dependent"
QUESTIONS = {
    "m1": "Did you receive a Form 1098",
    "l2a": "tax-exempt interest on a Form 1099-INT",
    "ctc": "besides the children you counted",
}
WATCH = (
    "deductions.line-12e", "schedule-a.line8a", "tax-exempt-interest.line2a-total",
    "interest.b8-tax-exempt-subtotal", "ctc.sch8812.line-6", "odc.dependent-present",
    "odc.child-count", "odc.relative-count", "odc.child-marked-conflict", "odc.relative-marked-conflict",
    "payments.line35a-refunded", "payments.line37-amount-owed", "payments.line34-overpayment",
    "f1098-scope.no-mortgage-statement", "line2a-scope.no-f1099int-tax-exempt", "ctc.no-other-dependent",
)
RULES = (
    "form1040-line12e", "form1040-line2a", "ctc-sch8812-line-6", "odc-dependent-present",
    "odc-child-marked-conflict", "odc-relative-marked-conflict", "f1099int-b8-subtotal",
    "line2a-scope.f1099int-tax-exempt-recorded", "ctc.other-dependent-marked", "f1098-scope.statement-recorded",
)
# The line each answer holds first; its blocked sentences are recorded verbatim.
KEY_LINES = ("2a", "12e", "8812-6")
CLOSURE = {
    "f1098": P + "f1098.source-closure",
    "b8": P + "f1099int.b8.source-closure",
    "child": P + "odc.child-roster.source-closure",
    "relative": P + "odc.relative-roster.source-closure",
}


def complete(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Make a pre-v81 synthetic return complete on v110: no sale on any sale family.

    States the taxpayer's age and blindness false, opens every v81 sale family
    and closes it with the filer's honest no-sale answers, and answers the
    no-sale Form 1099-B box 4 question (the recorded corpus does the same).
    """
    from tests.helpers import current_core_returns as ccr
    h = rr._get_harness()
    acts = ccr.state_taxpayer_facts(copy.deepcopy(acts), core="v88")
    for name in h.OPEN_BUNDLES:
        h.adopt(acts, name)
    for kind in ("noncovered", "no1099b", "codeb"):
        for term in h.TERMS:
            for scalar in (None, *h.SALE_KINDS[kind]["kinds"]):
                fam = h.family_id(kind, term, scalar)
                h._add(acts, "horizon-genesis", {
                    "family": {"id": fam, "version": h.SALE_KINDS[kind]["version"]},
                    "scope": {"tax-year": h.YEAR, "subject": "demo.primary"},
                    "horizon_id": f"demo.arp.{fam.removeprefix(P)}.h0",
                })
    acts = h.renumber(acts)
    acts = h.answer(acts, **h.honest(set(), new_questions=True))
    return h.say(acts, rr.PRESENT_NO_SALE_BOX4, "no", "arp.nosale")


def _t() -> Any:
    from tests import test_derived_answers as t
    return t


def _set(acts: list[dict[str, Any]], fact: str, value: Any) -> list[dict[str, Any]]:
    from tests import test_w2g_gambling as w2g
    out = copy.deepcopy(acts)
    w2g._set_answer(out, fact, value)
    return out


def _drop(acts: list[dict[str, Any]], *facts: str) -> list[dict[str, Any]]:
    from tests import test_input_questions as miq
    return miq.drop(acts, *facts)


def _odc(answer: str | None, *, child: bool = True, relative: bool = False) -> list[dict[str, Any]]:
    from tests import test_other_dependents_credit_track1 as odc
    from tests.helpers import current_core_returns as ccr
    from tests import test_w2g_gambling as w2g
    from tests.test_form_1099_withholding import _social_security_withholding, _unemployment_withholding
    from tests.test_refund_or_amount_owed_track1 import _act, _attested
    from tests.test_refund_or_amount_owed_track1 import _load as release_load
    answers: dict[str, str] = {}
    if answer is not None:
        answers[OD] = answer
    kid = "demo-child-odc"
    acts = odc.build(
        wages=50000.0,
        children={kid: odc.odc_child()} if child else None,
        relatives={"demo-dependent-odc": odc.relative()} if relative else None,
        return_answers=answers)
    if child:
        acts.append(_act(len(acts), "bundle-adoption", {"bundle": release_load("dtb-questions.bundle.json")}))
        for question, value in ccr._TIE_BREAKER_ANSWERS.items():
            fid = f"{P}dtb.child.{question}|child={kid},tax-year=2025"
            acts.append(_act(len(acts), "assertion",
                             {"finding": _attested(f"demo.arp.dtb.{question}.{kid}", fid, value)}))
    if answer is None:
        acts = _drop(acts, OD)
    acts = odc._complete(acts)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    w2g._w2g(acts, [])
    return acts


def _box8(amounts: list[float]) -> list[dict[str, Any]]:
    from tests.helpers import current_core_returns as ccr
    return ccr.add_tax_exempt_interest_1099int(_t()._return(), amounts)


def _mortgage(joint: bool = False) -> list[dict[str, Any]]:
    from tests.helpers import current_core_returns as ccr
    from tests.test_form_1099_withholding import _assert
    acts = ccr.add_mortgage_itemizer(_t()._return(joint=joint), 40000.0)
    if joint:  # core v88 asks the spouse's age and blindness on a joint return
        for fact in ("spouse-over-65", "spouse-blind"):
            _assert(acts, f"demo.arp.{fact}", P + fact, (), False)
    return acts


def case_table() -> list[tuple[str, str, Callable[[], list[dict[str, Any]]]]]:
    """(case id, question key, builder). The id says the record, the answer and the closure."""
    base = lambda: _t()._return()  # noqa: E731
    return [
        ("base", "", base),
        # Form 1098 (fact true = no statement; the question's yes records false)
        ("m1-none-silent", "m1", lambda: _drop(base(), SCOPE)),
        ("m1-stmt-silent", "m1", lambda: _drop(_mortgage(), SCOPE)),
        ("m1-stmt-agreed", "m1", _mortgage),
        ("m1-stmt-contradict", "m1", lambda: _set(_mortgage(), SCOPE, True)),
        ("m1-joint-stmt-silent", "m1", lambda: _drop(_mortgage(joint=True), SCOPE)),
        ("m1-stmt-open-silent", "m1", lambda: _drop(_mortgage(), SCOPE, CLOSURE["f1098"])),
        ("m1-stmt-open-agreed", "m1", lambda: _drop(_mortgage(), CLOSURE["f1098"])),
        ("m1-stmt-open-contradict", "m1", lambda: _set(_drop(_mortgage(), CLOSURE["f1098"]), SCOPE, True)),
        ("m1-none-open-answered", "m1", lambda: _drop(base(), CLOSURE["f1098"])),
        ("m1-none-open-silent", "m1", lambda: _drop(base(), SCOPE, CLOSURE["f1098"])),
        # Line 2a Form 1099-INT box 8 (fact "yes" = none; the question's yes records "no")
        ("l2a-none-silent", "l2a", lambda: _drop(base(), INT)),
        ("l2a-125-silent", "l2a", lambda: _drop(_box8([125.0]), INT)),
        ("l2a-125-agreed", "l2a", lambda: _box8([125.0])),
        ("l2a-125-contradict", "l2a", lambda: _set(_box8([125.0]), INT, "yes")),
        ("l2a-0-silent", "l2a", lambda: _drop(_box8([0.0]), INT)),
        ("l2a-0-answered-no", "l2a", lambda: _box8([0.0])),
        ("l2a-two-silent", "l2a", lambda: _drop(_box8([0.0, 40.0]), INT)),
        ("l2a-none-open-answered", "l2a", lambda: _drop(base(), CLOSURE["b8"])),
        ("l2a-none-open-silent", "l2a", lambda: _drop(base(), INT, CLOSURE["b8"])),
        ("l2a-125-open-silent", "l2a", lambda: _drop(_box8([125.0]), INT, CLOSURE["b8"])),
        ("l2a-125-open-agreed", "l2a", lambda: _drop(_box8([125.0]), CLOSURE["b8"])),
        # Other dependent (fact "yes" = none; the question's yes records "no")
        ("ctc-none-silent", "ctc", lambda: _drop(base(), OD)),
        ("ctc-child-silent", "ctc", lambda: _odc(None)),
        ("ctc-child-agreed", "ctc", lambda: _odc("no")),
        ("ctc-child-contradict", "ctc", lambda: _odc("yes")),
        ("ctc-relative-silent", "ctc", lambda: _odc(None, child=False, relative=True)),
        ("ctc-relative-agreed", "ctc", lambda: _odc("no", child=False, relative=True)),
        ("ctc-relative-contradict", "ctc", lambda: _odc("yes", child=False, relative=True)),
        ("ctc-both-silent", "ctc", lambda: _odc(None, relative=True)),
        ("ctc-none-open-answered", "ctc", lambda: _drop(base(), CLOSURE["child"], CLOSURE["relative"])),
        ("ctc-none-open-silent", "ctc", lambda: _drop(base(), OD, CLOSURE["child"], CLOSURE["relative"])),
        ("ctc-child-open-silent", "ctc", lambda: _drop(_odc(None), CLOSURE["child"])),
        ("ctc-child-open-agreed", "ctc", lambda: _drop(_odc("no"), CLOSURE["child"])),
    ]


def _short(name: Any) -> str:
    return str(name).replace(P + "rule.", "").replace(P, "")


EFFECTIVE = ("line2a-scope.f1099int-tax-exempt-effective", "ctc.other-dependent-effective",
             "f1098-scope.mortgage-statement-effective", "f1099int.b8-recorded-amount",
             "odc.other-dependent-marked-rows", "f1098.statement-recorded-rows")


def provenance(saved: dict[str, Any], acts: list[dict[str, Any]]) -> dict[str, Any]:
    """What each effective answer and presence helper publication pins, by kind of input."""
    findings = saved.get("findings") or {}
    recorded = {}
    for act in acts:
        finding = (act.get("payload") or {}).get("finding")
        if isinstance(finding, dict):
            recorded[str(finding.get("id"))] = _short(str(finding.get("fact_id", "")).split("|")[0])
    for act in acts:  # members recorded by member-transition
        member = ((act.get("payload") or {}).get("member") or {}).get("finding")
        if isinstance(member, dict):
            recorded[str(member.get("id"))] = _short(str(member.get("fact_id", "")).split("|")[0])
    out = {}
    for finding in findings.values():
        symbol = _short(finding.get("symbol"))
        if symbol not in EFFECTIVE:
            continue
        pins = []
        for pin in finding.get("pins", []):
            pid = str(pin.get("id"))
            if pid in findings:
                what = "derived " + _short(findings[pid].get("symbol"))
            elif pid in recorded:
                what = "recorded " + recorded[pid]
            else:
                what = _short(pid)
            pins.append(f"{pin.get('role')}: {what}")
        out[symbol] = {"value": finding.get("value"), "pins": sorted(pins)}
    return dict(sorted(out.items()))


def summarize(saved: dict[str, Any], question: str) -> dict[str, Any]:
    from tests import test_input_questions as miq
    if saved["outcome"] != "success":
        return {"outcome": saved["outcome"], "error": saved.get("error"),
                "message": str(saved.get("message", "")).split(":")[0][:160]}
    model, report = saved["model"], saved["report"]
    blocked = miq.blocked(model)
    asked = sorted(line for line, reasons in blocked.items()
                   if reasons and question and any(QUESTIONS[question] in s for s in reasons))
    lines = {}
    for finding in (saved.get("findings") or {}).values():
        short = _short(finding.get("symbol"))
        if short in WATCH:
            lines[short] = finding.get("value")
    rows = []
    for row in report.get("dispositions", []):
        artifact = _short(row.get("artifact_id", ""))
        if artifact in RULES and row.get("disposition") != "published":
            rows.append({"rule": artifact, "disposition": row.get("disposition"), "code": row.get("code"),
                         "missing": [_short(m) for m in row.get("missing", []) or []]})
    reasons = {line: blocked[line] for line in KEY_LINES if line in blocked}
    return {"outcome": "success", "blocked": len(blocked), "blocked_lines": sorted(blocked), "asked": asked,
            "reasons": reasons,
            "lines": dict(sorted(lines.items())), "rows": rows,
            "published_rules": sorted(_short(r.get("artifact_id")) for r in report.get("dispositions", [])
                                      if r.get("disposition") == "published" and _short(r.get("artifact_id")) in RULES)}


def run_case(args: tuple[str, str, tuple[tuple[str, str], ...]]) -> tuple[str, dict[str, Any]]:
    case_id, question, cores = args
    builder = dict((c, b) for c, _q, b in case_table())[case_id]
    try:
        acts = complete(builder())
    except Exception as exc:  # admission refuses some pairs while the list is built
        return case_id, {"build": f"{type(exc).__name__}: {str(exc)[:200]}"}
    import scratch_core
    out = {}
    for label, spec in cores:
        version = rr.resolve_core(spec).version
        with scratch_core.scratch_loader(version):
            saved = rr.saved_output(spec, acts, f"demo.arp.p0.{case_id}", capture_publications=True)
        out[label] = summarize(saved, question)
        if saved["outcome"] == "success":
            out[label]["effective"] = provenance(saved, acts)
    return case_id, out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--core", action="append", required=True, help="NAME=scratch directory")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    named = [tuple(item.split("=", 1)) for item in args.core]
    versions = {name: json.loads((Path(path) / "core.json").read_text(encoding="utf-8"))["version"]
                for name, path in named}
    cores = (("v110", "v110"), *((name, str(Path(path) / "core.json")) for name, path in named))
    tasks = [(c, q, cores) for c, q, _b in case_table()]
    results: dict[str, Any] = {}
    ctx = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers, mp_context=ctx) as pool:
        for case_id, row in pool.map(run_case, tasks):
            results[case_id] = row
            print(case_id, json.dumps({k: (v.get("asked"), v.get("blocked")) if isinstance(v, dict) else v
                                       for k, v in row.items()}), flush=True)
    payload = {"base": "v110", "successors": versions,
               "cases": {c: results[c] for c, _q, _b in case_table()}}
    text = json.dumps(payload, indent=1) + "\n"
    rr._check_no_local_paths(text, OUT.name)
    OUT.write_text(text, encoding="utf-8")
    print("wrote", OUT.name)


if __name__ == "__main__":
    main()
