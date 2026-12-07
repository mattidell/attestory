"""Form 1099-B box 4 answered "no" asks nothing more, on the current core.

Eight lists run once each through ``live_coordinate_run`` and the saved
page. A statement whose box 4 the filer said shows no withholding needs no
amount, so lines 25b and 25d publish without the box 4 question. The
question is asked only where an amount is still owed: a statement answered
"yes" with no amount, a second statement left unanswered, or a return that
never answers whether a box 4 amount stands without a sale.

The finish completes the return from the base return but never adds or
removes a box 4 fact: each run checks that, and the "unanswered" case
withholds the return-level answer so the base return cannot supply it.

Live: each case is one coordinate run with page rendering, several seconds
each, above the fast-lane budget. Synthetic ``demo.*`` data only.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tools import recorded_replay as rr

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
P = "tax.us.2025."
AMOUNT = P + "f1099b.statement-box4-withholding"
REPORTED = P + "f1099b.statement-box4-withholding-reported"
PRESENT = P + "f1099b.no-sale-box4-present"
EFFECTIVE = P + "f1099b.no-sale-box4-effective-presence"
BOX7 = P + "f1099b.statement-box7-loss-not-allowed"
QUESTION = core_v1.load_content("input-question.f1099b-box4.v2.json")["question"]
PRESENT_QUESTION = core_v1.load_content("input-question.f1099b-no-sale-box4-present.v1.json")["question"]
ASKS = ("yes-no-amount", "mixed-no-unanswered", "no-return-unanswered")
CASES = (*ASKS, "one-no", "two-sales-one-no", "no-with-200", "second-subject-no", "no-1099b")
Acts = list[dict[str, Any]]


def _statement_answer(h: Any, acts: Acts, fact: str, value: object, tag: str, statement: str = "s0") -> None:
    if fact not in h._adopted(acts):
        bundle = h.bundle_for(fact, h.CONTENT)
        assert bundle is not None
        h._add(acts, "bundle-adoption", {"bundle": bundle})
    fact_id = h.fact_id_for(fact, (("statement", f"demo.sfa.b4n.{statement}.statement"), ("tax-year", h.YEAR)))
    h._add(acts, "assertion", {"finding": h._attested("demo.b4n." + tag, fact_id, value)})


def _fixture(case: str) -> Acts:
    h = rr._get_harness()
    acts: Acts = h.opened()
    kind, term = ("noncovered", "lt") if case == "second-subject-no" else ("covered", "st")
    count = 0 if case == "no-1099b" else 2 if case in {"two-sales-one-no", "mixed-no-unanswered"} else 1
    for i in range(count):
        acts = h.sale(acts, kind, term, proceeds=5000, basis=4000, tag=f"b4n.s{i}")
    if case == "two-sales-one-no":
        # Both sales on the first sale's statement and broker.
        raw = json.dumps(acts)
        for key in ("broker", "statement"):
            raw = raw.replace(f"demo.sfa.b4n.s1.{key}", f"demo.sfa.b4n.s0.{key}")
        seen: set[str] = set()
        kept: Acts = []
        for act in json.loads(raw):
            if act["kind"] == "entity-introduced":
                ident = act["payload"]["entity"]["id"]
                if ident in seen:
                    continue
                seen.add(ident)
            kept.append(act)
        acts = h.renumber(kept)
    answers = h.honest({kind} if count else set())
    answers.update(h.honest_exception1(acts))
    acts = h.answer(acts, **{k: v for k, v in answers.items() if v is not None})
    if count:
        _statement_answer(h, acts, BOX7, "no", "box7.s0")
        _statement_answer(h, acts, REPORTED, "yes" if case == "yes-no-amount" else "no", "reported.s0")
        if case == "mixed-no-unanswered":
            # Only box 7 is answered on the second statement. Its box 4 stays
            # open, so the first statement's "no" must not satisfy it.
            _statement_answer(h, acts, BOX7, "no", "box7.s1", statement="s1")
        if case == "no-with-200":
            _statement_answer(h, acts, AMOUNT, 200, "amount.s0")
    acts = h.say(acts, PRESENT, "no", "b4n.present")
    if case == "no-return-unanswered":
        acts = h.strip(acts, PRESENT)
    return cast(Acts, h.renumber(acts))


def _facts(acts: Acts, fact: str) -> list[dict[str, Any]]:
    return [f for a in acts if isinstance(f := a.get("payload", {}).get("finding"), dict)
            and str(f.get("fact_id", "")).startswith(fact + "|")]


def _field(model: dict[str, Any], line: str) -> dict[str, Any]:
    return next(cast(dict[str, Any], s) for s in model["sections"] if s["field"]["id"] == P + "form1040.line-" + line)


def _sentences(section: dict[str, Any]) -> list[str]:
    return [r["sentence"] for r in section["resolved"].get("reasons", [])]


def _run(acts: Acts, case: str, root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    h = rr._get_harness()
    core = rr.resolve_core(core_v1.PACKAGE_VERSION)
    withhold = (PRESENT,) if case == "no-return-unanswered" else ()
    with h.loader_entries(core):
        finished = h._handover(h._finish(
            acts, package_path=core.package_path, package_version=core.version, release_path=core.release_path,
            release_version=core.release_version, note="demo.b4n." + case, withhold=withhold,
        ), surface=core.surface(), reconfirm=True)
        for fact in (AMOUNT, REPORTED, PRESENT):
            assert _facts(acts, fact) == _facts(finished, fact), fact
        cap = WorkspaceCapability(root / "L")
        outcome = live_coordinate_run(
            cap, repo_root=REPO, authoritative_acts=finished, workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": h.YEAR}, scope_user=h.ccr.USER,
            request={"schema": "run-request.v1"}, run_id="demo.b4n." + case, governance_pins=[],
            surface=core.surface(), output_name="out.json",
        )
    assert outcome.refusal is None
    assert outcome.output_path is not None and outcome.presentation_path is not None
    report = cast(dict[str, Any], json.loads(outcome.output_path.read_text()))
    assert report["stop_reason"] == "saturated"
    projected = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text()))
    text = _render_page(REPO, cap, outcome.presentation_path).decode()
    marker = "const MODEL = Object.freeze("
    saved, _ = json.JSONDecoder().raw_decode(text, text.index(marker) + len(marker))
    assert saved == projected
    return cast(dict[str, Any], saved), report


@pytest.mark.parametrize("case", CASES)
def test_box4_no_needs_no_amount(case: str, tmp_path: Path) -> None:
    acts = _fixture(case)
    # Hand values: the wage return withholds 4500; "no" adds no Form 1099-B
    # withholding; the one explicit box 4 amount adds 200, so 4700 in all.
    assert [f["value"] for f in _facts(acts, P + "w2.box2-withholding")] == [4500]
    if case != "no-with-200":
        assert _facts(acts, AMOUNT) == []
    model, report = _run(acts, case, tmp_path)
    line25b, line25d = _field(model, "25b"), _field(model, "25d")
    if case in ASKS:
        rows = {r["artifact_id"]: r for r in report["dispositions"]}
        wanted, missing = (PRESENT_QUESTION, EFFECTIVE) if case == "no-return-unanswered" else (QUESTION, AMOUNT)
        row = rows[P + "rule.form1040-line25b"]
        assert (row["disposition"], row["code"], row["missing"]) == ("blocked", "DEPENDENCY_ABSENT", [missing])
        if case == "no-return-unanswered":
            # Line 25b reads the derived presence; that rule names the answer.
            row = rows[P + "rule.f1099b.no-sale-box4-effective-presence"]
            assert (row["disposition"], row["code"], row["missing"]) == ("blocked", "DEPENDENCY_ABSENT", [PRESENT])
        for section in (line25b, line25d):
            assert section["resolved"]["disposition"] == "blocked"
            assert _sentences(section) == [wanted]
        if case == "mixed-no-unanswered":
            assert [f["value"] for f in _facts(acts, REPORTED)] == ["no"]
        if case == "no-return-unanswered":
            assert _facts(acts, PRESENT) == []
        return
    hand25b = 200 if case == "no-with-200" else 0
    assert line25b["resolved"]["value"] == hand25b
    assert line25d["resolved"]["value"] == 4500 + hand25b
    assert line25b["resolved"]["disposition"] != "blocked"
    assert line25d["resolved"]["disposition"] == "published_value"
    assert not any(QUESTION in sentence or PRESENT_QUESTION in sentence
                   for section in model["sections"] for sentence in _sentences(section))
