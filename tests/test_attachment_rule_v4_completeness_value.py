"""Focused schema/content/package tests for ADR-0055's value-checked answers.

Hand-written positive and negative instances for the `check: "value"`
required-answer shape, plus package_validation's equals-in-domain guard.
ADR-0055 introduced the shape as attachment-rule.v4; it is part of the one
squashed ``attachment-rule.v1``. On the current core (v1) the Schedule D
attachment carries value-checked answers, so it is the committed instance.
This module covers the static shape only.
"""

from __future__ import annotations

import copy
import unittest
from typing import Any

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from tests import core_v1
from tools.package_successor import load_corpus

ATTACHMENT = "attachment.schedule-d.json"
ANSWER = "tax.us.2025.schedule-d-boundary.no-other-schedule-d-sources"


def _answer(**fields: Any) -> dict[str, Any]:
    return {"fact_type": {"id": ANSWER, "version": "v1"}, "symbol": ANSWER, **fields}


class AttachmentRuleValueCheckShape(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = DerivationSchemas()
        self.committed = core_v1.load_content(ATTACHMENT)

    def test_committed_attachment_with_value_checks_validates(self) -> None:
        self.assertIn("value", {a["check"] for a in self.committed["completeness"]["required_answers"]})
        self.schemas.validate_declared(self.committed)

    def test_presence_check_shape_unchanged(self) -> None:
        instance = copy.deepcopy(self.committed)
        instance["completeness"]["required_answers"] = [_answer(check="presence")]
        self.schemas.validate_declared(instance)

    def test_value_check_requires_equals(self) -> None:
        instance = copy.deepcopy(self.committed)
        instance["completeness"]["required_answers"] = [_answer(check="value")]
        with self.assertRaises(Exception):
            self.schemas.validate_declared(instance)

    def test_presence_check_rejects_equals(self) -> None:
        instance = copy.deepcopy(self.committed)
        instance["completeness"]["required_answers"] = [_answer(check="presence", equals="yes")]
        with self.assertRaises(Exception):
            self.schemas.validate_declared(instance)

    def test_unknown_check_kind_rejects(self) -> None:
        instance = copy.deepcopy(self.committed)
        instance["completeness"]["required_answers"] = [_answer(check="boolean")]
        with self.assertRaises(Exception):
            self.schemas.validate_declared(instance)


class PackageValidationEqualsInDomain(unittest.TestCase):
    """A `check: "value"` answer's `equals` must be a value the fact type's
    own declared domain admits (ADR-0055 Decision 1's own-domain guard).

    The package is the current core cut down to the attachment and the
    bundles declaring its answers: the guard reads only those, and
    validating the whole core takes tens of seconds (every live run does).
    """

    def setUp(self) -> None:
        self.schemas = DerivationSchemas()
        corpus, _ = load_corpus(core_v1.CONTENT)
        self.corpus = dict(corpus)
        self.attachment = core_v1.load_content(ATTACHMENT)
        completeness = self.attachment["completeness"]
        answers = {a["fact_type"]["id"] for a in completeness["required_answers"]}
        for branch in completeness.get("branch_requirements", []):
            answers |= {a["fact_type"]["id"] for a in branch.get("adds_required", [])}
        package = core_v1.package()
        bundles = [
            member for member in package["members"]
            if self.corpus[(member["id"], member["version"])].get("schema") == "bundle.v1"
            and answers & {ft["id"] for ft in self.corpus[(member["id"], member["version"])]["fact_types"]}
        ]
        pin = {"id": self.attachment["id"], "version": self.attachment["version"]}
        attachment_member, = (m for m in package["members"] if m["id"] == pin["id"])
        self.package = {**package, "members": [attachment_member, *bundles], "entrypoints": [pin]}

    def _codes(self, corpus: dict[tuple[str, str], dict[str, Any]]) -> set[str]:
        return {issue.code for issue in validate_package(self.package, corpus, self.schemas).issues}

    def test_committed_answers_are_in_their_domains(self) -> None:
        codes = self._codes(self.corpus)
        self.assertFalse({code for code in codes if code.startswith("ATTACHMENT_ANSWER_")}, codes)

    def test_equals_not_in_domain_rejected(self) -> None:
        corpus = dict(self.corpus)
        attachment = copy.deepcopy(self.attachment)
        value_answer = next(a for a in attachment["completeness"]["required_answers"] if a["check"] == "value")
        value_answer["equals"] = "maybe"
        corpus[(attachment["id"], attachment["version"])] = attachment
        self.assertIn("ATTACHMENT_ANSWER_EQUALS_NOT_IN_DOMAIN", self._codes(corpus))


if __name__ == "__main__":
    unittest.main()
