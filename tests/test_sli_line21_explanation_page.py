"""Track 2: render the saved line 21 explanation through the production page."""
from __future__ import annotations

from tests.helpers.chrome_startup_slot import browser_startup_slot

import copy
import html
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import validate_presentation_model
from tests.support import act
import tests.test_sli_track5_worksheet_integration as t5

ROOT = Path(__file__).resolve().parents[1]
LINE21 = "line-sch1-21"
GOLDEN = ROOT / "packages/sample_data/f1098e_student_loan_interest_track6/presentation/below-floor.presentation-model.v1.json"


def _browser() -> str | None:
    candidates = [
        *sorted(Path.home().glob("Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True),
        *sorted(Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
    ]
    found = next((str(path) for path in candidates if path.is_file()), None)
    return found or shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")


BROWSER = _browser()


def _saved_model(case: str) -> dict[str, Any]:
    if case == "C1":
        ws = t5.Return(wages=50000, amounts={"cedar": 3000.0})
        with ws.raw:
            ws.plain()
            return t5.run_live(ws.acts(), "demo.run.track2.c1").model
    if case == "C3":
        ws = t5.Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            # Record an explicit non-inclusion of autumn on birch so the two statements
            # carry distinct rendered response values while both stay supported ($2,300).
            ws.link("statement-inclusion", "autumn", "birch", "no")
            return t5.run_live(ws.acts(), "demo.run.track2.c3").model
    if case == "C8":
        ws = t5.Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.statement["cedar"])
            return t5.run_live(ws.acts(), "demo.run.track2.c8").model
    if case == "C10":
        ws = t5.Return(wages=50000, amounts={"cedar": 3000.0})
        with ws.raw:
            ws.old_answers("cedar")
            return t5.run_live(ws.acts(), "demo.run.track2.c10").model
    if case == "Z1":
        from tests.test_form1099g_box1_schedule1_line7 import _attested

        ws = t5.Return(wages=50000, amounts={"cedar": 3000.0})
        with ws.raw:
            ws.plain()
            revision = ws.log.read().revision
            ws.log.append(act(revision, "assertion", {"finding": _attested(
                "demo.track2.z1.dependent-override",
                "tax.us.2025.sli-scope.not-claimed-as-dependent|tax-year=2025", "no",
            )}), expected_revision=revision)
            return t5.run_live(ws.acts(), "demo.run.track2.z1").model
    if case == "R1":
        ws = t5.Return()
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.answer("loan", "autumn", "yes")
            ws.answer("enroll", "autumn", "yes")
            ws.common_answers("cedar", skip=("no-related-person-interest",))
            return t5.run_live(ws.acts(), "demo.run.track2.r1").model
    if case == "Missing":
        from packages.tax.sli_relationship_recording import record_borrowing_answer_durably

        ws = t5.Return(amounts={"cedar": 1500.0})
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            record_borrowing_answer_durably(
                ws.log, ws.registry, question="loan-paid-only-school-costs",
                borrowing_ref=ws.borrowing["autumn"], response="yes",
                submission_id="demo.track2.page-no-wording.loan-cost",
                evidence_id="demo.evidence.track2.page-no-wording.loan-cost", actor=t5.USER,
                at="2026-10-04T10:00:00Z", recognition_context=None,
            )
            ws.answer("enroll", "autumn", "yes")
            ws.common_answers("cedar")
            return t5.run_live(ws.acts(), "demo.run.track2.page-missing-wording").model
    raise AssertionError(case)


@pytest.mark.live
@unittest.skipIf(BROWSER is None, "no headless Chromium available")
class SavedLine21ExplanationPage(unittest.TestCase):
    models: dict[str, dict[str, Any]] = {}
    _temp: tempfile.TemporaryDirectory[str]
    workspace: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="sli-track2-page-")
        cls.workspace = Path(cls._temp.name) / "workspace"
        cls.workspace.mkdir()
        cls.models = {}
        cls.models["v33"] = json.loads(GOLDEN.read_text("utf-8"))

    @classmethod
    def _model(cls, case: str) -> dict[str, Any]:
        if case not in cls.models:
            cls.models[case] = _saved_model(case)
        return cls.models[case]

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def _page(self, model: dict[str, Any]) -> str:
        validate_presentation_model(model)
        path = self.workspace / "model.json"
        path.write_text(json.dumps(model), "utf-8")
        output = self.workspace / "page.html"
        output.write_bytes(_render_page(ROOT, WorkspaceCapability(self.workspace), path))
        page = output.read_text("utf-8")
        if str(model.get("runId", "")).startswith("demo.run.track2."):
            artifact_root = ROOT / "temp/track2"
            artifact_root.mkdir(parents=True, exist_ok=True)
            run_id = str(model["runId"])
            (artifact_root / f"{run_id}.presentation.json").write_text(json.dumps(model, indent=2), "utf-8")
            (artifact_root / f"{run_id}.page.html").write_text(page, "utf-8")
        return page

    def _dump(self, page: str, *, suffix: str = "", width: int = 1440, height: int = 1800,
              screenshot: Path | None = None) -> str:
        path = self.workspace / ("view" + suffix + ".html")
        path.write_text(page, "utf-8")
        profile = self.workspace / ("profile" + suffix)
        command = [str(BROWSER), "--headless", "--disable-gpu", "--no-sandbox",
                   f"--user-data-dir={profile}", f"--window-size={width},{height}",
                   "--virtual-time-budget=5000", "--run-all-compositor-stages-before-draw"]
        if screenshot is None:
            command.extend(["--dump-dom", path.as_uri()])
        else:
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            command.extend([f"--screenshot={screenshot}", path.as_uri()])
        with browser_startup_slot():
            result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=True)
        return result.stdout

    def _line(self, case: str) -> tuple[str, str, list[str]]:
        page = self._page(copy.deepcopy(self._model(case)))
        script = """<script>(() => {
          const line = document.querySelector('#line-sch1-21 .line');
          const closed = line.innerText;
          line.querySelectorAll('details').forEach((item) => { item.open = true; });
          const opened = line.innerText;
          line.setAttribute('data-track2-row-texts', JSON.stringify(
            Array.from(line.querySelectorAll('.line21-row')).map((row) => row.innerText)));
          line.setAttribute('data-track2-group-texts', JSON.stringify(
            Array.from(line.querySelectorAll('.line21-group')).map((group) => ({
              title: group.querySelector('h4').innerText,
              items: Array.from(group.querySelectorAll('li')).map((item) => item.innerText),
            }))));
          const box = document.createElement('pre'); box.id = 'track2-visible';
          box.textContent = 'COLLAPSED\\n' + closed + '\\nEXPANDED\\n' + opened;
          document.body.appendChild(box);
        })();</script>"""
        page = page.replace("</body>", script + "</body>")
        dom = self._dump(page, suffix="-" + case)
        match = __import__("re").search(r'<pre id="track2-visible">(.*?)</pre>', dom, __import__("re").S)
        self.assertIsNotNone(match, "browser did not return the visible line text")
        content = html.unescape(match.group(1))
        collapsed, expanded = content.split("EXPANDED", 1)
        self.assertIn("COLLAPSED", collapsed)
        row_match = __import__("re").search(r'data-track2-row-texts="([^"]*)"', dom)
        self.assertIsNotNone(row_match)
        rows = json.loads(html.unescape(row_match.group(1)))
        self._group_texts = json.loads(html.unescape(__import__("re").search(
            r'data-track2-group-texts="([^"]*)"', dom).group(1)))
        return collapsed.split("COLLAPSED", 1)[1].strip(), expanded.strip(), rows

    def _screenshot(self, case: str, width: int, height: int, size: str) -> None:
        page = self._page(copy.deepcopy(self._model(case)))
        script = """<script>(() => {
          const line = document.querySelector('#line-sch1-21 .line');
          line.querySelectorAll('details').forEach((item) => { item.open = true; });
          line.scrollIntoView();
        })();</script>"""
        page = page.replace("</body>", script + "</body>")
        path = ROOT / "temp/track2" / f"{case.lower()}-line21-{size}-expanded.png"
        self._dump(page, suffix="-shot-" + case + "-" + size, width=width, height=height, screenshot=path)
        check_script = """<script>(() => {
          const line = document.querySelector('#line-sch1-21 .line');
          line.querySelectorAll('details').forEach((item) => { item.open = true; });
          const nodes = [line, ...line.querySelectorAll('*')];
          const overflow = nodes.filter((node) => node.scrollWidth > node.clientWidth + 1).length;
          line.setAttribute('data-track2-overflow-count', String(overflow));
        })();</script>"""
        dom = self._dump(page.replace("</body>", check_script + "</body>"),
                         suffix="-overflow-" + case + "-" + size, width=width, height=height)
        match = __import__("re").search(r'data-track2-overflow-count="(\d+)"', dom)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "0", f"line 21 content overflows at {width}px")

    def test_c1_shows_separate_answers_assumptions_working_and_run(self) -> None:
        collapsed, text, _rows = self._line("C1")
        self.assertIn("What this form accounts for", collapsed)
        self.assertIn("What the person said", text)
        self.assertIn("What the calculation used", text)
        self.assertIn("What it assumed", text)
        self.assertIn("Recorded, not used", text)
        self.assertIn("Left with you:", text)
        self.assertIn("Form 1098-E box 1: 3000", text)
        self.assertIn("Autumn study loan", text)
        self.assertIn("Interest reported (worksheet line 1): 3000", text)
        self.assertIn("Income the worksheet used: 50000", text)
        for parameter_id in ("sli-interest-cap", "sli-magi-phase-range", "sli-magi-threshold"):
            self.assertIn(parameter_id, text)
            self.assertNotIn(parameter_id, collapsed)
        self.assertIn("Deduction: 2500", text)
        self.assertIn("Run ID: demo.run.track2.c1", text)
        self.assertNotIn("DEPENDENCY_INVALID", text)
        groups = self._group_texts
        self.assertEqual([group["title"] for group in groups], [
            "What the person said", "What the calculation used", "What it assumed", "Recorded, not used",
        ])
        self.assertTrue(groups[0]["items"])
        self.assertTrue(groups[2]["items"])
        self.assertTrue(all(item not in groups[0]["items"] for item in groups[2]["items"]))
        for width, height, name in ((1440, 2200, "desktop"), (390, 3200, "mobile")):
            self._screenshot("C1", width, height, name)

    def test_c3_answers_stay_with_their_own_statement(self) -> None:
        _, text, rows = self._line("C3")
        self.assertIn("Cedar Servicing", text)
        self.assertIn("Birch Servicing", text)
        self.assertIn("Form 1098-E box 1: 1500", text)
        self.assertIn("Form 1098-E box 1: 800", text)
        self.assertIn("What this form accounts for", text)
        self.assertEqual(len(rows), 2)
        # Row order is not a contract; find each statement's own row by its
        # own content, not by position.
        cedar_index = next(index for index, row in enumerate(rows) if "Cedar Servicing" in row)
        birch_index = next(index for index, row in enumerate(rows) if "Birch Servicing" in row)
        self.assertNotEqual(cedar_index, birch_index)
        self.assertIn("Autumn study loan", rows[cedar_index])
        self.assertIn("Spring study loan", rows[birch_index])
        # The saved model's rows share the DOM's order, so the same index
        # into each pairs the right statement with its own answers.
        source_rows = self._model("C3")["line21Explanation"]["rows"]
        for index, source_row in enumerate(source_rows):
            self.assertIn(source_row["statementLabel"]["lender"], rows[index])
            for loan in source_row["loans"]:
                self.assertIn(loan, rows[index])
        plain_responses = {
            "yes": "yes",
            "no": "no",
            "cannot-tell": "cannot tell",
            "sli.financing.affirmed": "affirmed",
            "sli.financing.denied": "denied",
            "sli.financing.withdrawn": "withdrawn",
            "sli.financing.unresolved": "unresolved",
            "sli.statement-inclusion.affirmed": "affirmed",
            "sli.statement-inclusion.denied": "denied",
            "sli.statement-inclusion.withdrawn": "withdrawn",
            "sli.statement-inclusion.unresolved": "unresolved",
            "sli.statement-inclusion.scope-unresolved": "unresolved about which loan",
        }
        answer_texts = []
        for source_row in source_rows:
            answer_texts.append([
                (
                    f"Current. {answer['proposition']} Recorded answer: "
                    f"{plain_responses[answer['response']]}."
                )
                if answer.get("proposition") else
                f"Current. Recorded answer: {plain_responses[answer['response']]}."
                for answer in source_row["account"]["said"]["current"]
            ])
        for own_text in answer_texts[0]:
            self.assertIn(own_text, rows[0])
        for own_text in answer_texts[1]:
            self.assertIn(own_text, rows[1])
        cross_row_texts = set(answer_texts[0]) ^ set(answer_texts[1])
        self.assertTrue(
            cross_row_texts,
            "C3 statements must carry at least one distinct rendered answer to test isolation",
        )
        self.assertIn("Recorded answer: denied.", rows[birch_index])
        self.assertNotIn("Recorded answer: denied.", rows[cedar_index])
        for text_from_other_answer in cross_row_texts:
            if text_from_other_answer in answer_texts[0]:
                self.assertNotIn(text_from_other_answer, rows[1])
            if text_from_other_answer in answer_texts[1]:
                self.assertNotIn(text_from_other_answer, rows[0])

    def test_c8_reason_row_and_supported_row_remain_distinct(self) -> None:
        collapsed, text, rows = self._line("C8")
        self.assertIn("See the reason above", text)
        self.assertIn("Form 1098-E box 1: 800", text)
        self.assertNotIn("Missing dependency code(s)", text)
        self.assertNotIn("Form 1098-E box 1: 1500", text)
        self.assertEqual(len(rows), 2)
        cedar_index = next(index for index, row in enumerate(rows) if "Cedar Servicing" in row)
        birch_index = next(index for index, row in enumerate(rows) if "Birch Servicing" in row)
        self.assertNotEqual(cedar_index, birch_index)
        self.assertIn("See the reason above", rows[cedar_index])
        self.assertNotIn("Form 1098-E box 1: 1500", rows[cedar_index])
        self.assertIn("Form 1098-E box 1: 800", rows[birch_index])
        for width, height, name in ((1440, 2400, "desktop"), (390, 3400, "mobile")):
            self._screenshot("C8", width, height, name)

    def test_c10_working_has_no_statement_basis_details(self) -> None:
        collapsed, text, _rows = self._line("C10")
        self.assertIn("Form 1098-E box 1: 3000", text)
        self.assertIn("How the amount was worked out", collapsed)
        self.assertIn("The calculation used the older method alone.", text)
        self.assertIn("The older yes is the method for this form. No current loan link was recorded.", text)
        self.assertNotIn("What this statement's loan link rests on", text)
        for width, height, name in ((1440, 2200, "desktop"), (390, 3000, "mobile")):
            self._screenshot("C10", width, height, name)

    def test_missing_wording_message_is_visible_for_only_that_saved_answer(self) -> None:
        _, text, rows = self._line("Missing")
        self.assertEqual(len(rows), 1)
        source_row = self._model("Missing")["line21Explanation"]["rows"][0]
        by_type = {a["factType"]: a for a in source_row["basis"]["answers"]}
        self.assertNotIn("proposition", by_type["tax.us.2025.sli.loan-paid-only-school-costs"])
        self.assertTrue(by_type["tax.us.2025.sli.enrolled-at-least-half-time"].get("proposition"))
        # On core v1 (Track 2 account rendering), an answer saved without question wording
        # falls back to its canonical proposition in the rendered account view while the
        # other saved answers keep their recorded question wording.
        self.assertIn("Current. The borrowing paid only for school costs. Recorded answer: yes.", rows[0])
        self.assertIn(
            "Current. During the schooling this loan paid for, the student was enrolled at least half-time",
            rows[0],
        )

    def test_z1_r1_and_v33_boundary(self) -> None:
        _, z1, _rows = self._line("Z1")
        self.assertIn("Interest reported (worksheet line 1): 3000", z1)
        self.assertIn("Deduction: 0", z1)
        self.assertNotIn("Limit ", z1)
        _, r1, _rows = self._line("R1")
        self.assertIn("See the reason above", r1)
        self.assertNotIn("What this statement's loan link rests on", r1)
        collapsed, expanded, rows = self._line("v33")
        self.assertEqual(collapsed, expanded)
        self.assertEqual(rows, [])
        self.assertNotIn("Statements on this line", expanded)

    def test_malformed_block_is_contained_to_line21(self) -> None:
        model = copy.deepcopy(self._model("C1"))
        valid_page = self._page(model)
        valid_payload = json.dumps(model, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        malformed = copy.deepcopy(model)
        malformed["line21Explanation"]["working"]["parameters"] = "invalid"
        bad_payload = json.dumps(malformed, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        boundary = """<script>
          const target = document.createElement('pre'); target.id = 'track2-boundary';
          const line21 = document.querySelector('#line-sch1-21 .line');
          const line10 = document.querySelector('#line-10 .line');
          target.textContent = JSON.stringify({line21Error: !!line21.querySelector('.section-error'),
            line10Error: !!line10.querySelector('.section-error'), line10Text: line10.innerText});
          document.body.appendChild(target);
        </script>"""
        dom = self._dump(valid_page.replace(valid_payload, bad_payload).replace("</body>", boundary + "</body>"),
                         suffix="-malformed")
        self.assertIn("This section's saved explanation could not be displayed safely.", dom)
        observed = __import__("re").search(r'<pre id="track2-boundary">(.*?)</pre>', dom, __import__("re").S)
        self.assertIsNotNone(observed)
        boundary_result = json.loads(html.unescape(observed.group(1)))
        self.assertTrue(boundary_result["line21Error"])
        self.assertFalse(boundary_result["line10Error"])


if __name__ == "__main__":
    unittest.main()
