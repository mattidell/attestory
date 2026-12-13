"""Track 11: execute admitted declaration variants over Track 10 sources.

Each rewritten declaration is admitted again and read on the reader slice.
The consumer-first case, where the forward and reference runners disagree,
is compared with the coordinator in
``tests/test_sli_track11_declaration_witness.py``.
"""

from __future__ import annotations

import unittest
from functools import cache
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from tests.helpers.sli_relationship_chain import (
    AVAILABLE,
    AVAILABLE_RULE,
    EXPECTED,
    EXPECTED_RULE,
    FINANCE,
    FINANCE_RESULT,
    FINANCE_RULE,
    MEMBERSHIP_RULE,
    SCHOOL,
    Declaration,
    append_contributed_claim as _append_contributed_claim,
    corrected_school,
    current_source_members as _current_source_members,
    execute_track11 as _execute_track11,
    reseal_documents as _reseal_documents,
    reseal_readiness_documents as _reseal_readiness_documents,
    saved_input_closure as _saved_input_closure,
    saved_source_closure as _saved_source_closure,
    track10_documents,
)
from tests.support import act


@cache
def _requirement_dropped(reverse: bool) -> Declaration:
    """The Track 10 package without the finance requirement, admitted once per order."""
    declaration, acts, _types, _school = track10_documents(equal_pair=True)
    return _reseal_documents(declaration, acts, reverse=reverse)


def _adopt(acts: list[dict[str, Any]], declaration: Declaration) -> None:
    """Point the log's package adoption at this declaration's checksum."""
    for act_row in acts:
        if act_row.get("kind") == "package-adoption":
            act_row["payload"]["package"]["checksum"] = declaration.package["package_checksum"]


@cache
def _readiness_declaration(consumer_first: bool) -> Declaration:
    """The readiness rewrite of the Track 10 package, admitted once per order.

    The declaration does not read the acts; only their adoption checksum
    follows it.
    """
    declaration, acts, _types, _school = track10_documents(equal_pair=True)
    return _reseal_readiness_documents(declaration, acts, consumer_first=consumer_first)


def _prepare_readiness(
    *, corrected: bool, consumer_first: bool,
) -> tuple[Declaration, list[dict[str, Any]]]:
    declaration = _readiness_declaration(consumer_first)
    _base, acts, _types, school = track10_documents(equal_pair=True)
    if corrected:
        correction = corrected_school(school, "track11.readiness")
        _append_contributed_claim(acts, DerivationSchemas().registry, correction,
                                  correction["evidence_ids"][0], correction["contribution_id"])
    _adopt(acts, declaration)
    return declaration, acts


def _rule_rows(saved: dict[str, Any], rule_id: str) -> list[dict[str, Any]]:
    return [row["finding"] for row in saved["publications"]
            if {"role": "computation", "id": rule_id, "version": "v1"} in row["finding"].get("pins", [])]


@pytest.mark.live  # rule-slice case: 5.6-7.5 s per call on CI runners; runs in verify
class Track11CollectionDeclarations(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Admit the shared packages before the timed calls. Each case copies its acts."""
        track10_documents(equal_pair=True)
        for order in (True, False):
            _requirement_dropped(order)
            _readiness_declaration(order)

    def test_removing_requires_preserves_only_actual_results_in_both_orders(self) -> None:
        # Track 10's control uses two finance rows for each of A and B.  Values
        # differ after the shared schooling correction; expected membership is
        # established from current source claims, independently of publications.
        declaration, acts, _types, school = track10_documents(equal_pair=True)
        correction = corrected_school(school, "track11")
        _append_contributed_claim(acts, DerivationSchemas().registry, correction,
                                  correction["evidence_ids"][0], correction["contribution_id"])
        expected_finance = _current_source_members(acts)
        self.assertEqual(len(expected_finance), 5)

        # Run the unchanged required-source declaration as the actual control.
        control, control_forward, control_reference = _execute_track11(
            "track11-required-control", acts, declaration,
        )
        self.assertEqual(control_forward, control_reference)
        control_blocked = [row for row in control["saved"]["recorded_blocked_dependencies"]
                           if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(len(control_blocked), 2)
        self.assertTrue(all(row.get("code") == "DEPENDENCY_INVALID" for row in control_blocked))
        self.assertEqual(len({row.get("symbol") for row in control_blocked}), 2)
        self.assertTrue(all(len(row.get("missing", [])) == 2 for row in control_blocked))

        observed: list[tuple[str, set[str], set[str], set[str]]] = []
        execution_orders: list[tuple[str, ...]] = []
        for reverse, label in ((False, "track11-consumer-last"), (True, "track11-consumer-first")):
            _base, variant_acts, _types, variant_school = track10_documents(equal_pair=True)
            variant_correction = dict(variant_school)
            variant_correction.update(correction)
            _append_contributed_claim(variant_acts, DerivationSchemas().registry, variant_correction,
                                      variant_correction["evidence_ids"][0], variant_correction["contribution_id"])
            variant = _requirement_dropped(reverse)
            _adopt(variant_acts, variant)
            relevant_order = tuple(item for item in variant.rule_sequence if item in {FINANCE_RULE, MEMBERSHIP_RULE})
            execution_orders.append(relevant_order)
            record, forward, reference = _execute_track11(label, variant_acts, variant)
            saved = record["saved"]
            self.assertEqual(set(record["source_finance_ids"]), expected_finance)
            publications = [row["finding"] for row in saved["publications"]]
            finance_outputs = [row for row in publications if {"role": "computation", "id": FINANCE_RULE,
                                                               "version": "v1"} in row.get("pins", [])]
            consumer_outputs = [row for row in publications if {"role": "computation", "id": MEMBERSHIP_RULE,
                                                                "version": "v1"} in row.get("pins", [])]
            blocked = [row for row in saved["recorded_blocked_dependencies"]
                       if row.get("artifact_id") == MEMBERSHIP_RULE]
            producer_blocked = [row for row in saved["recorded_blocked_dependencies"]
                                if row.get("artifact_id") == FINANCE_RULE]
            produced_subjects = {
                pin["id"] for row in finance_outputs + producer_blocked
                for pin in row.get("pins", []) if pin.get("role") == "input"
                and pin["id"] in expected_finance
            }
            self.assertEqual(produced_subjects, expected_finance)
            missing_refs = {missing for row in blocked for missing in row.get("missing", [])}
            if label == "track11-consumer-first":
                self.assertTrue(blocked)
                self.assertEqual(missing_refs, {FINANCE_RESULT})
                self.assertNotEqual(forward, reference)
            else:
                self.assertFalse(blocked)
                self.assertEqual(forward, reference)
                self._assert_complete_subject_pins(saved, consumer_outputs, finance_outputs)
            observed.append((label, expected_finance, produced_subjects,
                             {row["id"] for row in consumer_outputs}))

        self.assertEqual(observed[0][1], observed[1][1])
        self.assertEqual(observed[0][2], observed[1][2])
        self.assertNotEqual(execution_orders[0], execution_orders[1],
                            "the two package variants must alter actual resolved rule order")

    def test_available_subset_does_not_prove_expected_financing_membership(self) -> None:
        _base, acts, _types, _school = track10_documents(equal_pair=True)
        # The two independent-school financing rows for A/B remain current but
        # their producer cannot publish after the schooling source is retracted.
        # C's only financing claim is itself retracted, leaving an empty source
        # set for its still-current statement-membership subject.
        acts.append(act(len(acts), "finding-retracted", {
            "finding_id": "demo.finding.track10.school.independent",
        }))
        acts.append(act(len(acts), "finding-retracted", {
            "finding_id": "demo.finding.track10.financing.3",
        }))
        declaration = _requirement_dropped(False)
        _adopt(acts, declaration)
        record, forward, reference = _execute_track11("track11-partial-and-empty", acts, declaration)
        saved = record["saved"]
        self.assertEqual(forward, reference)
        expected_finance = set(record["source_finance_ids"])
        self.assertEqual(len(expected_finance), 4)
        publications = [row["finding"] for row in saved["publications"]]
        finance_outputs = [row for row in publications if {"role": "computation", "id": FINANCE_RULE,
                                                           "version": "v1"} in row.get("pins", [])]
        producer_blocked = [row for row in saved["recorded_blocked_dependencies"]
                            if row.get("artifact_id") == FINANCE_RULE]
        consumer_outputs = [row for row in publications if {"role": "computation", "id": MEMBERSHIP_RULE,
                                                            "version": "v1"} in row.get("pins", [])]
        produced_subjects = {
            pin["id"] for row in finance_outputs + producer_blocked
            for pin in row.get("pins", []) if pin.get("role") == "input" and pin["id"] in expected_finance
        }
        self.assertEqual(produced_subjects, expected_finance)
        self.assertEqual(len(finance_outputs), 2)
        self.assertEqual(len(producer_blocked), 2)

        for borrowing in ("demo.track8.borrowing.a", "demo.track8.borrowing.b"):
            result = next(row for row in consumer_outputs if f"borrowing={borrowing}" in row["symbol"])
            consumed = [pin["id"] for pin in result.get("pins", []) if pin.get("role") == "input"
                        and pin["id"] in {row["id"] for row in finance_outputs}]
            self.assertEqual(len(consumed), 1)
        c_row = next((row for row in consumer_outputs if "borrowing=demo.track10.borrowing.c" in row["symbol"]), None)
        c_block = [row for row in saved["recorded_blocked_dependencies"]
                   if row.get("artifact_id") == MEMBERSHIP_RULE
                   and "borrowing=demo.track10.borrowing.c" in str(row.get("symbol"))]
        self.assertIsNone(c_row)
        self.assertTrue(c_block)
        self.assertEqual({missing for row in c_block for missing in row.get("missing", [])}, {FINANCE_RESULT})

    def test_numeric_expected_and_available_witnesses_preserve_expected_members(self) -> None:
        def assert_positive(record: dict[str, Any], borrowing: str,
                            value: str) -> dict[str, Any]:
            saved = record["saved"]
            supports = {row["finding"]["id"]: row for row in saved["evaluated_support"]}
            source_map = record["source_finance_map"]
            source_ids = {finding_id for finding_id, keys in source_map.items()
                          if keys.get("borrowing") == borrowing}
            self.assertEqual(len(source_ids), 2 if borrowing != "demo.track10.borrowing.c" else 1)
            for finding_id in source_ids:
                source = supports[finding_id]
                self.assertEqual(source["fact"]["fact_type_id"], FINANCE)
                self.assertEqual(source["fact"]["fact_id"], source_map[finding_id]["fact_id"])
                self.assertEqual(source["fact"]["bindings"],
                                 {key: val for key, val in source_map[finding_id].items()
                                  if key != "fact_id"})

            finance_rows = [row for row in _rule_rows(saved, FINANCE_RULE)
                            if any(pin.get("id") in source_ids for pin in row.get("pins", []))]
            expected_rows = [row for row in _rule_rows(saved, EXPECTED_RULE)
                             if any(pin.get("id") in source_ids for pin in row.get("pins", []))]
            available_rows = [row for row in _rule_rows(saved, AVAILABLE_RULE)
                              if any(pin.get("id") in source_ids for pin in row.get("pins", []))]
            self.assertEqual((len(finance_rows), len(expected_rows), len(available_rows)),
                             (len(source_ids), len(source_ids), len(source_ids)))
            finance_ids = {row["id"] for row in finance_rows}
            expected_input_ids = {
                pin["id"] for row in expected_rows for pin in row.get("pins", [])
                if pin.get("role") == "input" and pin["id"] in source_ids
            }
            self.assertEqual(expected_input_ids, source_ids)
            self.assertEqual({pin["id"] for row in available_rows for pin in row.get("pins", [])
                              if pin.get("role") == "input" and pin["id"] in source_ids}, source_ids)
            self.assertEqual({pin["id"] for row in finance_rows for pin in row.get("pins", [])
                              if pin.get("role") == "input" and pin["id"] in source_ids}, source_ids)
            for row in finance_rows:
                direct = {pin["id"] for pin in row.get("pins", []) if pin.get("role") == "input"}
                raw_source = direct & source_ids
                self.assertEqual(len(raw_source), 1)
                keys = source_map[next(iter(raw_source))]
                expected_school = {finding_id for finding_id, support in supports.items()
                                   if support["fact"]["fact_type_id"] == SCHOOL
                                   and support["fact"]["bindings"].get("situation") == keys["situation"]}
                self.assertEqual(direct, raw_source | expected_school)
            for row in expected_rows:
                direct = {pin["id"] for pin in row.get("pins", []) if pin.get("role") == "input"}
                self.assertEqual(len(direct & source_ids), 1)
                self.assertEqual(direct, direct & source_ids)
            for row in available_rows:
                direct = {pin["id"] for pin in row.get("pins", []) if pin.get("role") == "input"}
                raw_source = direct & source_ids
                self.assertEqual(len(raw_source), 1)
                matching_finance = {item["id"] for item in finance_rows
                                    if any(pin.get("id") in raw_source for pin in item.get("pins", []))}
                self.assertEqual(direct, raw_source | matching_finance)

            consumer = next(row for row in _rule_rows(saved, MEMBERSHIP_RULE)
                            if f"borrowing={borrowing}" in row["symbol"])
            member_source = next(pin["id"] for pin in consumer.get("pins", [])
                                 if pin.get("role") == "input"
                                 and pin["id"].startswith("demo.finding.track10.membership."))
            expected_inputs = {member_source, *finance_ids,
                               *(row["id"] for row in expected_rows + available_rows)}
            direct_inputs = {pin["id"] for pin in consumer.get("pins", []) if pin.get("role") == "input"}
            self.assertEqual(direct_inputs, expected_inputs)
            self.assertEqual(consumer["value"], value)

            situations = {source_map[finding_id]["situation"] for finding_id in source_ids}
            school_ids = {finding_id for finding_id, row in supports.items()
                          if row["fact"]["fact_type_id"] == SCHOOL
                          and row["fact"]["bindings"].get("situation") in situations}
            self.assertEqual(_saved_source_closure(saved, consumer["id"]),
                             {member_source, *source_ids, *school_ids})
            return consumer

        equal_declaration, equal_acts = _prepare_readiness(corrected=False, consumer_first=True)
        equal, equal_forward, equal_reference = _execute_track11(
            "track11-readiness-equal", equal_acts, equal_declaration,
        )
        self.assertEqual(equal_forward, equal_reference)
        self.assertEqual(set(equal["source_finance_ids"]), _current_source_members(equal_acts))
        self.assertEqual(len(_rule_rows(equal["saved"], EXPECTED_RULE)), 5)
        self.assertEqual(len(_rule_rows(equal["saved"], AVAILABLE_RULE)), 5)
        equal_a = assert_positive(equal, "demo.track8.borrowing.a", "true")
        equal_b = assert_positive(equal, "demo.track8.borrowing.b", "true")
        equal_c = assert_positive(equal, "demo.track10.borrowing.c", "true")

        corrected_first_declaration, corrected_first_acts = _prepare_readiness(
            corrected=True, consumer_first=True)
        corrected_first, first_forward, first_reference = _execute_track11(
            "track11-readiness-corrected-consumer-first", corrected_first_acts, corrected_first_declaration,
        )
        self.assertEqual(first_forward, first_reference)
        corrected_first_a = assert_positive(corrected_first, "demo.track8.borrowing.a", "false")
        corrected_first_b = assert_positive(corrected_first, "demo.track8.borrowing.b", "false")
        corrected_first_c = assert_positive(corrected_first, "demo.track10.borrowing.c", "true")

        corrected_last_declaration, corrected_last_acts = _prepare_readiness(
            corrected=True, consumer_first=False)
        corrected_last, last_forward, last_reference = _execute_track11(
            "track11-readiness-corrected-producer-first", corrected_last_acts, corrected_last_declaration,
        )
        self.assertEqual(last_forward, last_reference)
        corrected_last_a = assert_positive(corrected_last, "demo.track8.borrowing.a", "false")
        corrected_last_b = assert_positive(corrected_last, "demo.track8.borrowing.b", "false")
        corrected_last_c = assert_positive(corrected_last, "demo.track10.borrowing.c", "true")
        self.assertNotEqual(corrected_first["resolved_rule_sequence"],
                            corrected_last["resolved_rule_sequence"])
        self.assertEqual((corrected_first_a["value"], corrected_first_b["value"],
                          corrected_first_c["value"]),
                         (corrected_last_a["value"], corrected_last_b["value"],
                          corrected_last_c["value"]))
        self.assertLess(corrected_first["resolved_rule_sequence"].index(MEMBERSHIP_RULE),
                        corrected_first["resolved_rule_sequence"].index(EXPECTED_RULE))
        self.assertLess(corrected_last["resolved_rule_sequence"].index(EXPECTED_RULE),
                        corrected_last["resolved_rule_sequence"].index(MEMBERSHIP_RULE))
        self.assertEqual(corrected_first_a, corrected_last_a)
        self.assertEqual(corrected_first_b, corrected_last_b)
        self.assertEqual(corrected_first_c, corrected_last_c)
        self.assertEqual(equal_c, corrected_first_c)

        retract_shared = act(len(corrected_last_acts), "finding-retracted", {
            "finding_id": "demo.finding.track11.readiness.school.shared.corrected",
        })
        corrected_last_acts.append(retract_shared)
        retracted, retract_forward, retract_reference = _execute_track11(
            "track11-readiness-shared-retracted", corrected_last_acts, corrected_last_declaration,
        )
        self.assertEqual(retract_forward, retract_reference)
        retracted_c = assert_positive(retracted, "demo.track10.borrowing.c", "true")
        self.assertEqual(equal_c, retracted_c)
        retracted_blocked = [row for row in retracted["saved"]["recorded_blocked_dependencies"]
                             if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(len(retracted_blocked), 2)
        for borrowing in ("demo.track8.borrowing.a", "demo.track8.borrowing.b"):
            blocked = next(row for row in retracted_blocked if f"borrowing={borrowing}" in row["symbol"])
            self.assertEqual((blocked["code"], blocked["missing"]), ("DEPENDENCY_INVALID", []))
            source_ids = {finding_id for finding_id, keys in retracted["source_finance_map"].items()
                          if keys.get("borrowing") == borrowing}
            expected_for_subject = {row["id"] for row in _rule_rows(retracted["saved"], EXPECTED_RULE)
                                    if any(pin.get("id") in source_ids for pin in row.get("pins", []))}
            available_for_subject = {row["id"] for row in _rule_rows(retracted["saved"], AVAILABLE_RULE)
                                     if any(pin.get("id") in source_ids for pin in row.get("pins", []))}
            membership_source = next(pin["id"] for pin in blocked["pins"]
                                     if pin.get("role") == "input"
                                     and pin["id"].startswith("demo.finding.track10.membership."))
            direct_ids = {pin["id"] for pin in blocked["pins"] if pin.get("role") == "input"}
            self.assertEqual(direct_ids, {membership_source, *expected_for_subject, *available_for_subject})
            self.assertFalse(direct_ids & {row["id"] for row in _rule_rows(retracted["saved"], FINANCE_RULE)})
            situations = {retracted["source_finance_map"][item]["situation"] for item in source_ids}
            support_rows = {row["finding"]["id"]: row for row in retracted["saved"]["evaluated_support"]}
            schools = {finding_id for finding_id, row in support_rows.items()
                       if row["fact"]["fact_type_id"] == SCHOOL
                       and row["fact"]["bindings"].get("situation") in situations}
            self.assertEqual(_saved_input_closure(retracted["saved"], blocked["pins"]),
                             {membership_source, *source_ids, *schools})
        self.assertNotIn("demo.finding.track11.readiness.school.shared.corrected",
                         {pin["id"] for row in retracted["saved"]["publications"]
                          for pin in row["finding"].get("pins", []) if pin.get("role") == "input"})

    def test_partial_and_empty_readiness_sources_block_without_proving_membership(self) -> None:
        partial_declaration, partial_acts = _prepare_readiness(corrected=False, consumer_first=False)
        partial_acts.append(act(len(partial_acts), "finding-retracted", {
            "finding_id": "demo.finding.track10.school.independent",
        }))
        partial, partial_forward, partial_reference = _execute_track11(
            "track11-readiness-independent-school-retracted", partial_acts, partial_declaration,
        )
        self.assertEqual(partial_forward, partial_reference)
        partial_blocked = [row for row in partial["saved"]["recorded_blocked_dependencies"]
                           if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(len(partial_blocked), 3)
        for borrowing in ("demo.track8.borrowing.a", "demo.track8.borrowing.b"):
            blocked = next(row for row in partial_blocked if f"borrowing={borrowing}" in row["symbol"])
            self.assertEqual((blocked["code"], blocked["missing"]), ("DEPENDENCY_INVALID", []))
            support_ids = {row["finding"]["id"] for row in partial["saved"]["evaluated_support"]}
            pins = [pin for pin in blocked.get("pins", []) if pin.get("role") == "input"]
            self.assertTrue(pins)
            input_ids = {pin["id"] for pin in pins}
            self.assertNotIn("demo.finding.track10.school.independent", input_ids)
            self.assertEqual(len(input_ids & {row["id"] for row in _rule_rows(partial["saved"], EXPECTED_RULE)}), 2)
            self.assertEqual(len(input_ids & {row["id"] for row in _rule_rows(partial["saved"], AVAILABLE_RULE)}), 1)
            self.assertFalse(input_ids & {row["id"] for row in _rule_rows(partial["saved"], FINANCE_RULE)})
            self.assertTrue(input_ids & support_ids)
            source_ids = {finding_id for finding_id, keys in partial["source_finance_map"].items()
                          if keys.get("borrowing") == borrowing}
            member_source = next(pin["id"] for pin in pins
                                 if pin["id"].startswith("demo.finding.track10.membership."))
            expected_for_subject = {row["id"] for row in _rule_rows(partial["saved"], EXPECTED_RULE)
                                    if any(pin.get("id") in source_ids for pin in row.get("pins", []))}
            available_for_subject = {row["id"] for row in _rule_rows(partial["saved"], AVAILABLE_RULE)
                                     if any(pin.get("id") in source_ids for pin in row.get("pins", []))}
            self.assertEqual(input_ids, {member_source, *expected_for_subject, *available_for_subject})
            situations = {partial["source_finance_map"][finding_id]["situation"] for finding_id in source_ids}
            school_ids = {finding_id for finding_id, row in
                          ((item["finding"]["id"], item) for item in partial["saved"]["evaluated_support"])
                          if row["fact"]["fact_type_id"] == SCHOOL
                          and row["fact"]["bindings"].get("situation") in situations}
            self.assertEqual(_saved_input_closure(partial["saved"], blocked["pins"]),
                             {member_source, *source_ids, *school_ids})
        c_block = next(row for row in partial_blocked if "borrowing=demo.track10.borrowing.c" in row["symbol"])
        self.assertEqual((c_block["code"], c_block["missing"]),
                         ("DEPENDENCY_ABSENT", [AVAILABLE]))

        empty_declaration, empty_acts = _prepare_readiness(corrected=False, consumer_first=False)
        empty_acts.append(act(len(empty_acts), "finding-retracted", {
            "finding_id": "demo.finding.track10.financing.3",
        }))
        empty, empty_forward, empty_reference = _execute_track11(
            "track11-readiness-empty-c", empty_acts, empty_declaration,
        )
        self.assertEqual(empty_forward, empty_reference)
        c_block = next(row for row in empty["saved"]["recorded_blocked_dependencies"]
                       if row.get("artifact_id") == MEMBERSHIP_RULE
                       and "borrowing=demo.track10.borrowing.c" in row.get("symbol", ""))
        self.assertEqual((c_block["code"], c_block["missing"]),
                         ("DEPENDENCY_ABSENT", [EXPECTED, AVAILABLE]))
        self.assertEqual({pin["id"] for pin in c_block["pins"] if pin.get("role") == "input"},
                         {"demo.finding.track10.membership.2"})

    def _assert_complete_subject_pins(self, saved: dict[str, Any], consumer_rows: list[dict[str, Any]],
                                      finance_rows: list[dict[str, Any]]) -> None:
        available_publications = {row["finding"]["id"] for row in saved["publications"]}
        support_ids = {row["finding"]["id"] for row in saved["evaluated_support"]}
        for result in consumer_rows:
            borrowing = result["symbol"].split("borrowing=", 1)[1]
            membership_source = next(
                pin["id"] for pin in result.get("pins", [])
                if pin.get("role") == "input" and pin["id"].startswith("demo.finding.track10.membership.")
            )
            expected_finance_rows = [row for row in finance_rows if f"borrowing={borrowing}," in row["symbol"]]
            expected_direct = {membership_source, *(row["id"] for row in expected_finance_rows)}
            actual_direct = {pin["id"] for pin in result.get("pins", []) if pin.get("role") == "input"}
            self.assertEqual(actual_direct, expected_direct)
            self.assertTrue(expected_direct.issubset(available_publications | support_ids))
            self.assertEqual(result["value"], "false" if len(expected_finance_rows) == 2 else "true")
            for finance in expected_finance_rows:
                source_pins = {pin["id"] for pin in finance.get("pins", []) if pin.get("role") == "input"}
                self.assertEqual(len(source_pins), 2)
                self.assertTrue(any(item.startswith("demo.finding.track10.financing.") for item in source_pins))
                self.assertTrue(source_pins.issubset(support_ids))



if __name__ == "__main__":
    unittest.main()
