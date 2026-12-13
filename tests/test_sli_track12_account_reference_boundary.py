"""Track 12: supplied account references do not assert relationship claims."""

from __future__ import annotations

import copy
import unittest
from functools import cache
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of, fact_id_for
from packages.kernel.findings import project
from tests.helpers.sli_reader_surface import ROOT, snapshot
from tests.helpers.sli_relationship_chain import (
    ACCOUNT,
    ACCOUNT_EVIDENCE,
    ACCOUNT_FINANCE_RULE,
    ACCOUNT_FINDING,
    ACCOUNT_ID,
    ACCOUNT_REF_RESULT,
    ACCOUNT_REF_RULE,
    AVAILABLE_RULE,
    EXPECTED_RULE,
    FINANCE,
    FINANCE_RESULT,
    FINANCE_RULE,
    MEMBERSHIP,
    MEMBERSHIP_RULE,
    SCHOOL,
    Declaration,
    assemble_account_documents as _assemble_account_documents,
    correct_account as _correct_account,
    execute_track11 as _execute_track11,
    reseal_readiness_documents as _reseal_readiness_documents,
    saved_input_closure as _saved_input_closure,
    source_finance_map as _source_finance_map,
    subject_id,
    track10_documents,
)
from tests.helpers.sli_saved_reader import capture_run
from tests.support import act


def _run_account(
    name: str, acts: list[dict[str, Any]], declaration: Declaration, *,
    contextual_fact_ids: set[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the account on the reader slice. Both runners have to agree."""
    contextual: dict[str, Any] = {}
    if contextual_fact_ids:
        state = project(tuple(copy.deepcopy(row) for row in acts), DerivationSchemas().registry)
        currency = compute_currency(state)
        for finding_id, finding in state.findings.items():
            if finding_id not in currency.current_finding_ids:
                continue
            if finding["fact_id"] in contextual_fact_ids:
                contextual[finding_id] = finding.to_json()
    saved, outcome = capture_run(
        acts, declaration.package, declaration.validation, run_id=f"demo.track12.{name}", subject_id=subject_id(),
        save_path=ROOT / "temp" / "track12" / f"{name}.saved-account.json",
        selected_producers=(ACCOUNT_REF_RULE, ACCOUNT_FINANCE_RULE, FINANCE_RULE, MEMBERSHIP_RULE),
        experiment_metadata={"application_treatment": "unadopted"},
        check_parity=True, contextual_findings=contextual or None,
    )
    return snapshot(outcome.forward), saved


@cache
def _explicit_control() -> tuple[Declaration, list[dict[str, Any]]]:
    """Track 11's readiness declaration over the account package, admitted once."""
    declaration, acts = _assemble_account_documents(include_relationship_claims=True, equal_pair=True)
    return _reseal_readiness_documents(declaration, acts, consumer_first=False), acts


@pytest.mark.live  # rule-slice case: 2.5-8.7 s per call on CI runners; runs in verify
class AccountReferenceBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Seal the Track 10 packages before the timed calls. Each case copies them."""
        track10_documents(equal_pair=False)
        track10_documents(equal_pair=True)
        _explicit_control()

    def test_unresolved_answer_keeps_missing_fact_unknown_connection_and_unadopted_treatment_separate(self) -> None:
        declaration, acts = _assemble_account_documents(unresolved_account=True)
        state = project(tuple(copy.deepcopy(row) for row in acts), DerivationSchemas().registry)
        currency = compute_currency(state)
        current = {key: row for key, row in state.findings.items()
                   if key in currency.current_finding_ids}
        account = current[ACCOUNT_FINDING]
        self.assertEqual(account["value"]["borrowing_identity"], "unknown")
        self.assertEqual(account["value"]["schooling_fact"], "missing")
        self.assertEqual(account["value"]["statement_scope"], "unknown")
        self.assertEqual([account["value"][key] for key in (
            "borrowing_reference", "schooling_reference", "statement_reference")], [None, None, None])
        self.assertEqual(account["evidence_ids"], [ACCOUNT_EVIDENCE])
        self.assertFalse(any(row["fact_id"].startswith(f"{SCHOOL}|")
                             for key, row in current.items()))
        _forward, saved = _run_account("unresolved-account", acts, declaration)
        self.assertTrue(any(row["finding"]["id"] == ACCOUNT_FINDING
                            and row["finding"]["value"]["borrowing_reference"] is None
                            for row in saved["evaluated_support"]))
        self.assertEqual(saved["experiment_metadata"]["application_treatment"], "unadopted")
        saved_publications = {row["finding"]["id"]: row["finding"] for row in saved["publications"]}
        for finding_id in saved["scope"]["selected_publication_ids"]:
            self.assertIn(ACCOUNT_FINDING, _saved_input_closure(
                saved, saved_publications[finding_id].get("pins", [])))

    def test_references_read_as_account_context_and_do_not_construct_financing(self) -> None:
        declaration, acts = _assemble_account_documents()
        schooling_target = fact_id_for(SCHOOL, (
            ("situation", "demo.sli.schooling.shared"), ("period", "2024"),
            ("institution", "demo.sli.schooling.institution.shared"),
            ("programme", "demo.sli.schooling.programme.shared"),
        ))
        state = project(tuple(copy.deepcopy(row) for row in acts), DerivationSchemas().registry)
        currency = compute_currency(state)
        current = {key: row for key, row in state.findings.items()
                   if key in currency.current_finding_ids}
        self.assertIn(ACCOUNT_FINDING, current)
        self.assertFalse(any(finding["fact_id"].startswith(f"{FINANCE}|") for finding in current.values()))
        self.assertFalse(any(finding["fact_id"].startswith(f"{MEMBERSHIP}|") for finding in current.values()))
        self.assertEqual(current[ACCOUNT_FINDING]["evidence_ids"], [ACCOUNT_EVIDENCE])
        self.assertTrue(any(row["fact_id"] == schooling_target for row in current.values()))
        account_statement_target = current[ACCOUNT_FINDING]["value"]["statement_reference"]
        self.assertTrue(any(row["fact_id"] == account_statement_target for row in current.values()))
        self.assertIn("demo.track8.borrowing.a", state.fact_state.entities)
        forward, saved = _run_account(
            "references-present", acts, declaration,
            contextual_fact_ids={schooling_target, account_statement_target},
        )
        ref_publication = next(row for row in forward["publications"]
                               if row[0].startswith(f"{ACCOUNT_REF_RESULT}|"))
        self.assertEqual(ref_publication[1], "demo.track8.borrowing.a")
        self.assertEqual({pin["id"] for pin in ref_publication[2] if pin.get("role") == "input"},
                         {ACCOUNT_FINDING})
        diagnostic = [row for row in forward["publications"] if row[0].startswith(f"{FINANCE}|")]
        self.assertEqual(len(diagnostic), 1)
        self.assertEqual(diagnostic[0][1], "demo.financing.observed")
        diagnostic_fact_id = diagnostic[0][0].split("|", 1)[1]
        self.assertTrue(diagnostic_fact_id.startswith(f"{ACCOUNT}|"), diagnostic_fact_id)
        self.assertNotIn("borrowing=", diagnostic_fact_id)
        self.assertEqual({pin["id"] for pin in diagnostic[0][2] if pin.get("role") == "input"},
                         {ACCOUNT_FINDING})
        finance_subject_dispositions = [row for row in forward["dispositions"] if row[0] == FINANCE_RULE]
        expected_subject_symbol = f"{FINANCE_RESULT}|{diagnostic_fact_id}"
        observed_block = next(row for row in finance_subject_dispositions
                              if row[1] == expected_subject_symbol)
        self.assertEqual(observed_block[2], "blocked")
        self.assertEqual(observed_block[4], "DEPENDENCY_INVALID")
        self.assertEqual(observed_block[5], [SCHOOL])
        account_producer = next(row for row in forward["dispositions"]
                                if row[0] == ACCOUNT_FINANCE_RULE and row[1] == diagnostic[0][0])
        diagnostic_finding_id = account_producer[3]
        saved_block = next(row for row in saved["dispositions"]
                           if row.get("artifact_id") == FINANCE_RULE
                           and row.get("symbol") == expected_subject_symbol)
        self.assertEqual(saved_block["disposition"], "blocked")
        self.assertEqual(saved_block["code"], "DEPENDENCY_INVALID")
        self.assertEqual({pin["id"] for pin in saved_block.get("pins", []) if pin.get("role") == "input"},
                         {diagnostic_finding_id})
        self.assertTrue(any(row["finding"]["id"] == ACCOUNT_FINDING for row in saved["evaluated_support"]))
        self.assertFalse(any(row["fact"]["fact_type_id"] in {FINANCE, MEMBERSHIP}
                             for row in saved["evaluated_support"]))
        saved_publications = {row["finding"]["id"]: row["finding"] for row in saved["publications"]}
        selected_ids = saved["scope"]["selected_publication_ids"]
        self.assertTrue(selected_ids)
        for finding_id in selected_ids:
            resolved_leaves = _saved_input_closure(saved, saved_publications[finding_id].get("pins", []))
            self.assertIn(ACCOUNT_FINDING, resolved_leaves)
        for disposition in saved["dispositions"]:
            if disposition.get("artifact_id") in {ACCOUNT_FINANCE_RULE, FINANCE_RULE} and disposition.get("pins"):
                self.assertIn(ACCOUNT_FINDING, _saved_input_closure(saved, disposition["pins"]))
        context_fact_ids = {row["fact"]["fact_id"] for row in saved["context_only"]}
        self.assertIn(schooling_target, context_fact_ids)
        account_related_pins = {
            pin["id"]
            for row in saved["publications"]
            if any(pin.get("id") in {ACCOUNT_REF_RULE, ACCOUNT_FINANCE_RULE, FINANCE_RULE}
                   and pin.get("role") == "computation" for pin in row["finding"].get("pins", []))
            for pin in row["finding"].get("pins", []) if pin.get("role") == "input"
        }
        self.assertNotIn(account_statement_target, account_related_pins)

    def test_account_correction_and_retraction_change_only_account_supported_results(self) -> None:
        declaration, acts = _assemble_account_documents()
        corrected = _correct_account(acts)
        corrected_id = "demo.finding.sli.track12.account.corrected"
        school_id = fact_id_for(SCHOOL, (
            ("situation", "demo.sli.schooling.shared"), ("period", "2024"),
            ("institution", "demo.sli.schooling.institution.shared"),
            ("programme", "demo.sli.schooling.programme.shared"),
        ))

        def run_fresh(name: str, source_acts: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
            state = project(tuple(copy.deepcopy(row) for row in source_acts), DerivationSchemas().registry)
            currency = compute_currency(state)
            current_ids = set(currency.current_finding_ids)
            current_findings = {key: row for key, row in state.findings.items() if key in current_ids}
            self.assertIn(school_id, {row["fact_id"] for row in current_findings.values()})
            account_finding = next((row for row in current_findings.values()
                                    if row["fact_id"] == fact_id_for(
                                        ACCOUNT, (("account", ACCOUNT_ID), ("tax-year", "2025")))), None)
            contextual: set[str] = set()
            if account_finding is not None:
                contextual = {item for item in (
                    account_finding["value"].get("schooling_reference"),
                    account_finding["value"].get("statement_reference"),
                ) if isinstance(item, str)}
            return _run_account(name, source_acts, declaration, contextual_fact_ids=contextual)

        corrected_result, corrected_saved = run_fresh("account-corrected", corrected)
        corrected_ref = next(row for row in corrected_result["publications"]
                             if row[0].startswith(f"{ACCOUNT_REF_RESULT}|"))
        self.assertEqual(corrected_ref[1], "demo.track8.borrowing.b")
        corrected_state = project(tuple(copy.deepcopy(row) for row in corrected), DerivationSchemas().registry)
        corrected_currency = compute_currency(corrected_state)
        self.assertIn(corrected_id, corrected_currency.current_finding_ids)
        self.assertNotIn(ACCOUNT_FINDING, corrected_currency.current_finding_ids)
        corrected_support_ids = {row["finding"]["id"] for row in corrected_saved["evaluated_support"]}
        self.assertIn(corrected_id, corrected_support_ids)
        self.assertNotIn(ACCOUNT_FINDING, corrected_support_ids)
        corrected_lineage = {row["finding"]["id"]: row["status"] for row in corrected_saved["lineage"]}
        self.assertEqual(corrected_lineage[ACCOUNT_FINDING], "displaced")

        retracted = copy.deepcopy(corrected)
        adoption = retracted.pop()
        retracted.append(act(len(retracted), "finding-retracted", {"finding_id": corrected_id}))
        adoption["committed_against"] = len(retracted)
        retracted.append(adoption)
        retracted_result, retracted_saved = run_fresh("account-retracted", retracted)
        self.assertFalse(any(row[0].startswith(f"{ACCOUNT_REF_RESULT}|")
                             for row in retracted_result["publications"]))
        retracted_state = project(tuple(copy.deepcopy(row) for row in retracted), DerivationSchemas().registry)
        retracted_currency = compute_currency(retracted_state)
        self.assertNotIn(corrected_id, retracted_currency.current_finding_ids)
        self.assertTrue(any(row["fact_id"] == school_id for key, row in retracted_state.findings.items()
                            if key in retracted_currency.current_finding_ids))
        retracted_support_ids = {row["finding"]["id"] for row in retracted_saved["evaluated_support"]}
        self.assertNotIn(corrected_id, retracted_support_ids)
        retracted_lineage = {row["finding"]["id"]: row["status"] for row in retracted_saved["lineage"]}
        self.assertEqual(retracted_lineage[corrected_id], "displaced")

    def test_explicit_relationship_control_uses_track11_expected_available_declarations(self) -> None:
        declaration, shared_acts = _explicit_control()
        acts = copy.deepcopy(shared_acts)
        record, forward, reference = _execute_track11(
            "track12-explicit-relationship-control", acts, declaration,
        )
        self.assertEqual(forward, reference)
        self.assertTrue(record["saved"]["scope"]["selected_publication_ids"])
        expected_source_ids = set(record["source_finance_ids"])
        finance_claims = {row["finding"]["id"] for row in record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == FINANCE}
        self.assertEqual(len(expected_source_ids), 5)
        self.assertEqual(finance_claims, expected_source_ids)
        self.assertNotIn(ACCOUNT_FINDING, finance_claims)
        for rule_id in (EXPECTED_RULE, AVAILABLE_RULE):
            witness_rows = [row["finding"] for row in record["saved"]["publications"]
                            if {"role": "computation", "id": rule_id, "version": "v1"}
                            in row["finding"].get("pins", [])]
            witness_inputs = {pin["id"] for row in witness_rows for pin in row.get("pins", [])
                              if pin.get("role") == "input" and pin["id"] in expected_source_ids}
            self.assertEqual(witness_inputs, expected_source_ids)
        neutral_rows = [row["finding"] for row in record["saved"]["publications"]
                        if {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"}
                        in row["finding"].get("pins", [])]
        self.assertEqual(len(neutral_rows), 3)
        self.assertEqual({row["value"] for row in neutral_rows}, {"true"})

        def assert_chain_closure(run: dict[str, Any], source_acts: list[dict[str, Any]]) -> None:
            saved = run["saved"]
            publication_by_id = {row["finding"]["id"]: row["finding"] for row in saved["publications"]}
            support_ids = {row["finding"]["id"] for row in saved["evaluated_support"]}
            support_rows = {row["finding"]["id"]: row for row in saved["evaluated_support"]}
            selected_rules = {FINANCE_RULE, MEMBERSHIP_RULE, EXPECTED_RULE, AVAILABLE_RULE}
            for finding in publication_by_id.values():
                if any(pin.get("id") in selected_rules and pin.get("role") == "computation"
                       for pin in finding.get("pins", [])):
                    self.assertTrue(_saved_input_closure(saved, finding.get("pins", [])) <= support_ids)
            for disposition in saved["dispositions"]:
                if disposition.get("artifact_id") in selected_rules and disposition.get("pins"):
                    self.assertTrue(_saved_input_closure(saved, disposition["pins"]) <= support_ids)

            finance_map = _source_finance_map(source_acts)
            memberships = {finding_id: row for finding_id, row in support_rows.items()
                           if row["fact"]["fact_type_id"] == MEMBERSHIP}
            schools = {finding_id: row for finding_id, row in support_rows.items()
                       if row["fact"]["fact_type_id"] == SCHOOL}
            membership_results = [finding for finding in publication_by_id.values()
                                  if {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"}
                                  in finding.get("pins", [])]
            for result in membership_results:
                member_inputs = {pin["id"] for pin in result.get("pins", [])
                                 if pin.get("role") == "input" and pin.get("id") in memberships}
                self.assertEqual(len(member_inputs), 1)
                membership_id = next(iter(member_inputs))
                borrowing = memberships[membership_id]["fact"]["bindings"]["borrowing"]
                finance_ids = {finding_id for finding_id, keys in finance_map.items()
                               if keys.get("borrowing") == borrowing}
                self.assertTrue(finance_ids)
                school_ids: set[str] = set()
                for finance_id in finance_ids:
                    finance_keys = {key: value for key, value in finance_map[finance_id].items()
                                    if key != "fact_id" and key != "borrowing"}
                    matched_schools = {school_id for school_id, row in schools.items()
                                       if row["fact"]["bindings"] == finance_keys}
                    self.assertEqual(len(matched_schools), 1)
                    school_ids.update(matched_schools)
                expected_leaves = {membership_id} | finance_ids | school_ids
                actual_leaves = _saved_input_closure(saved, result.get("pins", []))
                self.assertEqual(actual_leaves, expected_leaves)
                self.assertNotIn(ACCOUNT_FINDING, actual_leaves)

        assert_chain_closure(record, acts)

        def source_ids_by_type(source_acts: list[dict[str, Any]]) -> dict[str, set[str]]:
            source_state = project(tuple(copy.deepcopy(row) for row in source_acts), DerivationSchemas().registry)
            source_currency = compute_currency(source_state)
            source_lattice = facts_of(source_state.fact_state)
            output: dict[str, set[str]] = {type_id: set() for type_id in (FINANCE, MEMBERSHIP, SCHOOL)}
            for finding_id, finding in source_state.findings.items():
                if finding_id not in source_currency.current_finding_ids:
                    continue
                fact = source_lattice.get(finding["fact_id"])
                if fact is not None and fact.fact_type_id in output:
                    output[fact.fact_type_id].add(finding_id)
            return output

        source_ids = source_ids_by_type(acts)
        self.assertEqual({key: len(value) for key, value in source_ids.items()},
                         {FINANCE: 5, MEMBERSHIP: 3, SCHOOL: 2})

        def chain_findings(run: dict[str, Any]) -> list[dict[str, Any]]:
            relevant = {FINANCE_RULE, MEMBERSHIP_RULE, EXPECTED_RULE, AVAILABLE_RULE}
            rows = [row["finding"] for row in run["saved"]["publications"]
                    if any(pin.get("role") == "computation" and pin.get("id") in relevant
                           for pin in row["finding"].get("pins", []))]
            return sorted(rows, key=lambda row: row["symbol"])

        def account_ref_row(run: dict[str, Any]) -> dict[str, Any] | None:
            rows = [row["finding"] for row in run["saved"]["publications"]
                    if {"role": "computation", "id": ACCOUNT_REF_RULE, "version": "v1"}
                    in row["finding"].get("pins", [])]
            self.assertLessEqual(len(rows), 1)
            return rows[0] if rows else None

        corrected = _correct_account(acts)
        corrected_record, corrected_forward, corrected_reference = _execute_track11(
            "track12-account-corrected-with-independent-claims", corrected, declaration,
        )
        self.assertEqual(corrected_forward, corrected_reference)
        self.assertEqual(chain_findings(corrected_record), chain_findings(record))
        self.assertEqual(source_ids_by_type(corrected), source_ids)
        assert_chain_closure(corrected_record, corrected)
        self.assertEqual({row["finding"]["id"] for row in corrected_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == FINANCE}, expected_source_ids)
        self.assertEqual({row["finding"]["id"] for row in corrected_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == MEMBERSHIP}, source_ids[MEMBERSHIP])
        self.assertEqual({row["finding"]["id"] for row in corrected_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == SCHOOL}, source_ids[SCHOOL])
        corrected_lineage = {row["finding"]["id"]: row["status"]
                             for row in corrected_record["saved"]["lineage"]}
        self.assertEqual(corrected_lineage[ACCOUNT_FINDING], "displaced")
        corrected_ref = account_ref_row(corrected_record)
        assert corrected_ref is not None
        self.assertEqual(corrected_ref["value"], "demo.track8.borrowing.b")
        self.assertEqual({pin["id"] for pin in corrected_ref["pins"] if pin.get("role") == "input"},
                         {"demo.finding.sli.track12.account.corrected"})
        self.assertIn("demo.finding.sli.track12.account.corrected",
                      _saved_input_closure(corrected_record["saved"], corrected_ref["pins"]))
        assert_chain_closure(corrected_record, corrected)

        corrected_id = "demo.finding.sli.track12.account.corrected"
        retracted = copy.deepcopy(corrected)
        adoption = retracted.pop()
        retracted.append(act(len(retracted), "finding-retracted", {"finding_id": corrected_id}))
        adoption["committed_against"] = len(retracted)
        retracted.append(adoption)
        retracted_record, retracted_forward, retracted_reference = _execute_track11(
            "track12-account-retracted-with-independent-claims", retracted, declaration,
        )
        self.assertEqual(retracted_forward, retracted_reference)
        self.assertEqual(chain_findings(retracted_record), chain_findings(record))
        self.assertEqual(source_ids_by_type(retracted), source_ids)
        self.assertEqual({row["finding"]["id"] for row in retracted_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == FINANCE}, expected_source_ids)
        self.assertEqual({row["finding"]["id"] for row in retracted_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == MEMBERSHIP}, source_ids[MEMBERSHIP])
        self.assertEqual({row["finding"]["id"] for row in retracted_record["saved"]["evaluated_support"]
                          if row["fact"]["fact_type_id"] == SCHOOL}, source_ids[SCHOOL])
        retracted_lineage = {row["finding"]["id"]: row["status"]
                             for row in retracted_record["saved"]["lineage"]}
        self.assertEqual(retracted_lineage["demo.finding.sli.track12.account.corrected"], "displaced")
        self.assertIsNone(account_ref_row(retracted_record))


if __name__ == "__main__":
    unittest.main()
