"""Track 3 saved mortgage explanation on the current core."""
from __future__ import annotations

import json
import unittest

import pytest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, cast

from packages.derivation.presentation_projection import PresentationModelError, validate_presentation_model
from tests import core_v1
from tests.helpers.current_core_upgrade import finish
from tests.helpers.rule_slice import SliceRun
from tests.helpers.view_model import build_view_model
from tests.test_f1098_circumstances_calculation import (
    _run,
)
import tests.test_f1098_circumstances_calculation as _calc_module
import tests.test_f1098_v43_debt_limit_fix as _v43_module

_calc = cast(Any, _calc_module)
_v43 = cast(Any, _v43_module)


def _read_current(path: Path) -> dict[str, Any]:
    candidate = path if path.is_file() else core_v1.content_path(path.name)
    return cast(dict[str, Any], json.loads(candidate.read_text(encoding="utf-8")))


@contextmanager
def _current_core() -> Iterator[None]:
    """Point the removed-package builders at core v1 for one explanation run."""
    saved = (
        (_v43, _v43.PACKAGE_PATH, _v43.REGISTRY_PATH, _v43.RELEASE_PATH, _v43._read_json),
        (_calc, _calc.PACKAGE_PATH, _calc.REGISTRY_PATH, _calc.RELEASE_PATH, _calc._read_json),
    )
    answers = dict(_calc.DEFAULT_ANSWERS)
    original_acts = _calc._acts

    def _acts_on_v1(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        rows = original_acts(*args, **kwargs)
        kept = [row for row in rows if row.get("kind") != "package-adoption"]
        return finish(kept, note="demo.f1098.explanation", actor=_calc.USER)

    for module in (_v43, _calc):
        module.PACKAGE_PATH = core_v1.PACKAGE
        module.REGISTRY_PATH = core_v1.REGISTRY
        module.RELEASE_PATH = core_v1.RELEASE
        module._read_json = _read_current
    _calc._acts = _acts_on_v1
    _calc.DEFAULT_ANSWERS = {
        "filing-unit-owns-home": "yes",
        "shared-main-home": "yes",
        **{key: value for key, value in answers.items()
           if key not in {"owns-the-home", "lives-there-most-of-the-time"}},
    }
    try:
        yield
    finally:
        for module, package, registry, release, reader in saved:
            module.PACKAGE_PATH = package
            module.REGISTRY_PATH = registry
            module.RELEASE_PATH = release
            module._read_json = reader
        _calc._acts = original_acts
        _calc.DEFAULT_ANSWERS = answers


class TestF1098CircumstancesExplanation(unittest.TestCase):
    def _saved_model(self, name: str, interest: float | None, **kwargs: Any) -> dict[str, Any]:
        # The slice run returns the presentation model. This second JSON
        # round-trip models a fresh page load with no result object.
        with _current_core():
            _report, saved_model, _result = _run(name, interest, **kwargs)
        reloaded = cast(dict[str, Any], json.loads(json.dumps(saved_model)))
        validate_presentation_model(reloaded)
        return reloaded

    def test_qualified_and_qualified_zero_show_exact_basis_and_payer(self) -> None:
        for name, amount in (("explain-qualified", 20000.0), ("explain-qualified-zero", 0.0)):
            with self.subTest(name=name):
                model = self._saved_model(name, amount)
                block = model["mortgageInterestExplanation"]
                account = block["accounts"][0]
                self.assertEqual(account["reason"], "qualified")
                self.assertEqual(account["deductibleAmount"], amount)
                self.assertEqual(account["reportedInterest"]["value"], amount)
                self.assertEqual(account["statementKeys"]["payer"], "demo.f1098.lender.a")
                self.assertEqual(account["statementLabel"]["lender"], "Synthetic lender")
                self.assertEqual(set(account["basis"]), {"said", "derived", "assumed", "left_with_person"})
                self.assertTrue(account["sourceDocuments"])
                self.assertTrue(account["personAnswers"])
                # Runtime publishes unused timing defaults, but the selected
                # purchase branch does not pin them; they are not account support.
                self.assertEqual(account["declaredDefaults"], [])
                self.assertTrue(all(row["title"] and row["origin"]["kind"] == "recorded" for row in account["personAnswers"]))

    def test_justified_zeros_use_their_own_content_not_qualified_basis(self) -> None:
        cases = (
            ("explain-zero-collateral", {"home-is-collateral": "no", "what-the-money-paid-for": "unrelated-personal-expense"}, "not-collateral"),
            ("explain-zero-payment", {"paid-the-interest": "no", "what-the-money-paid-for": "unrelated-personal-expense"}, "not-paid"),
            ("explain-zero-personal", {"what-the-money-paid-for": "unrelated-personal-expense", "loan-timing-relative-to-purchase": "no", "loan-timing-relative-to-building-or-improving": "no"}, "use-unrelated-personal-expense"),
        )
        for name, answers, expected in cases:
            with self.subTest(name=name):
                model = self._saved_model(name, 20000.0, answers=answers)
                account = model["mortgageInterestExplanation"]["accounts"][0]
                self.assertEqual(account["reason"], expected)
                self.assertEqual(account["deductibleAmount"], 0)
                self.assertEqual(account["reportedInterest"]["value"], 20000)
                self.assertNotIn("basis", account)
                self.assertTrue(account["description"])
                self.assertTrue(account["personAnswers"])

    def test_consumed_box9_default_keeps_exact_parameter_pin(self) -> None:
        model = self._saved_model("explain-box9-default", 20000.0, omit_box9=True)
        account = model["mortgageInterestExplanation"]["accounts"][0]
        defaults = [item for item in account["declaredDefaults"] if item["factType"].endswith("box9-number-of-properties")]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["response"], "1")
        self.assertEqual(defaults[0]["origin"]["parameter"], {
            "id": "tax.us.2025.parameter.f1098-box9-default-single-property", "version": "v1",
        })
        self.assertFalse(any(item["factType"].endswith("loan-timing-relative-to-purchase") for item in account["declaredDefaults"]))

    def _amount_publication(self, name: str, **kwargs: Any) -> tuple[SliceRun, dict[str, Any]]:
        with _current_core():
            _, _, outcome = _run(name, 20000.0, **kwargs)
        run: SliceRun = outcome.slice_run
        amount, = (
            publication.finding for publication in run.forward.publications
            if publication.finding.get("symbol") == "tax.us.2025.schedule-a.line8a"
        )
        return run, amount

    def test_incidental_parameter_pin_does_not_change_recorded_reason(self) -> None:
        run, amount = self._amount_publication("explain-incidental-pin", answers={"home-is-collateral": "no"})
        amount["pins"].append({
            "role": "parameter", "id": "tax.us.2025.f1098.mortgage-interest-limit", "version": "v1",
        })
        model = json.loads(json.dumps(build_view_model(run)))
        validate_presentation_model(model)
        account = model["mortgageInterestExplanation"]["accounts"][0]
        self.assertEqual(account["reason"], "not-collateral")
        self.assertEqual(account["deductibleAmount"], 0)

    def test_completed_singleton_with_broken_publication_identity_fails(self) -> None:
        run, amount = self._amount_publication("explain-broken-identity")
        pins = amount["pins"]
        amount["pins"] = [
            pin for pin in pins
            if not (pin.get("role") == "input" and pin.get("id") == "demo.f1098.box1.0")
        ]
        self.assertEqual(len(pins) - len(amount["pins"]), 1)
        with self.assertRaisesRegex(
            PresentationModelError,
            r"completed mortgage reason and amount do not share one recorded statement identity",
        ):
            build_view_model(run)

    def test_unresolved_and_multiple_statements_have_no_completed_account(self) -> None:
        unresolved = self._saved_model("explain-unresolved", 20000.0, answers={"paid-the-interest": "cannot-tell"})
        self.assertNotIn("mortgageInterestExplanation", unresolved)
        unresolved_field = next(row for row in unresolved["sections"] if row["field"]["id"] == "tax.us.2025.form.f1098.residence-interest-unresolved")
        self.assertTrue(unresolved_field["resolved"]["reasons"])
        multiple = self._saved_model("explain-multiple", 15000.0, second_interest=5000.0)
        self.assertNotIn("mortgageInterestExplanation", multiple)
        closed_empty = self._saved_model("explain-closed-empty", None)
        self.assertNotIn("mortgageInterestExplanation", closed_empty)

    def test_withdrawn_timing_answer_is_not_current_account_support(self) -> None:
        model = self._saved_model(
            "explain-withdrawn-timing", 20000.0,
            answers={"what-the-money-paid-for": "unrelated-personal-expense", "loan-timing-relative-to-building-or-improving": "no"},
            answer_history={"loan-timing-relative-to-purchase": ["no"]},
            retract_answer="loan-timing-relative-to-purchase",
        )
        self.assertNotIn("mortgageInterestExplanation", model)
        unresolved = next(row for row in model["sections"] if row["field"]["id"] == "tax.us.2025.form.f1098.residence-interest-unresolved")
        self.assertTrue(unresolved["resolved"]["reasons"])

    def test_corrected_answer_replaces_old_support_in_saved_account(self) -> None:
        model = self._saved_model(
            "explain-correction", 20000.0,
            answer_history={"home-is-collateral": ["yes", "no"]},
        )
        account = model["mortgageInterestExplanation"]["accounts"][0]
        self.assertEqual(account["reason"], "not-collateral")
        collateral = [answer for answer in account["personAnswers"] if answer["factType"].endswith("home-is-collateral")]
        self.assertEqual(len(collateral), 1)
        self.assertEqual(collateral[0]["response"], "no")

    def test_cannot_tell_is_person_answer_and_default_is_not_promoted(self) -> None:
        unresolved = self._saved_model("explain-cannot-tell-timing", 20000.0, answers={
            "what-the-money-paid-for": "unrelated-personal-expense",
            "loan-timing-relative-to-purchase": "cannot-tell",
            "loan-timing-relative-to-building-or-improving": "no",
        })
        self.assertNotIn("mortgageInterestExplanation", unresolved)
        purchase = self._saved_model("explain-purchase-answer", 20000.0, answers={
            "what-the-money-paid-for": "unrelated-personal-expense",
            "loan-timing-relative-to-purchase": "no",
            "loan-timing-relative-to-building-or-improving": "no",
        })
        account = purchase["mortgageInterestExplanation"]["accounts"][0]
        timing = [item for item in account["personAnswers"] if item["factType"].endswith("loan-timing-relative-to-purchase")]
        self.assertEqual(len(timing), 1)
        self.assertEqual(timing[0]["response"], "no")
        self.assertFalse(any(item["factType"].endswith("loan-timing-relative-to-purchase") for item in account["declaredDefaults"]))

    def test_strict_saved_model_rejects_ambiguous_or_malformed_accounts(self) -> None:
        import copy

        model = self._saved_model("explain-strict", 20000.0)
        zero_model = self._saved_model("explain-strict-zero", 20000.0, answers={"home-is-collateral": "no"})
        malformed = copy.deepcopy(zero_model)
        malformed["mortgageInterestExplanation"]["accounts"][0]["deductibleAmount"] = 1
        with self.assertRaises(PresentationModelError):
            validate_presentation_model(malformed)
        for field in ("reportedInterest", "deductibleAmount"):
            for invalid in (float("nan"), float("inf")):
                malformed = copy.deepcopy(model)
                if field == "reportedInterest":
                    malformed["mortgageInterestExplanation"]["accounts"][0][field]["value"] = invalid
                else:
                    malformed["mortgageInterestExplanation"]["accounts"][0][field] = invalid
                with self.assertRaises(PresentationModelError):
                    validate_presentation_model(malformed)
        malformed = copy.deepcopy(model)
        malformed["mortgageInterestExplanation"]["accounts"][0]["declaredDefaults"].append({
            "findingId": "demo.default", "factType": "tax.us.2025.f1098.box9-number-of-properties",
            "title": "box 9", "response": "1", "origin": {"kind": "declared-default", "parameter": {"id": "demo.parameter"}},
        })
        with self.assertRaises(PresentationModelError):
            validate_presentation_model(malformed)
        malformed = copy.deepcopy(model)
        malformed["mortgageInterestExplanation"]["accounts"][0]["sourceDocuments"][0]["origin"]["findingId"] = "stale"
        with self.assertRaises(PresentationModelError):
            validate_presentation_model(malformed)

    def test_borrowing_reader_functions_match_the_product_page(self) -> None:
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        product = (root / "packages/presentation/pages/citation-walk.v1.html").read_text("utf-8")
        harness = (root / "tools/presentation_harness/examples/pages/citation-walk.v1.html").read_text("utf-8")

        def mortgage_reader_functions(page: str, ending: str) -> str:
            start = page.index("function validateMortgageBorrowingExplanation(")
            end = page.index(ending, start)
            return page[start:end].strip()

        product_functions = mortgage_reader_functions(product, "\ndocument.addEventListener")
        harness_functions = mortgage_reader_functions(harness, "\n\nconst sectionsRoot")
        self.assertEqual(harness_functions, product_functions)


_LIVE_CALL_SECONDS = {
    "test_withdrawn_timing_answer_is_not_current_account_support": 0.6,
    "test_completed_singleton_with_broken_publication_identity_fails": 0.7,
    "test_corrected_answer_replaces_old_support_in_saved_account": 0.7,
    "test_incidental_parameter_pin_does_not_change_recorded_reason": 0.7,
    "test_consumed_box9_default_keeps_exact_parameter_pin": 0.8,
    "test_cannot_tell_is_person_answer_and_default_is_not_promoted": 1.4,
    "test_qualified_and_qualified_zero_show_exact_basis_and_payer": 1.4,
    "test_unresolved_and_multiple_statements_have_no_completed_account": 2.0,
    "test_justified_zeros_use_their_own_content_not_qualified_basis": 2.1,
    "test_strict_saved_model_rejects_ambiguous_or_malformed_accounts": 3.1,
}
for _name, _seconds in _LIVE_CALL_SECONDS.items():
    setattr(
        TestF1098CircumstancesExplanation,
        _name,
        pytest.mark.live(reason=f"about {_seconds:.1f}s")(
            getattr(TestF1098CircumstancesExplanation, _name)
        ),
    )


if __name__ == "__main__":
    unittest.main()
