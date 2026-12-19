"""Track 3 bounded 2025 covered-W migration acceptance (ADR-0066 Decision 8).

Generic machinery does not know that these families must declare C1-C4.
This module is the migration-owned completeness check: both whole families
must carry the four constraints and their identity-exclusivity declaration,
and each one-at-a-time removal mutant must fail with exactly one missing
declaration. Package closure over declarations that are present remains
Track 2's generic vocabulary.
"""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    check_validation_graph,
    compile_validation_graph,
    package_instance_checksum,
    validate_package,
)
from tests import core_v1

REPO = Path(__file__).resolve().parent.parent
CONTENT = REPO / "packages" / "content" / "tax" / "2025"

ST = "tax.us.2025.f1099b.covered-w-st"
LT = "tax.us.2025.f1099b.covered-w-lt"
REQUIRED_FAMILIES = (ST, LT)
REQUIRED_CONSTRAINT_IDS = (
    "tax.us.2025.constraint.f8949.box-1g-flag-without-amount",
    "tax.us.2025.constraint.f8949.box-1g-amount-without-flag",
    "tax.us.2025.constraint.f8949.code-w-on-gain",
    "tax.us.2025.constraint.f8949.adjustment-exceeds-loss",
)
REQUIRED_EXCLUSIVITY = {
    ST: "tax.us.2025.f1099b.covered-st",
    LT: "tax.us.2025.f1099b.covered-lt",
}
IDENTITY_COMPONENTS = ("broker", "statement", "transaction", "tax-year")
CONSUMER_CLASSES = (
    "tax.us.2025.rule.f1099b-covered-w-st-proceeds-subtotal",
    "tax.us.2025.rule.f1099b-covered-w-st-basis-subtotal",
    "tax.us.2025.rule.f1099b-covered-w-st-adjustment-subtotal",
    "tax.us.2025.rule.f1099b-covered-w-lt-proceeds-subtotal",
    "tax.us.2025.rule.f1099b-covered-w-lt-basis-subtotal",
    "tax.us.2025.rule.f1099b-covered-w-lt-adjustment-subtotal",
    "tax.us.2025.rule.schedule-d-line1b",
    "tax.us.2025.rule.schedule-d-line8b",
    "tax.us.2025.rule.attachment.f8949",
    "tax.us.2025.rule.attachment.schedule-d",
)


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((CONTENT / name).read_text())
    return loaded


def _family_docs() -> dict[str, dict[str, Any]]:
    return {
        ST: _load("family.f1099b-covered-w-st.v2.json"),
        LT: _load("family.f1099b-covered-w-lt.v2.json"),
    }


def missing_declarations(family_docs: dict[str, dict[str, Any]]) -> list[str]:
    missing: list[str] = []
    for family_id in REQUIRED_FAMILIES:
        family = family_docs.get(family_id)
        if family is None:
            missing.append(f"family {family_id} absent")
            continue
        constraints = {item["id"] for item in family.get("member_constraints") or []}
        for constraint_id in REQUIRED_CONSTRAINT_IDS:
            if constraint_id not in constraints:
                missing.append(f"{family_id} missing constraint {constraint_id}")
        counterparts = {
            rule["incompatible_family"]["id"]
            for rule in family.get("identity_exclusivity") or []
        }
        expected = REQUIRED_EXCLUSIVITY[family_id]
        if expected not in counterparts:
            missing.append(f"{family_id} missing exclusivity vs {expected}")
    return missing


def drop_constraint(
    family_docs: dict[str, dict[str, Any]], family_id: str, constraint_id: str
) -> dict[str, dict[str, Any]]:
    family = dict(family_docs[family_id])
    family["member_constraints"] = [
        item for item in family["member_constraints"] if item["id"] != constraint_id
    ]
    return dict(family_docs, **{family_id: family})


def drop_exclusivity(
    family_docs: dict[str, dict[str, Any]], family_id: str
) -> dict[str, dict[str, Any]]:
    family = dict(family_docs[family_id])
    family["identity_exclusivity"] = []
    return dict(family_docs, **{family_id: family})


def _content_corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        data = json.loads(path.read_text())
        if {"id", "version", "schema"} <= data.keys() and not (
            "citizens" in data and "packages" in data
        ):
            corpus[(data["id"], str(data["version"]))] = data
    return corpus


class MigrationDeclarations(unittest.TestCase):
    def test_complete_selected_content(self) -> None:
        self.assertEqual(missing_declarations(_family_docs()), [])

    def test_ten_one_at_a_time_mutants(self) -> None:
        family_docs = _family_docs()
        observed: list[str] = []
        for family_id in REQUIRED_FAMILIES:
            for constraint_id in REQUIRED_CONSTRAINT_IDS:
                expected = f"{family_id} missing constraint {constraint_id}"
                missing = missing_declarations(
                    drop_constraint(family_docs, family_id, constraint_id)
                )
                self.assertEqual(missing, [expected], missing)
                observed.append(expected)
            expected = (
                f"{family_id} missing exclusivity vs {REQUIRED_EXCLUSIVITY[family_id]}"
            )
            missing = missing_declarations(drop_exclusivity(family_docs, family_id))
            self.assertEqual(missing, [expected], missing)
            observed.append(expected)
        self.assertEqual(len(observed), 10)

    def test_whole_families_carry_c1_c4_and_exclusivity_shape(self) -> None:
        for family_id, family in _family_docs().items():
            self.assertEqual(family["schema"], "source-family.v1")
            self.assertEqual(family["version"], "v2")
            codes = [item["block_code"] for item in family["member_constraints"]]
            self.assertEqual(
                codes,
                [
                    "BOX_1G_FLAG_WITHOUT_AMOUNT",
                    "BOX_1G_AMOUNT_WITHOUT_FLAG",
                    "CODE_W_ON_GAIN",
                    "ADJUSTMENT_EXCEEDS_LOSS",
                ],
            )
            exclusivity = family["identity_exclusivity"]
            self.assertEqual(len(exclusivity), 1)
            rule = exclusivity[0]
            self.assertEqual(rule["id"], "tax.us.2025.block.covered-w.identity-key-collision")
            self.assertEqual(
                rule["incompatible_family"],
                {"id": REQUIRED_EXCLUSIVITY[family_id], "version": "v1"},
            )
            self.assertEqual(
                [component["fact_id_bound_key"] for component in rule["components"]],
                list(IDENTITY_COMPONENTS),
            )


class PackagePublication(unittest.TestCase):
    @pytest.mark.live  # Validates the whole current package and checks its compiled member-validation graph.
    def test_current_package_validates_and_compiled_graph(self) -> None:
        pkg = core_v1.load_content(core_v1.PACKAGE.name)
        self.assertEqual(pkg["schema"], "artifact-package.v1")
        self.assertEqual(pkg["version"], core_v1.PACKAGE_VERSION)
        self.assertEqual(pkg["package_checksum"], package_instance_checksum(pkg))
        corpus = _content_corpus()
        result = validate_package(
            pkg,
            {(m["id"], m["version"]): corpus[(m["id"], m["version"])] for m in pkg["members"]},
            DerivationSchemas(),
        )
        self.assertTrue(result.ok, result.issues)
        producers = [
            member
            for member in result.resolved_members
            if str(member.get("id", "")).endswith(".member-validation.synthesized")
        ]
        # The current core synthesizes a producer for every constrained sale family;
        # the two covered-W families are among them.
        self.assertLessEqual(
            {f"{LT}.member-validation.synthesized", f"{ST}.member-validation.synthesized"},
            {producer["id"] for producer in producers},
        )
        by_id = {member["id"]: member for member in result.resolved_members}
        # Schedule D lines 1b and 8b read exactly their covered-W family's validation;
        # Form 8949 and Schedule D read both (beside the other sale families). The
        # covered-W subtotal rules no longer carry the edge on the current core: they
        # sum per-transaction amounts that the admission rules derive.
        expected_edges = {
            "tax.us.2025.rule.schedule-d-line1b": [f"{ST}.member-validation"],
            "tax.us.2025.rule.schedule-d-line8b": [f"{LT}.member-validation"],
        }
        for consumer_id, symbols in expected_edges.items():
            requires = [
                req
                for req in by_id[consumer_id].get("requires", [])
                if str(req).endswith(".member-validation")
            ]
            self.assertEqual(requires, symbols, consumer_id)
        for consumer_id in ("tax.us.2025.rule.attachment.f8949", "tax.us.2025.rule.attachment.schedule-d"):
            self.assertLessEqual(
                {f"{LT}.member-validation", f"{ST}.member-validation"},
                set(by_id[consumer_id].get("requires", [])),
                consumer_id,
            )

    @pytest.mark.live  # Compiles the whole current package validation graph and checks its mutants.
    def test_consumer_class_accounting_and_compiled_edge_mutants(self) -> None:
        pkg = core_v1.load_content(core_v1.PACKAGE.name)
        corpus = _content_corpus()
        members = {
            (member["id"], member["version"]): corpus[(member["id"], member["version"])]
            for member in pkg["members"]
        }
        families_by_id = {
            citizen["id"]: citizen
            for citizen in members.values()
            if citizen["schema"] in {"source-family.v1", "source-family.v1"}
        }
        families_by_subtotal = {
            family["authorizes_subtotal"]: family["id"]
            for family in families_by_id.values()
        }
        compiled = compile_validation_graph(
            list(members.values()), families_by_id, families_by_subtotal, DerivationSchemas()
        )
        # This compiles without the derived-subtotal families validate_package adds, so
        # it reports accounting it cannot reach; each mutant must add its own issue.
        baseline = {
            (issue.code, issue.member_id)
            for issue in check_validation_graph(
                compiled, families_by_id, families_by_subtotal, pkg["id"]
            )
        }
        self.assertTrue(
            validate_package(pkg, members, DerivationSchemas()).ok
        )
        self.assertNotIn(
            ("SYNTHESIZED_PREREQUISITE_OMITTED", "tax.us.2025.rule.schedule-d-line1b"), baseline
        )
        self.assertFalse(
            {code for code, _ in baseline}
            & {"VALIDATION_PRODUCER_AMBIGUOUS", "VALIDATION_PRODUCER_MISSING"}
        )

        # Remove one compiled consumer edge.
        omitted = copy.deepcopy(compiled)
        target = next(item for item in omitted if item["id"] == "tax.us.2025.rule.schedule-d-line1b")
        target["requires"] = [
            req for req in target["requires"] if req != f"{ST}.member-validation"
        ]
        omitted_issues = check_validation_graph(
            omitted, families_by_id, families_by_subtotal, pkg["id"]
        )
        self.assertTrue(
            any(
                issue.code == "SYNTHESIZED_PREREQUISITE_OMITTED"
                and issue.member_id == "tax.us.2025.rule.schedule-d-line1b"
                for issue in omitted_issues
            ),
            omitted_issues,
        )

        # Duplicate a validation producer.
        ambiguous = copy.deepcopy(compiled)
        producer = next(
            item for item in ambiguous if item["id"] == f"{ST}.member-validation.synthesized"
        )
        duplicate = dict(producer)
        duplicate["id"] = f"{ST}.member-validation.duplicate"
        ambiguous.append(duplicate)
        ambiguous_issues = check_validation_graph(
            ambiguous, families_by_id, families_by_subtotal, pkg["id"]
        )
        self.assertTrue(
            any(issue.code == "VALIDATION_PRODUCER_AMBIGUOUS" for issue in ambiguous_issues),
            ambiguous_issues,
        )

        # Remove the synthesized producer.
        removed = [
            item
            for item in compiled
            if item["id"] != f"{ST}.member-validation.synthesized"
        ]
        removed_issues = check_validation_graph(
            removed, families_by_id, families_by_subtotal, pkg["id"]
        )
        self.assertTrue(
            any(issue.code == "VALIDATION_PRODUCER_MISSING" for issue in removed_issues),
            removed_issues,
        )

        # Mutate accounts_for on one consumer per class.
        def member(member_id: str) -> dict[str, Any]:
            return members[(member_id, core_v1.member_version(member_id))]

        subtotal = copy.deepcopy(member("tax.us.2025.rule.f1099b-covered-w-st-proceeds-subtotal"))
        line = copy.deepcopy(member("tax.us.2025.rule.schedule-d-line1b"))
        attachment = copy.deepcopy(member("tax.us.2025.rule.attachment.f8949"))

        for consumer in (subtotal, line, attachment):
            mutated = copy.deepcopy(consumer)
            mutated["accounts_for"] = []
            mutated_members = dict(members)
            mutated_members[(mutated["id"], mutated["version"])] = mutated
            result = validate_package(pkg, mutated_members, DerivationSchemas())
            self.assertFalse(result.ok)
            self.assertTrue(
                any(
                    issue.code == "FAMILY_ACCOUNTING_NOT_DECLARED"
                    and issue.member_id == mutated["id"]
                    for issue in result.issues
                ),
                result.issues,
            )

        extra = copy.deepcopy(line)
        extra["accounts_for"] = list(extra["accounts_for"]) + [
            {
                "relationship": "composes_line",
                "family": {"id": ST, "version": "v2"},
            }
        ]
        extra_members = dict(members)
        extra_members[(extra["id"], extra["version"])] = extra
        extra_result = validate_package(pkg, extra_members, DerivationSchemas())
        self.assertTrue(
            any(
                issue.code == "FAMILY_ACCOUNTING_UNREACHED" and issue.member_id == extra["id"]
                for issue in extra_result.issues
            ),
            extra_result.issues,
        )

        wrong = copy.deepcopy(line)
        wrong["accounts_for"] = [
            {
                "relationship": entry["relationship"],
                "family": {"id": entry["family"]["id"], "version": "v1"},
            }
            for entry in wrong["accounts_for"]
        ]
        wrong_members = dict(members)
        wrong_members[(wrong["id"], wrong["version"])] = wrong
        wrong_result = validate_package(pkg, wrong_members, DerivationSchemas())
        self.assertTrue(
            any(
                issue.code in {"FAMILY_ACCOUNTING_NOT_DECLARED", "FAMILY_ACCOUNTING_UNREACHED"}
                and issue.member_id == wrong["id"]
                for issue in wrong_result.issues
            ),
            wrong_result.issues,
        )


class DomainCodeInventory(unittest.TestCase):
    def test_deleted_symbols_absent_from_assigned_engine(self) -> None:
        banned = (
            "_F8949_ROW_GUARD_BOXES",
            "_LINE_GUARD_BOX_KEYS",
            "_f8949_row_guard_violations",
            "_COVERED_W_IDENTITY_COLLISION_BOX_TYPES",
            "_COVERED_W_IDENTITY_COLLISION_PAIRS",
            "_COVERED_W_IDENTITY_KEY_NAMES",
            "find_covered_w_identity_key_collisions",
            "GUARD_NONLOSS_ADJUSTMENT",
            "GUARD_ADJUSTMENT_EXCEEDS_LOSS",
            "GUARD_FLAG_WITHOUT_AMOUNT",
            "GUARD_AMOUNT_WITHOUT_FLAG",
            "GUARD_IDENTITY_KEY_COLLISION",
        )
        for rel in (
            "packages/derivation/runner.py",
            "packages/derivation/package_validation.py",
            "packages/derivation/marshal.py",
        ):
            text = (REPO / rel).read_text()
            for symbol in banned:
                self.assertNotIn(symbol, text, rel)
        marshal = (REPO / "packages/derivation/marshal.py").read_text()
        self.assertNotIn("Form 8949 row guards", marshal)
        self.assertIn("LINE_1A_8A_PINS_COVERED_W", (REPO / "packages/derivation/validation/passes_members.py").read_text())


class TaxRegistryMixedFamilyVersions(unittest.TestCase):
    """The shared tax_registry()/load_source_families() boundary must accept
    a mix of source-family.v1 and source-family.v2 declarations: it globs
    every family.*.json under the 2025 content directory, and this
    migration's eight new families are the first source-family.v2 citizens
    to live there.
    """

    def test_tax_registry_loads_with_mixed_v1_and_v2_families(self) -> None:
        from packages.tax.loader import load_source_families, tax_registry

        reg = tax_registry()
        families = load_source_families(reg)
        for family_id in REQUIRED_FAMILIES:
            self.assertEqual(families[family_id]["version"], "v2")
        self.assertTrue(
            any(f["version"] == "v1" for f in families.values()),
            "expected at least one pre-existing v1 family to remain loadable",
        )
