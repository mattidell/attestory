"""Track 4: the student-loan support chain.

Per financing link, per statement inclusion and per Form 1098-E statement,
the chain decides from the person's recorded relationships and two ordinary
answers whether a statement is ``plain-case-supported`` or ``not-supported``,
and why. Every case here is recorded with the real recorder and review flow,
recovered fresh from the ActLog, validated as a package, marshalled from the
recovered state (with the replay applicability reading the coordinator
supplies), and run through both runners, which must agree.
"""
from __future__ import annotations

from functools import cache
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import citizen_checksum, package_instance_checksum
from packages.derivation.runner import RunResult
from packages.kernel.facts import fact_id_for, facts_of
from packages.kernel.findings import project
from tests import core_v1
from tests.helpers.rule_slice import (
    RuleSlice, SliceSpec, blocks, pin_ids, prepare_slice, run_slice, surface,
    subject_publications as published,
)
from tests.helpers.sli_recording import (
    BOX1, ENROLL, FIN, INCL, LOAN, MARKER, SCHOOL, SCOPE, USER, Workspace,
    _current_source_finding, _relationship_bundle_without_answers,
)

# Compatibility imports for the remaining student-loan fixtures.
__all__ = ["BOX1", "ENROLL", "FIN", "INCL", "LOAN", "USER", "Workspace", "surface", "published"]

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"
FIN_LINK = "tax.us.2025.sli.financing-schooling-link"
INCL_REASON = "tax.us.2025.sli.inclusion-support-reason"
SUPPORT = "tax.us.2025.sli.inclusion-support"
CONCLUSION = "tax.us.2025.sli.statement-loan-support"
REASON = "tax.us.2025.sli.statement-support-reason"
FIN_LINK_RULE = "tax.us.2025.rule.sli-financing-schooling-link"
INCL_REASON_RULE = "tax.us.2025.rule.sli-inclusion-support-reason"
SUPPORT_RULE = "tax.us.2025.rule.sli-inclusion-support"

SUPPORT_BUNDLE = "sli-support-chain.bundle.json"
SLICE_PARAMETERS = ("parameter.sli-statement-support-no-inclusion.json",)
INCLUSION_RULE_FILES = (
    "rule.sli-financing-schooling-link.json",
    "rule.sli-inclusion-financing-count.json",
    "rule.sli-inclusion-financing-unresolved-count.json",
    "rule.sli-inclusion-financing-withdrawn-count.json",
    "rule.sli-inclusion-loan-cost-answer-count.json",
    "rule.sli-inclusion-enrollment-answer-count.json",
    "rule.sli-inclusion-support-reason.json",
    "rule.sli-inclusion-support.json",
)
PACKAGE_ID = core_v1.PACKAGE_ID
CONCLUSION_RULE = "tax.us.2025.rule.sli-statement-loan-support"
REASON_RULE = "tax.us.2025.rule.sli-statement-support-reason"
STATEMENT_RULE_FILES = (
    "rule.sli-statement-inclusion-count.json",
    "rule.sli-statement-inclusion-unresolved-count.json",
    "rule.sli-statement-inclusion-withdrawn-count.json",
    "rule.sli-statement-applicability-marker-count.json",
    "rule.sli-statement-scope-unresolved-count.json",
    "rule.sli-statement-loan-support.json",
    "rule.sli-statement-support-reason.json",
)
# The qualification node declares what the support rule's plain case takes as given.
QUALIFICATION_RULE_FILES = (
    "rule.sli-inclusion-enrollment-answer.json",
    "rule.sli-inclusion-loan-cost-answer.json",
    "rule.sli-statement-enrollment-answer.json",
    "rule.sli-statement-loan-cost-answer.json",
    "rule.sli-loan-qualifies.json",
)
_load = core_v1.load_content


def _slice_citizens() -> list[tuple[dict[str, Any], str]]:
    """The per-financing and per-inclusion rules with what they read."""
    citizens: list[tuple[dict[str, Any], str]] = [
        (_load("f1098e.bundle.json"), "fact-type-bundle"),
        (_load("sli-relationship-source.bundle.v2.json"), "fact-type-bundle"),
        (_load(SUPPORT_BUNDLE), "fact-type-bundle"),
        (_load("family.f1098e-1.json"), "source-family"),
        (_load("closure-mapping.f1098e.1.json"), "source-closure-mapping"),
    ]
    citizens.extend((_load(name), "parameter") for name in SLICE_PARAMETERS)
    citizens.extend((_load(name), "computation") for name in INCLUSION_RULE_FILES)
    return citizens


@cache
def _support_slice(*, statements: bool = False) -> RuleSlice:
    citizens = _slice_citizens()
    if statements:
        citizens.append((_load("sli-worksheet-inputs.bundle.json"), "fact-type-bundle"))
        citizens.extend((_load(name), "computation")
                        for name in STATEMENT_RULE_FILES + QUALIFICATION_RULE_FILES)
        citizens.append((_load("workspace-posture.bundle.json"), "fact-type-bundle"))
        citizens.append((_load("parameter.posture-off.json"), "parameter"))
        citizens.append((_load("citation.form1040.sli-worksheet.json"), "citation"))
    pins = tuple((citizen["id"], citizen["version"], role) for citizen, role in citizens)
    spec = SliceSpec(
        package_id="demo.package.sli-statement-support" if statements else "demo.package.sli-inclusion-support",
        scope=core_v1.package()["scope"], members=pins,
        roots=tuple((citizen_id, version) for citizen_id, version, _ in pins),
    )
    return prepare_slice(spec, {(citizen["id"], citizen["version"]): citizen for citizen, _ in citizens},
                         registry_package=(PACKAGE_ID, core_v1.PACKAGE_VERSION))


def run_inclusion_chain(acts: tuple[dict[str, Any], ...], run_id: str) -> tuple[RunResult, RunResult]:
    result = run_slice(_support_slice(), acts, run_id, statement_claims=True)
    return result.forward, result.reference


def run_statement_support(acts: tuple[dict[str, Any], ...], run_id: str) -> RunResult:
    return run_slice(_support_slice(statements=True), acts, run_id, statement_claims=True).forward


# ---------------------------------------------------------------------------
# Slice 1: per financing link and per inclusion
# ---------------------------------------------------------------------------


class InclusionSupport(unittest.TestCase):
    def _run(self, ws: Workspace, tag: str) -> RunResult:
        forward, _ = run_inclusion_chain(ws.acts(), f"demo.run.track4.{tag}")
        return forward

    def _reason(self, ws: Workspace, result: RunResult, borrowing: str = "autumn",
                statement: str = "cedar") -> tuple[str, str]:
        """The inclusion's reason and its support, or the support's block."""
        incl = ws.inclusion_fact_id(borrowing, statement)
        support = published(result, SUPPORT).get(incl)
        if support is None:
            code, missing = blocks(result, SUPPORT_RULE)[incl]
            return (published(result, INCL_REASON)[incl]["value"], f"blocked {code} {' '.join(missing)}")
        return (published(result, INCL_REASON)[incl]["value"], support["value"])

    def test_plain_case_supports_and_pins_what_was_said(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.plain()
            result = self._run(ws, "plain")
            self.assertEqual(self._reason(ws, result), ("none", "1"))
            incl = ws.inclusion_fact_id("autumn", "cedar")
            reason = published(result, INCL_REASON)[incl]
            pins = pin_ids(reason)
            borrowing = (("borrowing", ws.borrowing["autumn"]),)
            # The inclusion, its current box 1 and both answers.
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pins)
            self.assertIn(ws.current_finding(BOX1, ws.statement_keys["cedar"]), pins)
            self.assertIn(ws.current_finding(LOAN, borrowing), pins)
            self.assertIn(ws.current_finding(ENROLL, borrowing), pins)
            # Support pins the reason and the financing-schooling link.
            [link] = published(result, FIN_LINK).values()
            self.assertIn(link["id"], pin_ids(published(result, SUPPORT)[incl]))
            # The financing link pins the financing and the schooling it names.
            self.assertIn(ws.claims[("financing", "autumn", "autumn")], pin_ids(link))
            school = str(_current_source_finding(ws.acts(), ws.registry, ws.school["autumn"])["id"])
            self.assertIn(school, pin_ids(link))
            self.assertIn(reason["id"], pin_ids(published(result, SUPPORT)[incl]))

    @pytest.mark.live  # rule-slice case: 2.1 s per call on CI runners; runs in verify
    def test_missing_answers_are_named_missing_never_no(self) -> None:
        for answered, expected in ((("enroll",), "loan-cost-answer-missing"),
                                   (("loan",), "enrollment-answer-missing"),
                                   ((), "loan-cost-answer-missing")):
            with self.subTest(answered=answered):
                ws = Workspace()
                with ws.raw:
                    ws.link("financing", "autumn", "autumn")
                    ws.link("statement-inclusion", "autumn", "cedar")
                    for question in answered:
                        ws.answer(question, "autumn", "yes")
                    self.assertEqual(self._reason(ws, self._run(ws, f"missing-{expected}")), (expected, "0"))

    @pytest.mark.live  # rule-slice case: 2.6 s per call on CI runners; runs in verify
    def test_no_and_cannot_tell_answers_do_not_support(self) -> None:
        for question, label in (("loan", "loan-cost"), ("enroll", "enrollment")):
            for response in ("no", "cannot-tell"):
                with self.subTest(question=question, response=response):
                    ws = Workspace()
                    with ws.raw:
                        ws.link("financing", "autumn", "autumn")
                        ws.link("statement-inclusion", "autumn", "cedar")
                        ws.answer(question, "autumn", response)
                        other = "enroll" if question == "loan" else "loan"
                        ws.answer(other, "autumn", "yes")
                        self.assertEqual(self._reason(ws, self._run(ws, f"{question}-{response}")),
                                         (f"{label}-{response}", "0"))

    def test_two_schoolings_do_not_support(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.plain()
            ws.link("financing", "autumn", "spring")
            result = self._run(ws, "two-schoolings")
            self.assertEqual(self._reason(ws, result), ("more-than-one-schooling", "0"))

    @pytest.mark.live  # rule-slice case: 1.9 s per call on CI runners; runs in verify
    def test_financing_outcomes_beside_a_remaining_affirmation(self) -> None:
        # Track 0d evidence 8: a second schooling's cannot-tell or withdrawal
        # keeps the loan out; an explicit no closes that pair and does not.
        for outcome, expected in (("cannot-tell", ("financing-cannot-tell", "0")),
                                  ("withdrawn", ("financing-withdrawn", "0")),
                                  ("no", ("none", "1"))):
            with self.subTest(outcome=outcome):
                ws = Workspace()
                with ws.raw:
                    ws.plain()
                    ws.link("financing", "autumn", "spring")
                    ws.outcome("financing", "autumn", "spring", outcome)
                    # Each schooling change ended the enrollment answer; it is given again.
                    ws.answer("enroll", "autumn", "yes")
                    self.assertEqual(self._reason(ws, self._run(ws, f"fin-{outcome}")), expected)

    def test_the_only_financing_cannot_tell_or_withdrawn_still_publishes_a_reason(self) -> None:
        # With no current financing there is no schooling link for support to
        # join; the reason is still published, and it is what the statement reads.
        no_link = f"blocked DEPENDENCY_ABSENT {FIN_LINK}"
        for outcome, expected in (("cannot-tell", "financing-cannot-tell"),
                                  ("withdrawn", "financing-withdrawn"),
                                  ("no", "no-schooling-link")):
            with self.subTest(outcome=outcome):
                ws = Workspace()
                with ws.raw:
                    ws.plain()
                    ws.outcome("financing", "autumn", "autumn", outcome)
                    self.assertEqual(self._reason(ws, self._run(ws, f"sole-fin-{outcome}")), (expected, no_link))

    def test_no_financing_link_is_a_missing_link(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.answer("loan", "autumn", "yes")
            ws.answer("enroll", "autumn", "yes")
            self.assertEqual(self._reason(ws, self._run(ws, "no-financing")),
                             ("no-schooling-link", f"blocked DEPENDENCY_ABSENT {FIN_LINK}"))

    def test_a_stale_schooling_blocks_its_link_and_the_inclusion_support(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.plain()
            ws.retract_source(ws.school["autumn"])
            result = self._run(ws, "stale-schooling")
            financing = fact_id_for(FIN, (("borrowing", ws.borrowing["autumn"]),) + tuple(
                facts_of(project(ws.acts(), ws.registry).fact_state)[ws.school["autumn"]].keys))
            self.assertEqual(blocks(result, FIN_LINK_RULE), {financing: ("DEPENDENCY_ABSENT", [SCHOOL])})
            self.assertEqual(published(result, FIN_LINK), {})
            # Track 0f item 1: the stale-target join blocks; nothing supports.
            self.assertEqual(self._reason(ws, result), ("none", f"blocked DEPENDENCY_ABSENT {FIN_LINK}"))

    def test_an_unrelated_borrowing_is_unaffected(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.outcome("financing", "autumn", "autumn", "withdrawn")
            result = self._run(ws, "unrelated")
            self.assertEqual(self._reason(ws, result),
                             ("financing-withdrawn", f"blocked DEPENDENCY_ABSENT {FIN_LINK}"))
            self.assertEqual(self._reason(ws, result, "spring", "birch"), ("none", "1"))
            spring = published(result, INCL_REASON)[ws.inclusion_fact_id("spring", "birch")]
            self.assertNotIn(ws.current_finding(LOAN, (("borrowing", ws.borrowing["autumn"]),)), pin_ids(spring))

    def test_a_second_loan_needs_its_own_answers(self) -> None:
        ws = Workspace()
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "autumn")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            result = self._run(ws, "second-loan")
            self.assertEqual(self._reason(ws, result), ("none", "1"))
            self.assertEqual(self._reason(ws, result, "spring", "birch"), ("enrollment-answer-missing", "0"))


# ---------------------------------------------------------------------------
# Slice 2: per statement on the adopted core
# ---------------------------------------------------------------------------


class StatementSupport(unittest.TestCase):
    def _run(self, ws: Workspace, tag: str) -> RunResult:
        return run_statement_support(ws.acts(), f"demo.run.track4.{tag}")

    def _statement(self, ws: Workspace, result: RunResult, statement: str = "cedar") -> tuple[str, str]:
        fact_id = ws.statement[statement]
        return (published(result, CONCLUSION)[fact_id]["value"], published(result, REASON)[fact_id]["value"])

    def _workspace(self) -> Workspace:
        ws = Workspace()
        ws.adopt_current()
        return ws

    def test_plain_case_is_supported_with_its_pins(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            result = self._run(ws, "statement-plain")
            self.assertEqual(self._statement(ws, result), ("plain-case-supported", "none"))
            conclusion = published(result, CONCLUSION)[ws.statement["cedar"]]
            pins = pin_ids(conclusion)
            incl = ws.inclusion_fact_id("autumn", "cedar")
            self.assertIn(ws.current_finding(BOX1, ws.statement_keys["cedar"]), pins)
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pins)
            self.assertIn(published(result, SUPPORT)[incl]["id"], pins)
            self.assertIn(CONCLUSION_RULE, pins)
            # What the plain case takes as given is declared on the qualification node.
            layered = _load("rule.sli-loan-qualifies.json")["layered"]
            self.assertTrue(layered["node"]["description"] and layered["left_with_person"])
            # A statement with no relationship claims is outside the case.
            self.assertEqual(self._statement(ws, result, "birch"), ("not-supported", "no-loan-link"))

    def test_every_current_statement_gets_a_result(self) -> None:
        ws = self._workspace()
        with ws.raw:
            result = self._run(ws, "statement-no-claims")
            self.assertEqual(set(published(result, CONCLUSION)), set(ws.statement.values()))
            self.assertEqual(set(published(result, REASON)), set(ws.statement.values()))
            self.assertEqual({value for value, _ in (self._statement(ws, result, name) for name in ws.statement)},
                             {"not-supported"})

    @pytest.mark.live  # rule-slice case: 3.7 s per call on CI runners; runs in verify
    def test_mixed_financing_scope_beside_an_unrelated_statement(self) -> None:
        self._mixed_scope("financing", (
            ("cannot-tell", ("not-supported", "financing-cannot-tell")),
            ("no", ("plain-case-supported", "none")),
            ("withdrawn", ("not-supported", "financing-withdrawn")),
            ("absence", ("plain-case-supported", "none")),
        ))

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_mixed_inclusion_scope_beside_an_unrelated_statement(self) -> None:
        self._mixed_scope("statement-inclusion", (
            ("cannot-tell", ("not-supported", "inclusion-cannot-tell")),
            ("no", ("plain-case-supported", "none")),
            ("withdrawn", ("not-supported", "inclusion-withdrawn")),
            ("absence", ("plain-case-supported", "none")),
        ))

    def _mixed_scope(self, kind: str, cases: tuple[tuple[str, tuple[str, str]], ...]) -> None:
        # Cedar's second link changes; Birch stays supported.
        for outcome, expected in cases:
            with self.subTest(kind=kind, outcome=outcome):
                ws = self._workspace()
                with ws.raw:
                    ws.plain()
                    ws.plain("spring", "spring", "birch")
                    if outcome != "absence":
                        if kind == "financing":
                            ws.link("financing", "autumn", "spring")
                            before = self._statement(ws, self._run(ws, f"mixed-{kind}-{outcome}-before"))
                            self.assertEqual(before, ("not-supported", "more-than-one-schooling"))
                            ws.outcome("financing", "autumn", "spring", outcome)
                            # Each schooling change ended the enrollment answer; it is given again.
                            ws.answer("enroll", "autumn", "yes")
                        else:
                            ws.link("statement-inclusion", "spring", "cedar")
                            before = self._statement(ws, self._run(ws, f"mixed-{kind}-{outcome}-before"))
                            self.assertEqual(before, ("not-supported", "more-than-one-loan"))
                            ws.outcome("statement-inclusion", "spring", "cedar", outcome)
                    result = self._run(ws, f"mixed-{kind}-{outcome}")
                    self.assertEqual(self._statement(ws, result), expected)
                    self.assertEqual(self._statement(ws, result, "birch"), ("plain-case-supported", "none"))

    def test_two_loans_and_two_schoolings(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "cedar")
            self.assertEqual(self._statement(ws, self._run(ws, "two-loans")), ("not-supported", "more-than-one-loan"))
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            ws.link("financing", "autumn", "spring")
            self.assertEqual(self._statement(ws, self._run(ws, "two-schoolings-statement")),
                             ("not-supported", "more-than-one-schooling"))

    def test_missing_answers_reach_the_statement_as_missing(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.answer("loan", "autumn", "yes")
            self.assertEqual(self._statement(ws, self._run(ws, "statement-missing")),
                             ("not-supported", "enrollment-answer-missing"))
            ws.answer("enroll", "autumn", "no")
            self.assertEqual(self._statement(ws, self._run(ws, "statement-enroll-no")),
                             ("not-supported", "enrollment-no"))

    def test_the_person_cannot_tell_which_loan_the_statement_covers(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            ws.doubt("cedar")
            result = self._run(ws, "statement-doubt")
            # A later identified answer on Cedar ends the doubt; here none came.
            self.assertEqual(self._statement(ws, result), ("not-supported", "statement-loan-cannot-tell"))
        ws = self._workspace()
        with ws.raw:
            ws.doubt("cedar")
            ws.plain()
            self.assertEqual(self._statement(ws, self._run(ws, "statement-doubt-answered")),
                             ("plain-case-supported", "none"))

    def test_a_stale_schooling_blocks_the_statement_and_leaves_the_sibling(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.school["autumn"])
            result = self._run(ws, "statement-stale-schooling")
            # Track 0f item 1: the chain blocks rather than publishing a result.
            incl = _current_source_finding(ws.acts(), ws.registry, ws.inclusion_fact_id("autumn", "cedar"))
            self.assertNotIn(ws.statement["cedar"], published(result, CONCLUSION))
            self.assertEqual(blocks(result, CONCLUSION_RULE),
                             {ws.statement["cedar"]: ("DEPENDENCY_INVALID", [incl["id"]])})
            self.assertEqual(blocks(result, REASON_RULE),
                             {ws.statement["cedar"]: ("DEPENDENCY_ABSENT", [CONCLUSION])})
            self.assertEqual(self._statement(ws, result, "birch"), ("plain-case-supported", "none"))

    def test_a_stale_statement_publishes_nothing_for_it_and_leaves_the_sibling(self) -> None:
        ws = self._workspace()
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.statement["cedar"])
            result = self._run(ws, "statement-stale-statement")
            self.assertNotIn(ws.statement["cedar"], published(result, CONCLUSION))
            self.assertNotIn(ws.inclusion_fact_id("autumn", "cedar"), published(result, INCL_REASON))
            self.assertEqual(self._statement(ws, result, "birch"), ("plain-case-supported", "none"))

    def test_claimed_statement_without_recordable_borrowing_answers_is_unsupported(self) -> None:
        ws = Workspace(relationship_bundle=_relationship_bundle_without_answers())
        ws.adopt_current()
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            result = self._run(ws, "statement-no-borrowing-answers")
            self.assertEqual(self._statement(ws, result), ("not-supported", "loan-cost-answer-missing"))


class ApplicabilityMarker(unittest.TestCase):
    """ADR 0077 Part 5 replay: an omitted inclusion refuses its own statement."""

    def _statement(self, ws: Workspace, result: RunResult, statement: str = "cedar") -> tuple[str, str]:
        fact_id = ws.statement[statement]
        return (published(result, CONCLUSION)[fact_id]["value"], published(result, REASON)[fact_id]["value"])

    def _run(self, ws: Workspace, tag: str) -> RunResult:
        return run_statement_support(ws.acts(), f"demo.run.track4.{tag}")

    def test_sole_omitted_link(self) -> None:
        ws = Workspace()
        ws.adopt_current()
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            a = ws.claims[("statement-inclusion", "autumn", "cedar")]
            ws.unscoped_rewrite("cedar", 1900.0)
            result = self._run(ws, "marker-sole")
            self.assertEqual(self._statement(ws, result), ("not-supported", "applicability-unestablished"))
            conclusion = published(result, CONCLUSION)[ws.statement["cedar"]]
            self.assertIn(a, pin_ids(conclusion))
            self.assertIn(ws.current_finding(BOX1, ws.statement_keys["cedar"]), pin_ids(conclusion))
            self.assertNotIn(ws.inclusion_fact_id("autumn", "cedar"), published(result, INCL_REASON))
            self.assertEqual(self._statement(ws, result, "birch"), ("plain-case-supported", "none"))
            # The reviewed route re-binds the inclusion and the plain case returns.
            ws.reviewed_amount_only("cedar", 1950.0)
            self.assertEqual(self._statement(ws, self._run(ws, "marker-sole-reviewed")),
                             ("plain-case-supported", "none"))

    def test_owners_mixed_case(self) -> None:
        ws = Workspace()
        ws.adopt_current()
        with ws.raw:
            ws.plain()
            a = ws.claims[("statement-inclusion", "autumn", "cedar")]
            ws.unscoped_rewrite("cedar", 1800.0)
            # B is confirmed against the new box 1 and is fully plain by itself.
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "cedar")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            result = self._run(ws, "marker-mixed")
            self.assertEqual(published(result, INCL_REASON)[ws.inclusion_fact_id("spring", "cedar")]["value"], "none")
            self.assertEqual(self._statement(ws, result), ("not-supported", "applicability-unestablished"))
            self.assertIn(a, pin_ids(published(result, CONCLUSION)[ws.statement["cedar"]]))
            # Re-bound by the reviewed route, the statement holds two loans.
            ws.reviewed_amount_only("cedar", 1850.0)
            self.assertEqual(self._statement(ws, self._run(ws, "marker-mixed-reviewed")),
                             ("not-supported", "more-than-one-loan"))


class Publication(unittest.TestCase):
    def test_current_core_registers_the_support_chain(self) -> None:
        package = core_v1.package()
        self.assertEqual(package["package_checksum"], package_instance_checksum(package))
        members = {(row["id"], row["version"]) for row in package["members"]}
        registry = _load(core_v1.REGISTRY.name)
        checksums = {(row["id"], row["version"]): row["checksum"] for row in registry["citizens"]}
        for name in (*INCLUSION_RULE_FILES, *STATEMENT_RULE_FILES, SUPPORT_BUNDLE, *SLICE_PARAMETERS,
                     "sli-relationship-source.bundle.json"):
            citizen = _load(name)
            key = (citizen["id"], citizen["version"])
            self.assertIn(key, members)
            self.assertEqual(checksums[key], citizen_checksum(citizen))


if __name__ == "__main__":
    unittest.main()
