"""Rendering mechanics of the saved citation-walk page, on a synthetic model.

The product page receives synthetic flat and shared models. The example
page is checked separately for the v1 shared explanation disclosure.

- shared branches expand lazily, reuse a node and focus the original;
- links to independent reviews open only their own disclosure;
- a blocked line that carries reasons shows those reasons in place of its
  field's generic blocked sentence and remedy; a blocked line without
  reasons keeps the generic sentence and remedy;
- a line's technical details are a disclosure: absent from the collapsed
  view, focusable, and shown once opened;
- a section whose saved block cannot be drawn shows its own error and the
  other section still draws.

What a student-loan line says is asserted on the model in
tests/test_sli_line21_explanation_data.py and the other line 21 model tests.
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live_session import _render_page
from packages.derivation.presentation_projection import build_presentation_model, validate_presentation_model
from packages.derivation.presentation.questions.groups import _question_group_id
from packages.derivation.runner import Publication
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState
from tests.helpers.browsers import dump_chrome
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tests.helpers.correction_runtime import session_workspace

ROOT = Path(__file__).resolve().parents[1]
REASON = "Demo supplied reason for line a."
GENERIC = "Demo generic blocked sentence."
_PROBE = """<script>(() => {
  const view = (id) => {
    const section = document.getElementById(id);
    const details = section.querySelector('details.technical-details');
    const summary = details ? details.querySelector('summary') : null;
    const collapsed = section.innerText;
    if (summary) summary.focus();
    const focusable = summary !== null && document.activeElement === summary;
    if (summary) summary.click();
    return {collapsed, opened: section.innerText, focusable, open: details !== null && details.open,
            error: section.querySelector('.section-error') !== null,
            remedy: section.querySelector('.remedy-box') !== null};
  };
  const out = document.createElement('pre'); out.id = 'demo-mechanics';
  out.textContent = JSON.stringify({a: view('line-a'), b: view('line-b')});
  document.body.appendChild(out);
})();</script>"""


def _field(line: str) -> dict[str, Any]:
    return {
        "schema": "form-field.v1", "id": f"demo.field.line-{line}", "version": "v1",
        "form": {"authority": "IRS", "form_id": "1040", "tax_year": 2025, "jurisdiction": "US-federal"},
        "line": line, "label": f"Demo line {line}", "description": "A synthetic demo field.",
        "binds_symbol": f"demo.symbol.line-{line}", "citation": {"id": f"demo.citation.line-{line}", "version": "v1"},
        "dispositions": {
            "published_value": {"render": "{value}", "explain": "Demo published."},
            "computed_zero": {"render": "0", "explain": "Demo zero."},
            "closure_backed_zero": {"render": "0", "explain": "Demo zero."},
            "blocked": {"render": "", "explain": GENERIC, "codes": ["DEPENDENCY_ABSENT"]},
            "guard_inapplicable": {"render": "", "explain": "Demo not applicable."},
        },
    }


def _model() -> dict[str, Any]:
    blocked = {"disposition": "blocked", "activeCodes": ["DEPENDENCY_ABSENT"], "act": None}
    return {
        "schema": "presentation-model.flat", "runId": "demo.run.page-mechanics", "pinLabels": {},
        "sections": [
            {"id": "line-a", "field": _field("a"), "resolved": {**blocked, "reasons": [{"sentence": REASON}]},
             "citationSites": []},
            {"id": "line-b", "field": _field("b"), "resolved": dict(blocked), "citationSites": []},
        ],
        "citationGroups": [], "attachments": [], "unsupportedSourceFindings": [],
    }


def _shared_model() -> dict[str, Any]:
    """A diamond with two routes to the same input, plus a blocked neighbour."""
    raw = {"schema": "finding.v1", "id": "demo.raw", "fact_id": "demo.fact",
           "value": 1, "basis": "attested", "evidence_ids": []}
    publications = []
    for name, inputs in (("left", ["raw"]), ("right", ["raw"]), ("line-a", ["left", "right"])):
        finding = {
            "schema": "derived-finding.v1", "id": "demo." + name, "version": "v1",
            "symbol": "demo.symbol." + name, "value": "1",
            "pins": [{"role": "input", "id": "demo." + item, "version": "v1"} for item in inputs],
        }
        publications.append(Publication(act={}, finding=finding))
    rules = [{"schema": "rule-artifact.v1", "id": "demo.rule." + line,
              "publishes": "demo.symbol.line-" + line} for line in ("a", "b")]
    return build_presentation_model(
        run_id="demo.run.walk", resolved_members=[_field("a"), _field("b"), *rules],
        state=FindingState(findings={"demo.raw": raw}), publications=publications,
        dispositions=[
            {"artifact_id": "demo.rule.a", "symbol": "demo.symbol.line-a", "disposition": "published",
             "finding_id": "demo.line-a", "pins": finding["pins"]},
            {"artifact_id": "demo.rule.b", "symbol": "demo.symbol.line-b", "disposition": "blocked",
             "code": "DEPENDENCY_ABSENT", "missing": ["demo.missing"], "pins": []},
        ],
    )


def _review_model() -> tuple[dict[str, Any], dict[str, Any]]:
    """The page binds its two special link handlers by section id."""
    model = _model()
    model["schema"] = "presentation-model.v1"
    model["questionGroups"] = []
    model["explanationGraph"] = {"schema": "explanation-graph.v1", "run_id": model["runId"], "roots": [], "nodes": {}}
    model["sections"] = []
    model["sectionRoots"] = {}
    model["dispositionNodes"] = {}
    question = "Demo question?"
    reviews = {}
    refs = []
    for name in ("first", "second"):
        kind = "demo.target"
        keys = [{"name": "item", "value": "demo." + name}]
        group = _question_group_id(kind, "v1", keys)
        fact = fact_id_for(kind, (("item", "demo." + name),))
        model["questionGroups"].append({
            "id": group, "question": question,
            "answerTarget": {"factTypeId": kind, "factTypeVersion": "v1", "identityKeys": keys, "factId": fact},
            "producers": [{"schema": "input-question.v1", "id": "demo.producer", "version": "v1"}],
        })
        refs.append({"groupId": group, "reasonIndices": [0],
                     "scopes": [{"kind": "fact", "id": fact, "status": "unanswered"}]})
        reviews[group] = {"question": question, "answers": {}, "amounts": [{"amount": "Demo"}],
                          "payerLabel": "Demo", "statementLabel": "Demo " + name}
    for line in ("25b", "sch1-21"):
        field = _field(line)
        symbol = field["binds_symbol"]
        model["sections"].append({
            "id": "line-" + line, "field": field, "citationSites": [],
            "resolved": {"disposition": "blocked", "act": None, "activeCodes": ["DEPENDENCY_ABSENT"],
                         "reasons": [{"sentence": question}], "questionRefs": refs},
        })
        model["sectionRoots"]["line-" + line] = {"kind": "disposition", "root": symbol}
        model["dispositionNodes"][symbol] = {
            "symbol": symbol, "records": [{"disposition": "blocked", "artifact_id": "demo.rule"}], "children": [],
        }
    model["line21Explanation"] = {
        "schema": "line21-explanation.v1", "runId": model["runId"], "workspaceRevision": 1,
        "rows": [{"statementKeys": {"lender": "demo.lender", "statement": "demo.statement", "taxYear": "2025"},
                  "statementLabel": {"statement": "Demo item"}, "loans": ["Demo"], "answers": [],
                  "status": {"kind": "named-by-reason", "reasonIndices": [0]}}],
    }
    return model, reviews


def _observe(
    model: dict[str, Any], *, payload: dict[str, Any] | None = None,
    probe: str = _PROBE, reviews: dict[str, Any] | None = None, example: bool = False,
) -> dict[str, Any]:
    """Render ``model`` and read the two sections back. ``payload``, when
    given, replaces the model inside the page after validation, as a
    damaged saved block would arrive."""
    validate_presentation_model(model)
    with tempfile.TemporaryDirectory(prefix="demo-citation-walk-") as raw:
        work = Path(raw)
        capability = session_workspace(work)
        capability.location.mkdir()
        model_path = capability.location / "model.json"
        model_path.write_text(json.dumps(model), "utf-8")
        if example:
            template = ROOT / "tools/presentation_harness/examples/pages/citation-walk.v1.html"
            page = template.read_text().replace("__FIXTURE_JSON__", json.dumps(model))
        else:
            page = _render_page(ROOT, capability, model_path, f1099k_orphan_reviews=reviews).decode("utf-8")
        if payload is not None:
            embedded = json.dumps(model, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
            assert embedded in page
            page = page.replace(embedded, json.dumps(payload, ensure_ascii=True, separators=(",", ":"),
                                                     sort_keys=True))
        path = work / "page.html"
        path.write_text(page.replace("</body>", probe + "</body>"), "utf-8")
        with browser_startup_slot():
            done = subprocess.run(
                [str(dump_chrome()), "--headless", "--disable-gpu", "--no-sandbox",
                 f"--user-data-dir={work / 'profile'}", "--virtual-time-budget=5000",
                 "--dump-dom", path.as_uri()],
                capture_output=True, text=True, timeout=60, check=True)
    match = re.search(r'<pre id="demo-mechanics">(.*?)</pre>', done.stdout, re.S)
    if match is None:
        raise RuntimeError("the page did not report its sections")
    observed: dict[str, Any] = json.loads(html.unescape(match.group(1)))
    return observed


@unittest.skipIf(dump_chrome() is None, "no headless Chromium available")
class CitationWalkPageMechanics(unittest.TestCase):
    def test_supplied_reasons_replace_the_generic_explanation_and_disclosures_open(self) -> None:
        observed = _observe(_model())
        with_reason, without = observed["a"], observed["b"]
        self.assertIn(REASON, with_reason["collapsed"])
        self.assertNotIn(GENERIC, with_reason["opened"])
        self.assertFalse(with_reason["remedy"])
        self.assertIn(GENERIC, without["collapsed"])
        self.assertTrue(without["remedy"])
        self.assertNotIn(REASON, without["opened"])
        for section in (with_reason, without):
            self.assertNotIn("DEPENDENCY_ABSENT", section["collapsed"])
            self.assertTrue(section["focusable"])
            self.assertTrue(section["open"])
            self.assertIn("DEPENDENCY_ABSENT", section["opened"])
            self.assertFalse(section["error"])

    def test_a_section_that_cannot_be_drawn_is_contained(self) -> None:
        model = _model()
        damaged = json.loads(json.dumps(model))
        damaged["sections"][0]["resolved"]["reasons"] = [None, {"sentence": "not drawn"}]
        observed = _observe(model, payload=damaged)
        self.assertTrue(observed["a"]["error"])
        self.assertNotIn("not drawn", observed["a"]["opened"])
        self.assertFalse(observed["b"]["error"])
        self.assertIn(GENERIC, observed["b"]["collapsed"])

    def test_shared_branches_are_lazy_and_reuse_focuses_the_first_visit(self) -> None:
        probe = """<script>(() => {
          const line = document.getElementById("line-a");
          const details = line.querySelector("details.shared-explanation");
          const count = () => line.querySelectorAll("[data-explanation-node]").length;
          const counts = [count()];
          details.open = true;
          details.dispatchEvent(new Event("toggle"));
          counts.push(count());
          for (const id of ["demo.left", "demo.right"]) {
            const branch = line.querySelector('button[data-pin-id="' + id + '"]');
            branch.click();
            const child = branch.nextElementSibling.querySelector("button[data-pin-id='demo.raw']");
            child.click();
            child.click(); // Opening an expanded branch must not append another copy.
            counts.push(count());
          }
          const reuse = line.querySelector("[data-explanation-reuse]");
          reuse.click();
          const original = line.querySelector("[data-explanation-node='" + reuse.dataset.explanationReuse + "']");
          const focused = document.activeElement === original && !original.contains(reuse);
          const audit = original.querySelector("details.audit-ids");
          const privateId = !original.innerText.includes("demo.raw") && audit.textContent.includes("demo.raw");
          const out = document.createElement("pre"); out.id = "demo-mechanics";
          out.textContent = JSON.stringify({counts, focused, privateId}); document.body.appendChild(out);
        })();</script>"""
        self.assertEqual(_observe(_shared_model(), probe=probe), {
            "counts": [0, 1, 3, 5], "focused": True, "privateId": True,
        })

    def test_bad_shared_reference_is_contained(self) -> None:
        model = _shared_model()
        damaged = json.loads(json.dumps(model))
        graph = damaged["explanationGraph"]
        root = graph["roots"][damaged["sectionRoots"]["line-a"]["root"]]["target"]
        graph["nodes"][root]["edges"][0]["target"] = "demo.missing"
        observed = _observe(model, payload=damaged)
        self.assertTrue(observed["a"]["error"])
        self.assertFalse(observed["b"]["error"])

    def test_an_unmapped_decision_is_contained(self) -> None:
        model = _model()
        damaged = json.loads(json.dumps(model))
        damaged["sections"][0]["tieBreakerDecisions"] = [{
            "childLabel": "Demo item", "factType": "demo.decision", "answer": "yes", "path": "demo.unknown",
        }]
        observed = _observe(model, payload=damaged)
        self.assertTrue(observed["a"]["error"])
        self.assertFalse(observed["b"]["error"])

    def test_linked_questions_do_not_duplicate_an_existing_reason(self) -> None:
        model, reviews = _review_model()
        first, second = model["sections"]
        explanation = "Demo item is waiting for a response."
        first["field"]["dispositions"]["blocked"]["explain"] = explanation
        first["resolved"]["reasons"].append({"sentence": explanation})
        second["field"]["dispositions"]["blocked"]["explain"] = explanation
        probe = """<script>(() => {
          const out = document.createElement("pre"); out.id = "demo-mechanics";
          const read = id => document.getElementById(id).innerText;
          out.textContent = JSON.stringify({first: read("line-25b"), second: read("line-sch1-21")});
          document.body.appendChild(out);
        })();</script>"""
        observed = _observe(model, probe=probe, reviews=reviews)
        self.assertEqual(observed["first"].count(explanation), 1)
        self.assertEqual(observed["second"].count(explanation), 1)

    def test_review_links_open_only_their_target_and_other_links_only_navigate(self) -> None:
        model, reviews = _review_model()
        probe = """<script>(() => {
          const links = [...document.querySelectorAll('#line-25b a[href^="#question-group-"]')];
          const anchor = document.querySelector("#line-sch1-21 .line21-explanation a[href='#line21-reason-0']");
          const targets = document.querySelectorAll("#line21-reason-0");
          const other = [...targets[0].querySelectorAll('a[href^="#question-group-"]')];
          const panels = links.map(link => document.querySelector(link.hash + " details"));
          const navigation = other.every(link => {
            link.click(); return panels.every(panel => !panel.open);
          });
          const independent = links.every((link, i) => {
            link.click();
            const ok = panels.every((panel, j) => panel.open === (i === j));
            panels[i].open = false;
            return ok;
          });
          const out = document.createElement("pre"); out.id = "demo-mechanics";
          out.textContent = JSON.stringify({navigation, independent, anchor: !!anchor,
            targets: targets.length, unique: new Set(panels).size, other: other.length,
            matching: other.every(link => links.some(primary => primary.hash === link.hash))});
          document.body.appendChild(out);
        })();</script>"""
        self.assertEqual(_observe(model, probe=probe, reviews=reviews), {
            "navigation": True, "independent": True, "anchor": True, "targets": 1,
            "unique": 2, "other": 2, "matching": True,
        })


@pytest.mark.skipif(dump_chrome() is None, reason="no headless Chromium available")
def test_assumption_tree_and_assumed_closures_mechanics() -> None:
    model = _shared_model()
    model["sections"][0]["resolved"]["assumedClosures"] = [
        {"family": "demo.family.a", "question": "Demo assumed closure question?"},
    ]
    model["assumptionTree"] = {
        "roots": ["demo-root"],
        "nodes": {
            "demo-root": {
                "nodeId": "demo-root",
                "rule": {"id": "demo.rule.a", "version": "v1"},
                "symbol": "demo.symbol.line-a",
                "node": "demo.fact.root",
                "subjectKeys": [{"name": "statement", "value": "demo.stmt.1"}],
                "status": "published",
                "level": "granular",
                "findingId": "demo.line-a",
                "value": "yes",
                "said": [{"source": "demo.fact.said", "description": "Demo said item.", "findingId": "demo.raw", "value": "yes"}],
                "derived": [],
                "assumed": [{"source": "demo.fact.assumed", "description": "Demo assumed item.",
                             "posture": {"posture": "demo.posture", "scope": "demo-scope", "findingId": "demo.p"}}],
                "unresolved": [],
                "missing": [],
                "leftWithPerson": ["Demo responsibility."],
                "postureClosedFamilies": [{"family": "demo.family.a", "horizonId": "demo.h0",
                                           "posture": {"posture": "demo.posture", "scope": "demo.family.a", "findingId": "demo.p"}}],
                "basis": {"said": ["Demo basis said."], "derived": [], "assumed": [], "leftWithPerson": []},
                "children": ["demo-conflict"],
            },
            "demo-conflict": {
                "nodeId": "demo-conflict",
                "rule": {"id": "demo.rule.b", "version": "v1"},
                "symbol": "demo.symbol.child",
                "node": "demo.fact.child",
                "status": "blocked",
                "code": "LAYER_CONFLICT",
                "description": "Demo conflicting child.",
                "said": [],
                "derived": [],
                "assumed": [],
                "unresolved": [],
                "missing": [],
                "leftWithPerson": [],
                "conflict": {
                    "shortcut": {"source": "demo.fact.child", "findingId": "demo.s", "value": "yes"},
                    "children": [{"source": "demo.fact.detail", "findingId": "demo.d", "value": "no"}],
                },
                "children": [],
            },
        },
    }
    probe = """<script>(() => {
      const root = document.getElementById("assumption-tree-root");
      const top = root.querySelector("details[data-assumption-node='demo-root']");
      const collapsed = top.open;
      top.querySelector("summary").click();
      const child = root.querySelector("details[data-assumption-node='demo-conflict']");
      child.querySelector("summary").click();
      const topSummary = top.querySelector("summary").textContent;
      const closureText = top.querySelector("[data-assumption-group='posture-closed-families']").textContent;
      const lineClosure = document.querySelector("#line-a details.assumed-closures");
      const out = document.createElement("pre"); out.id = "demo-mechanics";
      out.textContent = JSON.stringify({
        collapsed,
        opened: top.open && child.open,
        showsFieldTitleAndValue: topSummary.includes("Demo line a") && topSummary.includes("yes"),
        showsSubjectKey: topSummary.includes("statement: demo.stmt.1"),
        showsClosureQuestion: closureText.includes("Demo assumed closure question?"),
        hasConflictAlert: !!child.querySelector(".assumption-conflict[role='alert']"),
        hasAssumedGroup: !!top.querySelector("[data-assumption-group='assumed']"),
        hasClosureGroup: !!top.querySelector("[data-assumption-group='posture-closed-families']"),
        hasBasisGroup: !!top.querySelector("[data-assumption-group='basis-said']"),
        hasLineClosure: !!lineClosure && !!lineClosure.querySelector("[data-assumed-family='demo.family.a']"),
        error: !!root.querySelector(".section-error"),
      });
      document.body.appendChild(out);
    })();</script>"""
    assert _observe(model, probe=probe) == {
        "collapsed": False,
        "opened": True,
        "showsFieldTitleAndValue": True,
        "showsSubjectKey": True,
        "showsClosureQuestion": True,
        "hasConflictAlert": True,
        "hasAssumedGroup": True,
        "hasClosureGroup": True,
        "hasBasisGroup": True,
        "hasLineClosure": True,
        "error": False,
    }

    for key, patch in (
        ("demo-conflict", {"children": ["demo-root"]}),
        ("demo-root", {"assumed": "bad"}),
    ):
        damaged = json.loads(json.dumps(model))
        damaged["assumptionTree"]["nodes"][key].update(patch)
        error_probe = """<script>(() => {
          const out = document.createElement("pre"); out.id = "demo-mechanics";
          out.textContent = JSON.stringify({
            treeError: !!document.querySelector("#assumption-tree-root .section-error"),
            lineError: !!document.querySelector("#line-a .section-error"),
          });
          document.body.appendChild(out);
        })();</script>"""
        assert _observe(model, payload=damaged, probe=error_probe) == {
            "treeError": True,
            "lineError": False,
        }


@pytest.mark.skipif(dump_chrome() is None, reason="no headless Chromium available")
@pytest.mark.parametrize("example", [False, True])
def test_shared_explanation_disclosure_is_available(example: bool) -> None:
    probe = """<script>(() => {
      const out = document.createElement("pre"); out.id = "demo-mechanics";
      out.textContent = JSON.stringify({
        drawn: !!document.querySelector("#line-a") && !document.querySelector("#line-a .section-error"),
        available: !!document.querySelector("#line-a details.shared-explanation")
      });
      document.body.appendChild(out);
    })();</script>"""
    observed = _observe(_shared_model(), probe=probe, example=example)
    assert observed["drawn"]
    assert observed["available"]


if __name__ == "__main__":
    unittest.main()
