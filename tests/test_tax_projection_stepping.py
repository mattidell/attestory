"""Tests for safe incremental projection stepping in ``packages.tax._projection``.

Compares ``advance_projection`` against a cold ``findings.project`` across
three required cases:

1. An unchanged companion registry (steps incrementally without a cold fold).
2. A ``package-adoption`` act that changes ``companion_registry_in_force``
   (falls back to a cold fold and matches full replay).
3. A refused act (raises the exact same kernel error as full replay).

Also verifies call-scoped ``projection_scope`` miss behavior and representative
operation projection counts via ``findings.observing_projections``.
"""
from __future__ import annotations

import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.kernel import findings
from packages.kernel.act_log import ActLog
from packages.kernel.facts import FactModelError
from packages.kernel.findings import FindingModelError, observing_projections, project
from packages.tax._projection import advance_projection, project_or_reuse, projection_scope
from packages.tax.f1098_statement_review import (
    answer_f1098_statement_review_question,
    prepare_f1098_statement_review,
)
from packages.tax.loader import load_mortgage_borrowing_bundle, tax_registry
from packages.tax.mortgage_borrowing_recording import introduce_mortgage_borrowing_reference_durably
from packages.tax.mortgage_borrowing_review import (
    prepare_mortgage_borrowing_review,
    record_mortgage_borrowing_review_answer,
)
from tests.helpers.mortgage_seed import append_minimal_f1098_seed

USER = "demo.actor.stepping"
KEYS_A = {"payer": "demo.f1098.lender.a", "statement": "demo.f1098.stmt.a", "tax-year": "2025"}


def _entity_act(index: int, entity_id: str, label: str) -> dict[str, Any]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.step.entity.{index}.{entity_id}",
        "kind": "entity-introduced",
        "actor": USER,
        "at": "2026-10-27T12:00:00Z",
        "committed_against": index,
        "payload": {
            "entity": {
                "schema": "entity.v1",
                "id": entity_id,
                "kind": "tax.us.mortgage-borrowing-reference",
                "label": label,
            },
        },
    }


def _package_adoption_act(index: int, package_id: str, version: str, revision: int) -> dict[str, Any]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.step.pkg.{index}",
        "kind": "package-adoption",
        "actor": USER,
        "at": "2026-10-27T12:01:00Z",
        "committed_against": index,
        "payload": {
            "package": {"id": package_id, "version": version},
            "revision": revision,
        },
    }


def _count_projections(fn: Any) -> tuple[Any, int]:
    count = 0

    def _obs(_acts: Any, _registry: Any, _state: Any) -> None:
        nonlocal count
        count += 1

    with observing_projections(_obs):
        return fn(), count


class TaxProjectionSteppingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = tax_registry()

    def test_unchanged_registry_steps_without_cold_project_and_matches_replay(self) -> None:
        base_acts = (_entity_act(0, "demo.borrowing.1", "First loan"),)
        base_state = project(base_acts, self.registry)
        target_acts = (*base_acts, _entity_act(1, "demo.borrowing.2", "Second loan"))

        stepped, cold_count = _count_projections(
            lambda: advance_projection(base_acts, base_state, target_acts, self.registry)
        )
        cold = project(target_acts, self.registry)

        self.assertEqual(cold_count, 0)
        self.assertEqual(stepped, cold)

    def test_package_adoption_changing_companion_registry_projects_cold(self) -> None:
        reg = copy.copy(self.registry)
        reg.package_companion_declarations = {
            ("demo.pkg.companion", "v2"): {
                "presence_pairs": {
                    "tax.us.2025.f1098.paid-the-interest": "tax.us.2025.f1098.owes-the-loan",
                },
                "value_domains": {},
            },
        }
        base_acts = (_entity_act(0, "demo.borrowing.1", "First loan"),)
        base_state = project(base_acts, reg)
        target_acts = (
            *base_acts,
            _package_adoption_act(1, "demo.pkg.companion", "v2", revision=1),
        )

        stepped, cold_count = _count_projections(
            lambda: advance_projection(base_acts, base_state, target_acts, reg)
        )
        cold = project(target_acts, reg)

        self.assertEqual(cold_count, 1)
        self.assertEqual(stepped, cold)

        # Retroactive check: a subordinate assertion already present in base_acts
        # (valid under global maps) becomes inadmissible once a later package
        # adoption installs a companion-presence pair for it. Naive stepping
        # would miss the retroactive violation; advance_projection projects cold
        # and raises the exact same FindingModelError as findings.project.
        with TemporaryDirectory(prefix="tax-pkg-retro-") as tmp:
            log = ActLog(Path(tmp) / "workspace", reg)
            append_minimal_f1098_seed(log)
            rev = log.read().revision
            from packages.tax.f1098_statement_recording import answer_f1098_statement_answer_durably

            answer_f1098_statement_answer_durably(
                log, reg, statement_keys=KEYS_A, question="paid-the-interest", answer="yes",
                submission_id="demo.retro.sub", evidence_id="demo.retro.ev",
                actor=USER, at="2026-10-27T12:00:00Z", expected_revision=rev,
            )
            before_pkg_acts = log.read().acts
            before_pkg_state = project(before_pkg_acts, reg)
            with_pkg_acts = (
                *before_pkg_acts,
                _package_adoption_act(len(before_pkg_acts), "demo.pkg.companion", "v2", revision=1),
            )
            with self.assertRaises(FindingModelError) as cold_retro:
                project(with_pkg_acts, reg)
            with self.assertRaises(FindingModelError) as stepped_retro:
                advance_projection(before_pkg_acts, before_pkg_state, with_pkg_acts, reg)
            self.assertEqual(str(stepped_retro.exception), str(cold_retro.exception))

    def test_refused_act_raises_same_error_as_cold_replay(self) -> None:
        base_acts = (_entity_act(0, "demo.borrowing.dup", "First loan"),)
        base_state = project(base_acts, self.registry)
        duplicate = _entity_act(1, "demo.borrowing.dup", "Duplicate id")
        target_acts = (*base_acts, duplicate)

        with self.assertRaises(FactModelError) as cold_exc:
            project(target_acts, self.registry)
        with self.assertRaises(FactModelError) as stepped_exc:
            advance_projection(base_acts, base_state, target_acts, self.registry)

        self.assertEqual(str(stepped_exc.exception), str(cold_exc.exception))

        bad_retract = {
            "schema": "act.v1",
            "act_id": "demo.step.bad-retract",
            "kind": "finding-retracted",
            "actor": USER,
            "at": "2026-10-27T12:02:00Z",
            "committed_against": 1,
            "payload": {"finding_id": "demo.missing.finding"},
        }
        bad_target = (*base_acts, bad_retract)
        with self.assertRaises(FindingModelError) as cold_finding_exc:
            project(bad_target, self.registry)
        with self.assertRaises(FindingModelError) as stepped_finding_exc:
            advance_projection(base_acts, base_state, bad_target, self.registry)
        self.assertEqual(str(stepped_finding_exc.exception), str(cold_finding_exc.exception))

    def test_prefix_mismatch_falls_back_to_cold_project(self) -> None:
        base_acts = (_entity_act(0, "demo.borrowing.a", "Loan A"),)
        base_state = project(base_acts, self.registry)
        diverged_acts = (_entity_act(0, "demo.borrowing.b", "Loan B"),)

        stepped, cold_count = _count_projections(
            lambda: advance_projection(base_acts, base_state, diverged_acts, self.registry)
        )
        self.assertEqual(cold_count, 1)
        self.assertEqual(stepped, project(diverged_acts, self.registry))

    def test_projection_scope_misses_on_changed_input_and_clears_on_exit(self) -> None:
        acts_a = (_entity_act(0, "demo.borrowing.a", "Loan A"),)
        acts_b = (*acts_a, _entity_act(1, "demo.borrowing.b", "Loan B"))
        state_a = project(acts_a, self.registry)
        other_registry = tax_registry()

        with projection_scope(acts_a, state_a, self.registry):
            reused, hit_count = _count_projections(lambda: project_or_reuse(acts_a, self.registry))
            self.assertEqual(hit_count, 0)
            self.assertIs(reused, state_a)

            changed, miss_acts = _count_projections(lambda: project_or_reuse(acts_b, self.registry))
            self.assertEqual(miss_acts, 1)
            self.assertEqual(changed, project(acts_b, self.registry))

            diff_reg, miss_reg = _count_projections(lambda: project_or_reuse(acts_a, other_registry))
            self.assertEqual(miss_reg, 1)
            self.assertEqual(diff_reg, project(acts_a, other_registry))

        after_exit, exit_count = _count_projections(lambda: project_or_reuse(acts_a, self.registry))
        self.assertEqual(exit_count, 1)
        self.assertEqual(after_exit, state_a)

        with self.assertRaises(RuntimeError):
            with projection_scope(acts_a, state_a, self.registry):
                raise RuntimeError("boom")
        after_err, err_count = _count_projections(lambda: project_or_reuse(acts_a, self.registry))
        self.assertEqual(err_count, 1)
        self.assertEqual(after_err, state_a)

    def test_review_save_operations_project_once_each(self) -> None:
        with TemporaryDirectory(prefix="tax-proj-count-") as tmp:
            log = ActLog(Path(tmp) / "workspace", self.registry)
            append_minimal_f1098_seed(log, second_interest=5000)
            load_mortgage_borrowing_bundle(self.registry)

            f1098_review = prepare_f1098_statement_review(
                log, self.registry, review_id="demo.rev.f1098", shown_at="2026-10-27T12:00:00Z",
                statement_keys=KEYS_A,
            )
            f1098_saved, f1098_count = _count_projections(
                lambda: answer_f1098_statement_review_question(
                    log, self.registry, f1098_review,
                    question="paid-the-interest", answer="yes",
                    submission_id="demo.sub.f1098.1", evidence_id="demo.ev.f1098.1",
                    actor=USER, at="2026-10-27T12:01:00Z",
                )
            )
            self.assertEqual(f1098_count, 1)
            self.assertEqual(f1098_saved["state"], findings.project(log.read().acts, self.registry))

            introduce_mortgage_borrowing_reference_durably(
                log, self.registry, reference_id="demo.borrowing.ref1",
                description="Primary mortgage", actor=USER, at="2026-10-27T12:02:00Z",
            )
            mortgage_review = prepare_mortgage_borrowing_review(
                log, self.registry, review_id="demo.rev.mortgage", shown_at="2026-10-27T12:03:00Z",
            )
            mortgage_saved, mortgage_count = _count_projections(
                lambda: record_mortgage_borrowing_review_answer(
                    log, self.registry, mortgage_review,
                    claim="continuing-borrowing", borrowing_ref="demo.borrowing.ref1",
                    value="yes", submission_id="demo.sub.mortgage.1", evidence_id="demo.ev.mortgage.1",
                    actor=USER, at="2026-10-27T12:04:00Z",
                )
            )
            self.assertEqual(mortgage_count, 1)
            self.assertEqual(mortgage_saved["state"], findings.project(log.read().acts, self.registry))
