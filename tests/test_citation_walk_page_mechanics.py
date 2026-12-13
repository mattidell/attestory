"""Rendering mechanics of the saved citation-walk page, on a synthetic model.

The page is the product page, filled by ``live_session._render_page`` as a
live session fills it, and read back from a headless Chrome DOM dump. The
model is a synthetic flat presentation model with two demo lines and no
tax content. The checks are about what the renderer does with what the model
says, not about any line's wording:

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

from packages.derivation.live_session import _render_page
from packages.derivation.presentation_projection import validate_presentation_model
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


@unittest.skipIf(dump_chrome() is None, "no headless Chromium available")
class CitationWalkPageMechanics(unittest.TestCase):
    def _observe(self, model: dict[str, Any], *, payload: dict[str, Any] | None = None) -> dict[str, Any]:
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
            page = _render_page(ROOT, capability, model_path).decode("utf-8")
            if payload is not None:
                embedded = json.dumps(model, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
                self.assertIn(embedded, page)
                page = page.replace(embedded, json.dumps(payload, ensure_ascii=True, separators=(",", ":"),
                                                         sort_keys=True))
            path = work / "page.html"
            path.write_text(page.replace("</body>", _PROBE + "</body>"), "utf-8")
            with browser_startup_slot():
                done = subprocess.run(
                    [str(dump_chrome()), "--headless", "--disable-gpu", "--no-sandbox",
                     f"--user-data-dir={work / 'profile'}", "--virtual-time-budget=5000",
                     "--dump-dom", path.as_uri()],
                    capture_output=True, text=True, timeout=60, check=True)
        match = re.search(r'<pre id="demo-mechanics">(.*?)</pre>', done.stdout, re.S)
        self.assertIsNotNone(match, "the page did not report its sections")
        assert match is not None
        observed: dict[str, Any] = json.loads(html.unescape(match.group(1)))
        return observed

    def test_supplied_reasons_replace_the_generic_explanation_and_disclosures_open(self) -> None:
        observed = self._observe(_model())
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
        observed = self._observe(model, payload=damaged)
        self.assertTrue(observed["a"]["error"])
        self.assertNotIn("not drawn", observed["a"]["opened"])
        self.assertFalse(observed["b"]["error"])
        self.assertIn(GENERIC, observed["b"]["collapsed"])


if __name__ == "__main__":
    unittest.main()
