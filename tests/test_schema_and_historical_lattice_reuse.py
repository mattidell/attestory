"""Regressions for fact-type schema-check reuse and historical-lattice reuse."""

from __future__ import annotations

import gc
import tempfile
import threading
import unittest
import weakref
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

from packages.kernel import facts, json_schema
from packages.kernel.currency import CurrencyView, compute_currency
from packages.kernel.facts import FactModelError, apply_bundle_adoption, initial_state
from packages.kernel.findings import apply_act, fold_session, project
from packages.kernel.schema_registry import (
    SchemaRegistry,
    SchemaValidationError,
    observing_declared_checks,
)
from tests.support import (
    act,
    demo_bundle,
    demo_entity,
    demo_evidence,
    demo_fact_type_payment,
    demo_fact_type_rate_choice,
    demo_finding,
    demo_payment_fact_id,
    registry_with_demo_kinds,
)

_SCHEMA_A: dict[str, Any] = {"type": "number", "$comment": "track2-schema-a"}
_SCHEMA_B: dict[str, Any] = {"type": "string", "$comment": "track2-schema-b"}
_SCHEMA_INVALID: dict[str, Any] = {
    "type": "not-a-json-schema-type",
    "$comment": "track2-invalid",
}
_CURRENCY_FIELDS = (
    "current_finding_ids",
    "displaced_finding_ids",
    "current_evidence_ids",
    "displaced_evidence_ids",
    "reasons",
)


def _bundle(fact_type: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "bundle.v1", "version": "v1",
        "id": "demo.track2.bundle",
        "label": "Track 2",
        "fact_types": [fact_type],
    }


class SchemaAndHistoricalLatticeReuse(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.registry = registry_with_demo_kinds(Path(self.tmp.name))

    def _adopt(
        self, state: facts.KernelState, fact_type: dict[str, Any]
    ) -> facts.KernelState:
        return apply_bundle_adoption(
            state, {"bundle": _bundle(fact_type)}, self.registry
        )

    def test_a_tuple_twin_of_a_cached_valid_schema_is_still_refused(self) -> None:
        # json.dumps writes a tuple like a list, but a tuple is not JSON. A
        # cached success for the list form must not admit the tuple: bundle
        # admission refuses it before the value-schema check is reached.
        listed = demo_fact_type_payment()
        listed["value_schema"] = {
            "type": "object",
            "required": ["amount"],
            "$comment": "track2-tuple-twin",
        }
        twin = demo_fact_type_rate_choice()
        twin["id"] = "demo.tuple-form"
        twin["value_schema"] = {
            "type": "object",
            "required": ("amount",),
            "$comment": "track2-tuple-twin",
        }
        state = self._adopt(initial_state(), listed)
        for _ in range(2):
            with self.assertRaisesRegex(
                SchemaValidationError, "fact_types/0/value_schema/required: .* is not a JSON value"
            ):
                self._adopt(state, twin)

    def test_collected_state_releases_its_history(self) -> None:
        class DemoKey(str):
            pass

        state = initial_state()
        lattice = facts.facts_of(state, include_displaced=True)
        key = DemoKey("demo.stale")
        ref = weakref.ref(key)
        lattice[key] = facts.Fact(key, "demo.stale", "elective", (), ())
        del lattice, key
        self.assertIsNotNone(ref())
        del state
        gc.collect()
        self.assertIsNone(ref())
        fresh = initial_state()
        self.assertEqual(
            facts.facts_of(fresh, include_displaced=True),
            facts._project_fact_lattice(fresh, include_displaced=True),
        )

    def test_populated_history_is_excluded_from_state_value_and_copies(self) -> None:
        declaration = demo_fact_type_rate_choice()
        state = self._adopt(initial_state(), declaration)
        state = replace(state, adopted_migrations=({"id": "demo.migration", "rows": []},))
        value = state.__getstate__()
        display = repr(state)
        self.assertEqual(
            tuple(field.name for field in fields(state)),
            ("fact_types", "entities", "retired_fact_type_ids", "retired_by", "adopted_migrations"),
        )

        historical = facts.facts_of(state, include_displaced=True)
        expected = dict(historical)
        self.assertTrue(expected)
        historical["demo.history-marker"] = facts.Fact(
            "demo.history-marker", "demo.history-marker", "elective", (), ()
        )
        self.assertEqual(state.__getstate__(), value)
        self.assertEqual(repr(state), display)

        shallow, deep, replaced = copy(state), deepcopy(state), replace(state)
        readopted = self._adopt(state, declaration)
        for copied in (shallow, deep, replaced, readopted):
            self.assertIsNot(copied, state)
            self.assertIsNone(copied._historical)
            self.assertEqual(copied, state)
            self.assertEqual(repr(copied), display)
            self.assertEqual(copied.__getstate__(), value)
            self.assertIs(copied.fact_types, state.fact_types)
            self.assertIs(copied.entities, state.entities)
            rebuilt = facts.facts_of(copied, include_displaced=True)
            self.assertIsNot(rebuilt, historical)
            self.assertEqual(rebuilt, expected)
        self.assertIs(shallow.adopted_migrations, state.adopted_migrations)
        self.assertIsNot(deep.adopted_migrations[0]["rows"], state.adopted_migrations[0]["rows"])
        self.assertIs(facts.facts_of(state, include_displaced=True), historical)
        self.assertIn("demo.history-marker", historical)
        successor = facts.apply_act(
            state, act(0, "entity-introduced", {"entity": demo_entity("demo-copy", "Demo")}),
            self.registry,
        )
        self.assertIsNone(successor._historical)
        self.assertEqual(facts.facts_of(successor, include_displaced=True), expected)

    def test_concurrent_first_reads_publish_one_dictionary(self) -> None:
        state = self._adopt(initial_state(), demo_fact_type_rate_choice())
        both_built = threading.Barrier(2)

        class Overlap(facts.LatticeObserver):
            def on_full_build(
                self, fact_state: facts.KernelState, *, include_displaced: bool
            ) -> None:
                assert fact_state is state and include_displaced
                both_built.wait(timeout=5)

        def read() -> dict[str, facts.Fact]:
            with facts.observing_lattices(Overlap()):
                return facts.facts_of(state, include_displaced=True)

        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(read)
            second = workers.submit(read)
            historical = first.result()
            self.assertIs(historical, second.result())
        self.assertIs(historical, facts.facts_of(state, include_displaced=True))
        self.assertEqual(historical, facts._project_fact_lattice(state, include_displaced=True))

    def test_invalid_value_schema_is_refused_on_every_fold(self) -> None:
        checks = 0

        def counted() -> None:
            nonlocal checks
            checks += 1

        with json_schema.observing_schema_checks(counted):
            for fact_id in ("demo.bad-one", "demo.bad-two"):
                fact_type = demo_fact_type_payment()
                fact_type["id"] = fact_id
                fact_type["value_schema"] = dict(_SCHEMA_INVALID)
                with self.assertRaises(FactModelError) as caught:
                    self._adopt(initial_state(), fact_type)
                self.assertIn(fact_id, str(caught.exception))
                self.assertIn("not valid JSON Schema", str(caught.exception))
        self.assertEqual(checks, 2)

    def test_changed_schema_is_checked_once_per_document_and_other_checks_still_run(
        self,
    ) -> None:
        checks = 0
        declared = 0

        def counted_check() -> None:
            nonlocal checks
            checks += 1

        def counted_declared() -> None:
            nonlocal declared
            declared += 1

        payment = demo_fact_type_payment()
        payment["value_schema"] = dict(_SCHEMA_A)
        rate = demo_fact_type_rate_choice()
        rate["value_schema"] = dict(_SCHEMA_A)
        revised_payment = demo_fact_type_payment()
        revised_payment["value_schema"] = dict(_SCHEMA_B)
        duplicate = demo_fact_type_payment()
        duplicate["id"] = "demo.duplicate-keys"
        duplicate["value_schema"] = dict(_SCHEMA_A)
        duplicate["identity_keys"] = [
            {"name": "period", "kind": "literal", "values": ["2025"]},
            {"name": "period", "kind": "literal", "values": ["2026"]},
        ]

        with (
            json_schema.observing_schema_checks(counted_check),
            observing_declared_checks(self.registry, counted_declared),
        ):
            state = self._adopt(initial_state(), payment)
            self.assertEqual(checks, 1)
            state = self._adopt(state, rate)
            self.assertEqual(checks, 1)
            state = self._adopt(state, revised_payment)
            self.assertEqual(checks, 2)
            self.assertEqual(
                state.fact_types["demo.counterparty-payment"]["value_schema"],
                _SCHEMA_B,
            )
            state = self._adopt(state, rate)
            self.assertEqual(checks, 2)
            with self.assertRaisesRegex(FactModelError, "duplicate identity key"):
                self._adopt(state, duplicate)
        self.assertEqual(declared, 10)

    def test_declared_checks_follow_package_companion_registry(self) -> None:
        package_key = ("demo.companion-package", "v1")
        self.registry.package_companion_declarations[package_key] = {
            "presence_pairs": {"demo.counterparty-payment": "demo.rate-choice"},
        }
        acts = (
            act(0, "package-adoption", {
                "package": {"id": package_key[0], "version": package_key[1]},
                "revision": 0,
            }),
            act(1, "bundle-adoption", {"bundle": demo_bundle()}),
        )
        unrelated = SchemaRegistry(Path(self.tmp.name))
        checks = 0

        def counted() -> None:
            nonlocal checks
            checks += 1

        with observing_declared_checks(self.registry, counted):
            project(acts, unrelated)
            self.assertEqual(checks, 0)
            state = project(acts, self.registry)
            self.assertEqual(checks, 3)
        self.assertEqual(
            set(state.fact_state.fact_types), {"demo.counterparty-payment", "demo.rate-choice"}
        )

    def test_new_fact_state_rebuilds_the_historical_lattice_and_matches_currency(
        self,
    ) -> None:
        before = project(
            (
                act(0, "bundle-adoption", {"bundle": demo_bundle()}),
                act(1, "entity-introduced", {"entity": demo_entity("demo-corp-a", "Corp A")}),
                act(2, "evidence-submitted", {"evidence": demo_evidence()}),
                act(3, "assertion", {"finding": demo_finding("finding-keyed")}),
            ),
            self.registry,
        )
        after = apply_act(
            before,
            act(
                4,
                "entity-superseded",
                {
                    "entity_id": "demo-corp-a",
                    "replacement": demo_entity("demo-corp-a2", "Corp A (corrected)"),
                },
            ),
            self.registry,
        )
        self.assertIsNot(before.fact_state, after.fact_state)

        built: list[facts.KernelState] = []

        class HistoricalBuilds(facts.LatticeObserver):
            def on_full_build(
                self, state: facts.KernelState, *, include_displaced: bool
            ) -> None:
                if include_displaced:
                    built.append(state)

        with facts.observing_lattices(HistoricalBuilds()):
            compute_currency(before)
            compute_currency(before)
            self.assertEqual(len(built), 1)
            self.assertIs(built[0], before.fact_state)
            view = compute_currency(after)
            compute_currency(after)
            self.assertEqual(len(built), 2)
            self.assertIs(built[1], after.fact_state)

        before_lattice = facts.facts_of(before.fact_state, include_displaced=True)
        after_lattice = facts.facts_of(after.fact_state, include_displaced=True)
        successor = demo_payment_fact_id("demo-corp-a2")
        self.assertIsNot(before_lattice, after_lattice)
        self.assertNotIn(successor, before_lattice)
        self.assertIn(successor, after_lattice)
        self.assertEqual(
            after_lattice, facts._project_fact_lattice(after.fact_state, include_displaced=True)
        )

        with facts.observing_lattices(HistoricalBuilds()), fold_session(full_rebuild=True):
            uncached = compute_currency(after)
            independent = facts.facts_of(after.fact_state, include_displaced=True)
        self.assertIsNot(independent, after_lattice)
        self.assertEqual(independent, after_lattice)
        self.assertIs(facts.facts_of(after.fact_state, include_displaced=True), after_lattice)
        self.assertEqual(len(built), 4)
        self.assertIs(built[2], after.fact_state)
        self.assertIs(built[3], after.fact_state)
        self.assertIsInstance(view, CurrencyView)
        for field_name in _CURRENCY_FIELDS:
            self.assertEqual(
                getattr(view, field_name),
                getattr(uncached, field_name),
                field_name,
            )
        self.assertEqual(view.displaced_finding_ids, frozenset({"finding-keyed"}))
        self.assertEqual(view.current_finding_ids, frozenset())
        self.assertEqual(view.reasons["finding-keyed"][0].kind, "individuation")
        self.assertEqual(view.reasons["finding-keyed"][0].by, "demo-corp-a")
        self.assertIn(
            "finding-keyed", compute_currency(before).current_finding_ids
        )


if __name__ == "__main__":
    unittest.main()
