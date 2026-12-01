"""Track 2: the dependent tie-breaker in saved presentations on core v58.

The goldens are the presentation models ``live_coordinate_run`` writes for two
synthetic returns, through the real coordinator on v58 / release v56:

1. Single parent winning a contested child:
   Single, wages $30,000, one child under 17 with a valid SSN who also lived with
   a grandparent; the filer is the parent, the grandparent is not (row 4 of the
   resolution table). The child counts for the EIC and the child tax credit; lines 19,
   27a and 28 publish.

2. Single grandparent losing child to claiming parent:
   Single, wages $18,000, a grandparent filer against a parent who will claim (row 5).
   The child counts for none of the three credits; the EIC is the credit without a
   qualifying child; lines 19, 27a and 28 publish.

Hand-checked against Schedule 8812 (2025), the Form 1040 Tax Table (2025, ``i1040gi-2025.txt``),
and the 2025 EIC parameters and table. Sources cited by line of the pdftotext text in
``temp/tax-on-taxable-income/sources/``:
- Standard deduction: Single $15,750 (``i1040gi-2025.txt:228``);
- Tax Table:
  - row 14,250-14,300, single column 1,475 (``i1040gi-2025.txt:4948``);
  - row 2,250-2,275, single column 226 (``i1040gi-2025.txt:4751``);
- Schedule 8812 ``f1040s8.txt`` and instructions ``i1040s8.txt``:
  - CTC $2,200 per qualifying child under 17 with valid SSN;
  - ACTC maximum $1,700 per child, 15% of earned income over $2,500;
- EIC parameters (``packages/content/tax/2025/parameter.eic-2025.json``) and table:
  - row 30,000-30,050, Single, 1 child: 3,261 (``i1040gi-2025.txt:3605``);
  - row 18,000-18,050, Single, 0 children: 83 (``i1040gi-2025.txt:3449``; completed limit 19,104).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
import unittest

from packages.derivation.live_session import PresentationSessionError, _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import project_presentation_v1
from packages.derivation.explanation import explain_legacy as explain, index_derived
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface
from tests.test_other_dependents_credit_track1 import (
    LINE19,
    build,
    ctc_child,
)
from tests.test_refund_or_amount_owed_track1 import (
    CONTENT,
    RELEASE_DIR,
    ROOT,
    USER,
    _act,
    _attested,
    _close_empty,
    _close_other_box4_families,
    _finish,
    _load,
)
from tests.test_refund_or_amount_owed_track2 import _add_bottom_line_answers, _add_box2_only
from tests.test_other_dependents_credit_presentation import (
    MFJ_GOLDEN as ODC_V56_MFJ_GOLDEN,
    RUN_MFJ as ODC_V56_RUN_MFJ,
    _acts_mfj as _odc_v56_acts_mfj,
    _present as _odc_v56_present,
)

PRESENTATION = ROOT / "packages" / "sample_data" / "dependent_tie_breaker" / "presentation"
PARENT_WINS_GOLDEN = PRESENTATION / "single-parent-wins-contested-child.presentation-model.v1.json"
GRANDPARENT_LOSES_GOLDEN = PRESENTATION / "single-grandparent-loses-child-to-parent.presentation-model.v1.json"
PARENT_WINS_EXACT = PRESENTATION / "single-parent-wins-contested-child.exact-pins.presentation-model.v1.json"
GRANDPARENT_LOSES_EXACT = PRESENTATION / "single-grandparent-loses-child-to-parent.exact-pins.presentation-model.v1.json"
ODC_V56_MFJ_EXACT = ODC_V56_MFJ_GOLDEN.with_name(ODC_V56_MFJ_GOLDEN.name.replace(".presentation-model.v1.json", ".exact-pins.presentation-model.v1.json"))
RUN_PARENT_WINS = "demo.dtb.presentation.single-parent-wins-contested-child"
RUN_GRANDPARENT_LOSES = "demo.dtb.presentation.single-grandparent-loses-child-to-parent"

PACKAGE_V58 = CONTENT / "package.core-calculations.v58.json"
REGISTRY_V56 = CONTENT / "published-packages.v56.json"
RELEASE_V56 = RELEASE_DIR / "demo.release.sli-worksheet-integration.2025.v56.json"
SURFACE_V58 = PublicationSurface(RELEASE_DIR, REGISTRY_V56, CONTENT)

OD = "tax.us.2025.ctc.no-other-dependent"
LINE27A = "tax.us.2025.payments.line27a"
LINE28 = "tax.us.2025.ctc.form1040-line28"
DTB_PREFIX = "tax.us.2025.dtb.child."
DTB_CLEAR_PREFIX = "tax.us.2025.dtb.child.tie-breaker-clear"
CHILD = "Synthetic demo-child-1"
_UNMAPPED = "This line's tie-breaker step has no sentence this page can show."

# One product-page sentence per in-class terminal. The path is the route on
# which that fact and answer selected the published 0 or 1.
_IN_CLASS = (
    {
        "name": "other person is not the parent",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "no",
        },
        "factType": "tax.us.2025.dtb.child.other-is-parent",
        "answer": "no",
        "path": "only",
        "sentence": f"{CHILD} counts for you. The other person is not this child's parent.",
    },
    {
        "name": "more nights with the filer",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "yes",
        },
        "factType": "tax.us.2025.dtb.child.more-nights-with-filer",
        "answer": "yes",
        "path": "only",
        "sentence": f"{CHILD} counts for you. This child lived with you for more nights than with the other person.",
    },
    {
        "name": "equal nights, filer AGI higher",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "no",
            "same-nights": "yes",
            "filer-agi-higher": "yes",
        },
        "factType": "tax.us.2025.dtb.child.filer-agi-higher",
        "answer": "yes",
        "path": "both-parents-equal-nights",
        "sentence": f"{CHILD} counts for you. Your adjusted gross income is higher than the other person's.",
    },
    {
        "name": "non-parent filer, parent will not claim, filer AGI higher",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "yes",
            "other-will-claim": "no",
            "filer-agi-higher": "yes",
        },
        "factType": "tax.us.2025.dtb.child.filer-agi-higher",
        "answer": "yes",
        "path": "parent-will-not-claim",
        "sentence": f"{CHILD} counts for you. Your adjusted gross income is higher than the other person's.",
    },
    {
        "name": "two non-parents, filer AGI higher",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "no",
            "filer-agi-higher": "yes",
        },
        "factType": "tax.us.2025.dtb.child.filer-agi-higher",
        "answer": "yes",
        "path": "two-nonparents",
        "sentence": f"{CHILD} counts for you. Your adjusted gross income is higher than the other person's.",
    },
    {
        "name": "non-parent filer, parent will not claim, filer AGI not higher",
        "published": "0",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "yes",
            "other-will-claim": "no",
            "filer-agi-higher": "no",
        },
        "factType": "tax.us.2025.dtb.child.filer-agi-higher",
        "answer": "no",
        "path": "parent-will-not-claim",
        "sentence": f"{CHILD} counts for the other person. Your adjusted gross income is not higher than the other person's.",
    },
    {
        "name": "fewer nights, other person will claim",
        "published": "0",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "no",
            "same-nights": "no",
            "other-will-claim": "yes",
        },
        "factType": "tax.us.2025.dtb.child.other-will-claim",
        "answer": "yes",
        "path": "fewer-nights",
        "sentence": f"{CHILD} counts for the other person. The other person will claim this child, or you do not know whether they will.",
    },
    {
        "name": "non-parent filer, parent will claim",
        "published": "0",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "yes",
            "other-will-claim": "yes",
        },
        "factType": "tax.us.2025.dtb.child.other-will-claim",
        "answer": "yes",
        "path": "parent-will-claim",
        "sentence": f"{CHILD} counts for the other person. The other person will claim this child, or you do not know whether they will.",
    },
    {
        "name": "equal nights, filer AGI not higher, other person will not claim",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "no",
            "same-nights": "yes",
            "filer-agi-higher": "no",
            "other-will-claim": "no",
        },
        "factType": "tax.us.2025.dtb.child.other-will-claim",
        "answer": "no",
        "path": "equal-nights",
        "sentence": f"{CHILD} counts for you. The other person will not claim this child.",
    },
    {
        "name": "fewer nights, other person will not claim",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "no",
            "same-nights": "no",
            "other-will-claim": "no",
        },
        "factType": "tax.us.2025.dtb.child.other-will-claim",
        "answer": "no",
        "path": "fewer-nights",
        "sentence": f"{CHILD} counts for you. The other person will not claim this child.",
    },
    {
        "name": "two non-parents, filer AGI not higher, other person will not claim",
        "published": "1",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "no",
            "filer-agi-higher": "no",
            "other-will-claim": "no",
        },
        "factType": "tax.us.2025.dtb.child.other-will-claim",
        "answer": "no",
        "path": "two-nonparents",
        "sentence": f"{CHILD} counts for you. The other person will not claim this child.",
    },
    {
        "name": "equal nights, other person will claim, AGI lower",
        "published": "0",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "yes",
            "other-is-parent": "yes",
            "form-8332-released": "no",
            "more-nights-with-filer": "no",
            "same-nights": "yes",
            "filer-agi-higher": "no",
            "same-agi": "no",
            "other-will-claim": "yes",
        },
        "factType": "tax.us.2025.dtb.child.same-agi",
        "answer": "no",
        "path": "both-parents-equal-nights",
        "sentence": f"{CHILD} counts for the other person. Your adjusted gross income is lower than the other person's.",
    },
    {
        "name": "two non-parents, other person will claim, AGI lower",
        "published": "0",
        "answers": {
            "another-could-claim": "yes",
            "multiple-other-claimants": "no",
            "filer-is-parent": "no",
            "other-is-parent": "no",
            "filer-agi-higher": "no",
            "same-agi": "no",
            "other-will-claim": "yes",
        },
        "factType": "tax.us.2025.dtb.child.same-agi",
        "answer": "no",
        "path": "two-nonparents",
        "sentence": f"{CHILD} counts for the other person. Your adjusted gross income is lower than the other person's.",
    },
)


def _finish_presentation(acts: list[dict[str, object]]) -> list[dict[str, object]]:
    """Adds the W-2 box 2 family (no withholding), closes the other box 4 families, and
    adds the bottom-line answers, as earlier presentation tests do."""
    acts = _add_box2_only(acts, employer="demo.cgd.t2.employer", slip="demo.cgd.t2.w2", amount=0.0)
    _close_empty(
        acts,
        family="tax.us.2025.w2-box2",
        version="v1",
        closure_fact="tax.us.2025.w2-box2.source-closure",
        horizon="demo.dtb.t2.w2box2",
    )
    _close_other_box4_families(acts, skip={"w2-box2"})
    acts = _add_bottom_line_answers(acts, estimated=0.0, applied_2026=0.0)
    return _finish(
        acts,
        package_path=PACKAGE_V58,
        package_version="v58",
        release_path=RELEASE_V56,
        release_version="v56",
        note="dependent tie breaker presentation golden",
    )


def _acts_single_parent_wins() -> list[dict[str, object]]:
    kids = {"demo-child-1": ctc_child()}
    ret_answers = {
        OD: "yes",
        "tax.us.2025.eic.age-25-under-65": "yes",
        "tax.us.2025.eic.main-home-in-us": "yes",
    }
    acts = build(wages=30000.0, filing_status="single", children=kids, return_answers=ret_answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    dtb_answers = {
        "another-could-claim": "yes",
        "multiple-other-claimants": "no",
        "filer-is-parent": "yes",
        "other-is-parent": "no",
    }
    for k, v in dtb_answers.items():
        fid = f"{DTB_PREFIX}{k}|child=demo-child-1,tax-year=2025"
        acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.dtb.{k}", fid, v)}))
    return _finish_presentation(acts)


def _acts_for(answers: dict[str, str], wages: float = 30000.0) -> list[dict[str, object]]:
    kids = {"demo-child-1": ctc_child()}
    ret_answers = {
        OD: "yes",
        "tax.us.2025.eic.age-25-under-65": "yes",
        "tax.us.2025.eic.main-home-in-us": "yes",
    }
    acts = build(wages=wages, filing_status="single", children=kids, return_answers=ret_answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    for key, value in answers.items():
        fid = f"{DTB_PREFIX}{key}|child=demo-child-1,tax-year=2025"
        acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.dtb.{key}", fid, value)}))
    return _finish_presentation(acts)


def _acts_single_grandparent_loses() -> list[dict[str, object]]:
    kids = {"demo-child-1": ctc_child()}
    ret_answers = {
        OD: "yes",
        "tax.us.2025.eic.age-25-under-65": "yes",
        "tax.us.2025.eic.main-home-in-us": "yes",
    }
    acts = build(wages=18000.0, filing_status="single", children=kids, return_answers=ret_answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    dtb_answers = {
        "another-could-claim": "yes",
        "multiple-other-claimants": "no",
        "filer-is-parent": "no",
        "other-is-parent": "yes",
        "other-will-claim": "yes",
    }
    for k, v in dtb_answers.items():
        fid = f"{DTB_PREFIX}{k}|child=demo-child-1,tax-year=2025"
        acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.dtb.{k}", fid, v)}))
    return _finish_presentation(acts)


def _present(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=SURFACE_V58,
            output_name="out.json",
        )
        if outcome.refusal is not None:
            raise AssertionError(f"{run_id} refused: {outcome.refusal.reason} {outcome.refusal.detail}")
        if outcome.presentation_path is None or outcome.publications is None:
            raise AssertionError(f"{run_id} saved no presentation")
        model = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
        pubs = {str(pub.finding["symbol"]): pub.finding for pub in outcome.publications}
        return model, pubs


_PAGE_READER = r"""
import { readFileSync } from "node:fs";
import vm from "node:vm";
class FakeClassList {
  constructor(el) { this._el = el; }
  _tokens() { const raw = this._el.attributes.class || ""; return raw ? raw.split(/\s+/).filter(Boolean) : []; }
  add(...names) { const set = new Set(this._tokens()); for (const n of names) set.add(n); this._el.attributes.class = [...set].join(" "); }
  contains(name) { return this._tokens().includes(name); }
}
class FakeElement {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.attributes = {}; this.children = []; this.classList = new FakeClassList(this); }
  get id() { return this.attributes.id || ""; }
  set id(v) { this.attributes.id = String(v); }
  get hidden() { return Object.prototype.hasOwnProperty.call(this.attributes, "hidden"); }
  set hidden(v) { if (v) this.attributes.hidden = ""; else delete this.attributes.hidden; }
  get open() { return Object.prototype.hasOwnProperty.call(this.attributes, "open"); }
  set open(v) { if (v) this.attributes.open = ""; else delete this.attributes.open; }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) { const i = this.children.indexOf(child); if (i >= 0) this.children.splice(i, 1); return child; }
  get firstChild() { return this.children[0] || null; }
  addEventListener() {}
  focus() {}
  scrollIntoView() {}
}
class FakeText { constructor(text) { this.textContent = String(text); } }
function visible(node) {
  if (node instanceof FakeText) return [node.textContent];
  if (!(node instanceof FakeElement)) return [];
  if (node.hidden) return [];
  if (node.tagName === "DETAILS" && !node.open) {
    const summary = node.children.find((child) => child instanceof FakeElement && child.tagName === "SUMMARY");
    return summary ? visible(summary) : [];
  }
  const out = [];
  for (const child of node.children) out.push(...visible(child));
  return out;
}
function walk(el, fn) { fn(el); for (const child of el.children || []) if (child instanceof FakeElement) walk(child, fn); }
const html = readFileSync(process.argv[2], "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/);
if (!script) throw new Error("no script");
const rootIds = ["question-groups-root","sections-root","mortgage-explanation-root","attachment-status-root","citation-groups-root","diagnostics-root"];
const main = new FakeElement("main");
const byId = new Map();
for (const id of rootIds) {
  const div = new FakeElement("div");
  div.id = id;
  main.appendChild(div);
  byId.set(id, div);
}
const document = {
  createElement(tag) { return new FakeElement(tag); },
  createTextNode(text) { return new FakeText(text); },
  getElementById(id) {
    walk(main, (el) => { if (el.id) byId.set(el.id, el); });
    return byId.get(id) || null;
  },
  addEventListener() {},
};
vm.runInNewContext(script[1], { document, Set, Map, Number, String, Object, Array, JSON, Error, RegExp, Boolean, Math });
const sections = [...byId.values()].find((el) => el.id === "sections-root");
const decisions = [];
const errors = [];
for (const wrap of sections.children) {
  walk(wrap, (el) => {
    if (el.classList.contains("tie-breaker-decision")) decisions.push({ id: wrap.id, text: visible(el).join("") });
    if (el.classList.contains("section-error")) errors.push({ id: wrap.id, text: visible(el).join(" ") });
  });
}
process.stdout.write(JSON.stringify({ decisions, errors }));
"""


def _saved_page(model: dict[str, Any]) -> dict[str, Any]:
    """Render the product page through the session renderer and read its text."""
    with TemporaryDirectory() as tmp:
        location = Path(tmp) / "L"
        location.mkdir()
        model_path = location / "presentation.json"
        model_path.write_text(json.dumps(model), encoding="utf-8")
        page = _render_page(ROOT, WorkspaceCapability(location), model_path)
        html_path = Path(tmp) / "page.html"
        html_path.write_bytes(page)
        reader = Path(tmp) / "read.mjs"
        reader.write_text(_PAGE_READER, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(reader), str(html_path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise AssertionError(proc.stderr or proc.stdout)
        return cast(dict[str, Any], json.loads(proc.stdout))


def _load_golden(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise AssertionError(f"committed presentation golden required at {path}")
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def _numeric(model: dict[str, Any], section_id: str) -> Any:
    section = next(s for s in model["sections"] if s["id"] == section_id)
    resolved = section["resolved"]
    if resolved.get("disposition") in {"published_value", "computed_zero", "closure_backed_zero"}:
        return resolved.get("value")
    return resolved


class DependentTieBreakerPresentationTests(unittest.TestCase):
    def test_single_parent_wins_golden_regenerates_and_matches(self) -> None:
        model, _ = _present(_acts_single_parent_wins(), RUN_PARENT_WINS)
        sentence = _IN_CLASS[0]["sentence"]
        page = _saved_page(model)
        self.assertEqual(page["decisions"], [{"id": "line-8812-4", "text": sentence}])
        self.assertNotIn("line-8812-4", {row["id"] for row in page["errors"]})
        child_count = next(section for section in model["sections"] if section["id"] == "line-8812-4")
        self.assertEqual(child_count["tieBreakerDecisions"], [{
            "childLabel": CHILD,
            "factType": _IN_CLASS[0]["factType"],
            "answer": _IN_CLASS[0]["answer"],
            "path": _IN_CLASS[0]["path"],
        }])
        self.assertEqual(
            [section["id"] for section in model["sections"] if "tieBreakerDecisions" in section],
            ["line-8812-4"],
        )
        self.assertEqual(project_presentation_v1(model), _load_golden(PARENT_WINS_EXACT))

    def test_single_parent_wins_walk_from_line_28_and_pins(self) -> None:
        model, pubs = _present(_acts_single_parent_wins(), RUN_PARENT_WINS)
        self.assertEqual(_numeric(model, "line-19"), 1475)
        self.assertEqual(_numeric(model, "line-27a"), 3261)
        self.assertEqual(_numeric(model, "line-28"), 725)

        derived = index_derived(list(pubs.values()))
        tree = explain(str(pubs[LINE28]["id"]), role="output", derived=derived)

        dtb_clear_nodes: list[Any] = []
        all_dtb_pins: set[str] = set()

        def walk(node: Any) -> None:
            if node.symbol and node.symbol.startswith(DTB_CLEAR_PREFIX):
                dtb_clear_nodes.append(node)
            if node.finding_id and "demo.dtb." in node.finding_id:
                all_dtb_pins.add(node.finding_id)
            for c in node.children:
                walk(c)

        walk(tree)
        self.assertTrue(len(dtb_clear_nodes) > 0, "Walk from line 28 reached dtb clear node")

        expected_dtb_pins = {
            "demo.dtb.another-could-claim",
            "demo.dtb.multiple-other-claimants",
            "demo.dtb.filer-is-parent",
            "demo.dtb.other-is-parent",
        }
        self.assertEqual(all_dtb_pins, expected_dtb_pins)

        dtb_node = dtb_clear_nodes[0]
        dtb_node_pins = {
            c.finding_id for c in dtb_node.children if c.finding_id and "demo.dtb." in c.finding_id
        }
        self.assertEqual(dtb_node_pins, expected_dtb_pins)

        s28 = next(s for s in model["sections"] if s["id"] == "line-28")
        site_dtb_pins = {
            site["pinId"] for site in s28.get("citationSites", []) if "demo.dtb." in site["pinId"]
        }
        self.assertEqual(site_dtb_pins, expected_dtb_pins)

    def test_single_grandparent_loses_golden_regenerates_and_matches(self) -> None:
        model, _ = _present(_acts_single_grandparent_loses(), RUN_GRANDPARENT_LOSES)
        row = next(item for item in _IN_CLASS if item["name"] == "non-parent filer, parent will claim")
        page = _saved_page(model)
        self.assertEqual(page["decisions"], [{"id": "line-8812-4", "text": row["sentence"]}])
        self.assertNotIn("line-8812-4", {item["id"] for item in page["errors"]})
        child_count = next(section for section in model["sections"] if section["id"] == "line-8812-4")
        self.assertEqual(child_count["tieBreakerDecisions"], [{
            "childLabel": CHILD,
            "factType": row["factType"],
            "answer": row["answer"],
            "path": row["path"],
        }])
        self.assertEqual(
            [section["id"] for section in model["sections"] if "tieBreakerDecisions" in section],
            ["line-8812-4"],
        )
        self.assertEqual(project_presentation_v1(model), _load_golden(GRANDPARENT_LOSES_EXACT))

    def test_single_grandparent_loses_walk_names_other_will_claim_not_filer_agi_higher(self) -> None:
        model, pubs = _present(_acts_single_grandparent_loses(), RUN_GRANDPARENT_LOSES)
        self.assertEqual(_numeric(model, "line-19"), 0)
        self.assertEqual(_numeric(model, "line-27a"), 83)
        self.assertEqual(_numeric(model, "line-28"), 0)

        derived = index_derived(list(pubs.values()))

        # Walk from lines 19, 27a, 28
        for sym in (LINE19, LINE27A, LINE28):
            tree = explain(str(pubs[sym]["id"]), role="output", derived=derived)
            all_pins: set[str] = set()
            all_symbols: set[str] = set()

            def walk(node: Any) -> None:
                if node.finding_id:
                    all_pins.add(node.finding_id)
                if node.symbol:
                    all_symbols.add(node.symbol)
                for c in node.children:
                    walk(c)

            walk(tree)
            self.assertIn("demo.dtb.other-will-claim", all_pins)
            self.assertNotIn("demo.dtb.filer-agi-higher", all_pins)
            self.assertFalse(any("filer-agi-higher" in s for s in all_symbols))

        # Also verify in presentation model sections citationSites
        for sid in ("line-19", "line-27a", "line-28"):
            section = next(s for s in model["sections"] if s["id"] == sid)
            sites = {site["pinId"] for site in section.get("citationSites", [])}
            self.assertIn("demo.dtb.other-will-claim", sites)
            self.assertNotIn("demo.dtb.filer-agi-higher", sites)

    def test_single_parent_wins_hand_check(self) -> None:
        model, _ = _present(_acts_single_parent_wins(), RUN_PARENT_WINS)
        # Wages $30,000 = line 1a = line 11 (no adjustments). Standard deduction $15,750
        # (i1040gi-2025.txt:228): taxable income $14,250. Tax Table row 14,250-14,300,
        # single column 1,475 (i1040gi-2025.txt:4948).
        self.assertEqual(_numeric(model, "line-16"), 1475)
        self.assertEqual(_numeric(model, "line-8812-wa-5"), 1475)

        # Schedule 8812: line 4 = 1 (demo-child-1 under 17 with a valid SSN); line 5 = 1 x 2,200
        # = 2,200; line 6 = 0; line 7 = 0; line 8 = 2,200; line 9 = 200,000; line 10 = 0;
        # line 11 = 0; line 12 = 2,200; line 13 = Worksheet A = tax 1,475;
        # line 14 = min(2,200, 1,475) = 1,475.
        self.assertEqual(_numeric(model, "line-8812-4"), 1)
        self.assertEqual(_numeric(model, "line-8812-14"), 1475)

        # Form 1040 line 19 = 1,475.
        self.assertEqual(_numeric(model, "line-19"), 1475)

        # Line 24 = line 16 - line 19 = 1,475 - 1,475 = 0 (no other taxes).
        self.assertEqual(_numeric(model, "line-24"), 0)

        # Schedule 8812 Part II-A (ACTC): line 16a = line 12 - line 14 = 2,200 - 1,475 = 725;
        # line 16b = 1 x 1,700 = 1,700; line 17 = min(725, 1,700) = 725;
        # line 18a = 30,000; line 18b = 2,500; line 19 = 27,500; line 20 = 27,500 x 0.15 = 4,125;
        # line 27 = min(line 17, line 20) = min(725, 4,125) = 725.
        self.assertEqual(_numeric(model, "line-8812-17"), 725)
        self.assertEqual(_numeric(model, "line-8812-20"), 4125)

        # Form 1040 line 28 = 725.
        self.assertEqual(_numeric(model, "line-28"), 725)

        # EIC: Single, 1 qualifying child, completed amount 50,434 (parameter.eic-2025.json, other.1.completed);
        # EIC Table row 30,000-30,050, Single 1 child column: 3,261 (i1040gi-2025.txt:3605).
        self.assertEqual(_numeric(model, "line-27a"), 3261)

        # Line 33 = line 27a + line 28 = 3,261 + 725 = 3,986 (withholding box 2 is 0);
        # Line 34 = 3,986 - line 24 (0) = 3,986 (refund); line 37 = 0.
        self.assertEqual(_numeric(model, "line-33"), 3986)
        self.assertEqual(_numeric(model, "line-34"), 3986)
        self.assertEqual(_numeric(model, "line-37"), 0)

    def test_single_grandparent_loses_hand_check(self) -> None:
        model, _ = _present(_acts_single_grandparent_loses(), RUN_GRANDPARENT_LOSES)
        # Wages $18,000 = line 1a = line 11 (no adjustments). Standard deduction $15,750
        # (i1040gi-2025.txt:228): taxable income $2,250. Tax Table row 2,250-2,275,
        # single column 226 (i1040gi-2025.txt:4751).
        self.assertEqual(_numeric(model, "line-16"), 226)
        self.assertEqual(_numeric(model, "line-8812-wa-5"), 226)

        # Schedule 8812: child lost in tie-breaker does not count for CTC or ODC;
        # line 4 = 0; line 6 = 0; line 14 = 0.
        self.assertEqual(_numeric(model, "line-8812-4"), 0)
        self.assertEqual(_numeric(model, "line-8812-14"), 0)

        # Form 1040 line 19 = 0.
        self.assertEqual(_numeric(model, "line-19"), 0)

        # Line 24 = line 16 - line 19 = 226 - 0 = 226.
        self.assertEqual(_numeric(model, "line-24"), 226)

        # Form 1040 line 28 = 0 (no ACTC without qualifying child).
        self.assertEqual(_numeric(model, "line-28"), 0)

        # EIC: Single, 0 qualifying children (statutory childless credit);
        # wages $18,000 is below completed amount 19,104 (parameter.eic-2025.json, other.0.completed);
        # EIC Table row 18,000-18,050, Single 0 children column: 83 (i1040gi-2025.txt:3449).
        self.assertEqual(_numeric(model, "line-27a"), 83)

        # Line 33 = line 27a + line 28 = 83; line 34 = 0; line 37 = line 24 (226) - line 33 (83) = 143 (amount owed).
        self.assertEqual(_numeric(model, "line-33"), 83)
        self.assertEqual(_numeric(model, "line-34"), 0)
        self.assertEqual(_numeric(model, "line-37"), 143)

    def test_each_in_class_terminal_draws_its_decision_sentence(self) -> None:
        self.assertEqual(len(_IN_CLASS), 13)
        for index, row in enumerate(_IN_CLASS):
            with self.subTest(row=row["name"]):
                model, pubs = _present(
                    _acts_for(cast(dict[str, str], row["answers"])),
                    f"demo.dtb.presentation.in-class-{index}",
                )
                clear = next(pub for symbol, pub in pubs.items() if symbol.startswith(DTB_CLEAR_PREFIX))
                self.assertEqual(str(clear["value"]), row["published"])
                page = _saved_page(model)
                self.assertEqual(page["decisions"], [{"id": "line-8812-4", "text": row["sentence"]}])
                self.assertNotIn("line-8812-4", {item["id"] for item in page["errors"]})
                self.assertNotIn("Step:", page["decisions"][0]["text"])
                self.assertNotIn("advances", page["decisions"][0]["text"])
                child_count = next(section for section in model["sections"] if section["id"] == "line-8812-4")
                self.assertEqual(child_count["tieBreakerDecisions"], [{
                    "childLabel": CHILD,
                    "factType": row["factType"],
                    "answer": row["answer"],
                    "path": row["path"],
                }])

    def test_deciding_pair_without_a_sentence_fails_closed(self) -> None:
        model, _ = _present(_acts_single_parent_wins(), RUN_PARENT_WINS)
        unmapped = json.loads(json.dumps(model))
        section = next(item for item in unmapped["sections"] if item["id"] == "line-8812-4")
        section["tieBreakerDecisions"][0]["path"] = "no-such-path"
        page = _saved_page(unmapped)
        self.assertEqual(page["decisions"], [])
        self.assertIn({"id": "line-8812-4", "text": _UNMAPPED}, page["errors"])
        self.assertNotIn("not the child's parent", " ".join(item["text"] for item in page["errors"]))

        gloss = json.loads(json.dumps(model))
        section = next(item for item in gloss["sections"] if item["id"] == "line-8812-4")
        section["tieBreakerDecisions"] = [{
            "childLabel": CHILD,
            "step": "No advances to tie resolution or whether the other person claims.",
            "outcome": "the filer loses",
        }]
        with self.assertRaises(PresentationSessionError):
            _saved_page(gloss)

    def test_v56_other_dependents_credit_presentation_reads_as_before(self) -> None:
        model, _ = _odc_v56_present(_odc_v56_acts_mfj(), ODC_V56_RUN_MFJ)
        self.assertFalse(any("tieBreakerDecisions" in section for section in model["sections"]))
        self.assertEqual(_saved_page(model)["decisions"], [])
        self.assertEqual(project_presentation_v1(model), _load_golden(ODC_V56_MFJ_EXACT))


if __name__ == "__main__":
    unittest.main()


def test_v58_graph_preserves_every_recorded_pin_and_producer() -> None:
    model, pubs = _present(_acts_single_parent_wins(), RUN_PARENT_WINS)
    assert project_presentation_v1(model) == _load_golden(PARENT_WINS_EXACT)
    nodes = model['explanationGraph']['nodes']
    by_id = {str(f['id']): f for f in pubs.values()}
    root = model['sectionRoots']['line-27a']
    key = model['explanationGraph']['roots'][root['root']]['target']
    reached = set()
    pending = [key]
    while pending:
        key = pending.pop()
        if key in reached:
            continue
        reached.add(key)
        node = nodes[key]
        if node['kind'] == 'derived':
            finding = by_id[node['id']]
            assert node['value'] == finding['value']
            assert node['symbol'] == finding['symbol']
            assert node['version'] == finding['version']
            pins = sorted(finding['pins'], key=lambda pin: (pin['role'], pin['id']))
            assert [edge['pin'] for edge in node['edges']] == pins
            producers = [pin for pin in finding['pins'] if pin['role'] in {'computation','applicability','field-mapping','cross-form-bridge'}]
            assert node['produced_by'] == (producers[-1] if producers else None)
        for edge in node['edges']:
            assert nodes[edge['target']]['id'] == edge['pin']['id']
            pending.append(edge['target'])
    assert len(reached) < 8608
    assert sum(len(nodes[key]['edges']) for key in reached) < 8607


def test_historical_golden_bytes_remain_loadable() -> None:
    import hashlib
    from packages.derivation.presentation_projection import validate_presentation_model
    historical = {
        PARENT_WINS_GOLDEN: "8bef56c2dfe1b2b4ea313b12329cc1038b1a0fab6ea96cf234f72f5cfa8e8444",
        GRANDPARENT_LOSES_GOLDEN: "7daad7c99a266ccac199c8086c2c1ceb6d8cf105d029f6c30d0a1b6f33f1db63",
        ODC_V56_MFJ_GOLDEN: "9ee0884e4b36e5058bf4d45d77db8d3acac702697482c9ef2b005bdf7f9c6be7",
    }
    for path, expected in historical.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        validate_presentation_model(_load_golden(path))


def test_exact_pin_companions_preserve_historical_visible_sections() -> None:
    import hashlib
    cases = [
        (PARENT_WINS_GOLDEN, '8bef56c2dfe1b2b4ea313b12329cc1038b1a0fab6ea96cf234f72f5cfa8e8444'),
        (GRANDPARENT_LOSES_GOLDEN, '7daad7c99a266ccac199c8086c2c1ceb6d8cf105d029f6c30d0a1b6f33f1db63'),
        (ODC_V56_MFJ_GOLDEN, '9ee0884e4b36e5058bf4d45d77db8d3acac702697482c9ef2b005bdf7f9c6be7'),
        (ROOT / 'packages/sample_data/other_dependents_credit/presentation/single-qualifying-relative-credit-on-line-19.presentation-model.v1.json', '0db9ff2e025a6f9fb2c4f5fc0524e9e77fb80cb18d2b7488b6adfe64726ad7ff'),
        (ROOT / 'packages/sample_data/child_tax_credit/presentation/joint-two-children-credit-on-line-19.presentation-model.v1.json', '4a32a0226dc8c9de6c47f4280ff0a31b1cea6e39b53366be83302f48c281ecdb'),
        (ROOT / 'packages/sample_data/eic_qualifying_children/presentation/hoh-two-children-refund.presentation-model.v1.json', '603d1478ff4efa9ea27b89db238a55bacc38f1001f7f594585d68ef9d9a266cb'),
        (ROOT / 'packages/sample_data/eic_qualifying_children/presentation/joint-three-children-one-qualifies.presentation-model.v1.json', 'fe6b6fab68b17d36cb7d89fdb7e67db76563a5c611d53725c15db78f4740a0b1'),
        (ROOT / 'packages/sample_data/child_tax_credit/presentation/hoh-one-child-actc-with-unclaimed-17.presentation-model.v1.json', '044d0650c121a680b1f2a5929a803b6ceacfab23c8aed8db67af3e87df7142fb'),
    ]
    def visible(model: dict[str, Any]) -> list[tuple[Any, ...]]:
        return [(s['id'], s['field'], s['resolved']['disposition'], s['resolved'].get('value'), s['citationSites']) for s in model['sections']]
    for historical, digest in cases:
        assert hashlib.sha256(historical.read_bytes()).hexdigest() == digest
        corrected = historical.with_name(historical.name.replace('.presentation-model.v1.json', '.exact-pins.presentation-model.v1.json'))
        assert visible(_load_golden(historical)) == visible(_load_golden(corrected))
