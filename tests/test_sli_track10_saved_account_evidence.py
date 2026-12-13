"""Track 10 saved evidence over synthetic relationship results.

The reader slice publishes the experimental account from the validated
sealed package. Capture and its round-trip stay the tool boundary. The
whole-package incompleteness (the covered wash-sale member-validation rows
pinning family horizons) is asserted on the coordinator in
``tests/test_sli_track10_saved_account_witness.py``.
"""

from __future__ import annotations

import copy
import json
import unittest
from functools import cache
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import Publication
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.findings import project
from tests.helpers.sli_reader_surface import (
    ACCOUNT_FINDING_ID,
    ACCOUNT_TYPE,
    PreparedCase,
    ROOT,
    account_fact_type,
    append_account_answer,
    prepare_case,
    prototype_relationship_acts,
    track6b_generator,
)
from tests.helpers.sli_relationship_chain import (
    FINANCE,
    FINANCE_RULE,
    MEMBERSHIP_COUNT_RULE,
    MEMBERSHIP_RULE,
    append_contributed_claim as _append_contributed_claim,
    corrected_school,
    linker,
    subject_id,
    track10_documents,
)
from tests.helpers.sli_saved_reader import capture_reader
from tests.support import act, demo_entity
from tools.sli_saved_account_evidence import SavedEvidenceError, capture, dumps, loads


def _save(name: str, acts: list[dict[str, Any]], case: PreparedCase,
          selected_producers: tuple[str, ...] = (),
          experiment_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Reopen the log and capture the reader slice. Both runners already agree."""
    return capture_reader(
        acts, case.package, case.validation, run_id=f"demo.track10.{name}", subject_id=subject_id(),
        save_path=ROOT / "temp" / "track10" / f"{name}.saved-account.json",
        selected_producers=selected_producers, experiment_metadata=experiment_metadata,
    )


def _chain(equal_pair: bool) -> tuple[PreparedCase, list[dict[str, Any]], dict[str, Any]]:
    """The sealed Track 10 package and a private copy of its acts."""
    declaration, acts, _types, school = track10_documents(equal_pair=equal_pair)
    case = PreparedCase(None, declaration.package, declaration.validation, acts)
    return case, acts, school


ACCOUNT_RULE = "demo.rule.sli.track9.account-state"


@cache
def _empty_account() -> tuple[PreparedCase, list[dict[str, Any]]]:
    """Track 9's account rule sealed into the reader package, before any answer."""
    generator = track6b_generator()
    original_members, original_seal = generator._package_members, generator._seal_disposable_reader_package
    account_bundle = {"schema": "bundle.v1", "id": "demo.sli.track9.account-vocabulary", "version": "v1",
                      "label": "Synthetic Track 9 relationship account declaration",
                      "fact_types": [account_fact_type()]}
    account_rule = generator._reader_rule(
        ACCOUNT_RULE, "demo.sli.track9.account-evidence", subject=ACCOUNT_TYPE,
        value={"op": "ref", "name": ACCOUNT_TYPE, "field": "borrowing_identity"},
    )

    def extended_members() -> tuple[list[tuple[dict[str, Any], str]], list[dict[str, str]]]:
        members, entrypoints = original_members()
        members.extend(((account_bundle, "fact-type-bundle"), (account_rule, "computation")))
        entrypoints.extend({"id": citizen["id"], "version": citizen["version"]} for citizen, _ in members[-2:])
        return members, entrypoints

    def seal_with_account_binding(surface: Any) -> Any:
        package_path = surface.members / generator.PACKAGE_FILE
        package = json.loads(package_path.read_text("utf-8"))
        package["input_bindings"].append({"symbol": ACCOUNT_TYPE,
                                          "fact_type": {"id": ACCOUNT_TYPE, "version": "v1"},
                                          "mode": "required"})
        package_path.write_bytes(generator._bytes(package))
        return original_seal(surface)

    generator._package_members = extended_members
    generator._seal_disposable_reader_package = seal_with_account_binding
    try:
        output_root = ROOT / "temp" / "track10" / "cached-empty-account"
        output_root.mkdir(parents=True, exist_ok=True)
        case = prepare_case(generator, "ordinary", output_root)
    finally:
        generator._package_members = original_members
        generator._seal_disposable_reader_package = original_seal
    return case, case.acts


def _supply_account(acts: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """Admit one unknown account answer onto a copy of the ordinary log."""
    generator = track6b_generator()
    acts = append_account_answer(generator, acts)
    adoption = acts.pop()
    assertion = acts.pop()
    contribution = acts.pop()
    base = project(tuple(dict(row) for row in acts), DerivationSchemas().registry)
    admitted = apply_contribution_batch(
        base, contribution_act=contribution, successor_acts=[assertion],
        registry=DerivationSchemas().registry,
        record_id=f"demo.contribution-record.track10.{name}",
    )
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(f"Track 10 ordinary answer failed contribution admission: {admitted.terminal_record}")
    acts.extend((contribution, assertion))
    adoption["committed_against"] = len(acts)
    acts.append(adoption)
    renumbered: list[dict[str, Any]] = generator._renumber(acts)
    return renumbered


def _track9_unknown_case(name: str, *, supplied: bool) -> tuple[PreparedCase, list[dict[str, Any]], str, str]:
    """The account package and a private copy of its log, answered or not."""
    case, acts = _empty_account()
    copied = copy.deepcopy(acts)
    if supplied:
        copied = _supply_account(copied, name)
    return case, copied, ACCOUNT_RULE, ACCOUNT_FINDING_ID


@cache
def _prototype() -> tuple[PreparedCase, list[dict[str, Any]], list[dict[str, Any]], str]:
    return prototype_relationship_acts(track6b_generator())


def _prototype_case() -> tuple[PreparedCase, list[dict[str, Any]], list[dict[str, Any]], str]:
    """Plain statement-link acts, copied so a case cannot change the cache."""
    case, before, corrected, retracted = _prototype()
    return case, copy.deepcopy(before), copy.deepcopy(corrected), retracted


@pytest.mark.live  # rule-slice case: 1.6-13.1 s per call on CI runners; runs in verify
class SavedAccountEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Seal the shared packages before the timed calls. Each case copies them."""
        _empty_account()
        _prototype()
        track10_documents(equal_pair=True)
        track10_documents(equal_pair=False)

    def test_an_unresolved_horizon_pin_is_recorded_and_a_tampered_owner_is_refused(self) -> None:
        run_id = "demo.track10.format-unresolved"
        package = {"id": "demo.package.track10-format", "version": "v1"}
        adoption = {"role": "adoption", "id": package["id"], "version": package["version"]}
        horizon = {"role": "input", "id": "demo.horizon.family-h0"}
        finding = {
            "schema": "derived-finding.v1", "id": "finding:derived:demo-track10-horizon",
            "symbol": "tax.us.2025.f1099b.covered-w-lt.member-validation", "value": "1", "version": "v1",
            "pins": [adoption, {"role": "computation", "id": "demo.rule.sli.track10.horizon-pin", "version": "v1"}, horizon],
        }
        disposition = {
            "artifact_id": "demo.rule.sli.track10.horizon-pin",
            "symbol": "tax.us.2025.f1099b.covered-w-st.member-validation",
            "disposition": "blocked", "code": "SOURCE_SET_UNCLOSED", "run_id": run_id,
            "pins": [adoption, horizon], "missing": ["demo.horizon.family-h0"],
        }
        saved = capture(
            run_id=run_id, package=package,
            publications=[Publication(act={"run_id": run_id, "finding": finding}, finding=finding)],
            dispositions=[disposition], current_findings={}, fact_keys={}, evidence_by_id={},
        )
        self.assertFalse(saved["complete"])
        self.assertTrue(all(
            str(item["owner"].get("symbol", "")).endswith(".member-validation")
            and item["pin"]["id"] == "demo.horizon.family-h0"
            for item in saved["unresolved_support"]
        ))
        self.assertTrue(
            {
                ("publication", "tax.us.2025.f1099b.covered-w-lt.member-validation"),
                ("disposition", "tax.us.2025.f1099b.covered-w-st.member-validation"),
            }
            <= {(item["owner"]["type"], item["owner"].get("symbol")) for item in saved["unresolved_support"]}
        )
        self.assertEqual(
            [row["symbol"] for row in saved["recorded_blocked_dependencies"]],
            ["tax.us.2025.f1099b.covered-w-st.member-validation"],
        )
        altered = json.loads(dumps(saved))
        altered["unresolved_support"][0]["owner"]["id"] = "finding:derived:wrong-owner"
        with self.assertRaises(SavedEvidenceError):
            loads(json.dumps(altered))

    def test_no_answer_and_supplied_unknown_account_are_distinct_saved_states(self) -> None:
        empty_case, empty_acts, producer, source_id = _track9_unknown_case("empty-account", supplied=False)
        supplied_case, supplied_acts, _producer, _source_id = _track9_unknown_case(
            "supplied-unknown-account", supplied=True)
        empty = _save("no-answer", empty_acts, empty_case, (producer,))
        supplied = _save("supplied-unknown", supplied_acts, supplied_case, (producer,))
        self.assertEqual(empty["scope"]["selected_publication_ids"], [])
        self.assertEqual(empty["provenance"]["package"]["id"],
                         supplied["provenance"]["package"]["id"])
        self.assertTrue(supplied["scope"]["selected_publication_ids"])
        selected = {row["finding"]["id"]: row["finding"] for row in supplied["publications"]
                    if row["finding"]["id"] in supplied["scope"]["selected_publication_ids"]}
        account = next(row for row in selected.values() if row.get("value") == "unknown")
        source = next(row["finding"] for row in supplied["evaluated_support"]
                      if row["finding"]["id"] == source_id)
        self.assertEqual(source["value"]["borrowing_identity"], "unknown")
        self.assertEqual(source["value"]["statement_scope"], "unknown")
        self.assertEqual({pin["id"] for pin in account.get("pins", []) if pin.get("role") == "input"},
                         {source_id})
        self.assertEqual(supplied["provenance"]["run_id"], "demo.track10.supplied-unknown")
        # The empty selected result has provenance but supports no claim about tax defaults.
        self.assertFalse(any(row["finding"]["id"] == source_id for row in empty["evaluated_support"]))

    def test_resolve_then_retract_preserves_actual_lineage_and_removes_current_support(self) -> None:
        case, acts, producer, source_id = _track9_unknown_case("resolve-retract", supplied=True)
        old = next(row["payload"]["finding"] for row in acts
                   if row.get("kind") == "assertion" and row["payload"].get("finding", {}).get("id") == source_id)
        borrowing = "demo.track10.borrowing.resolved"
        acts.append(act(len(acts), "entity-introduced", {"entity": demo_entity(
            borrowing, "Synthetic resolved borrowing", "demo.sli-borrowing")}))
        value = dict(old["value"])
        value.update({"borrowing_identity": "known", "borrowing_reference": borrowing})
        correction = dict(old)
        correction.update({"id": "demo.finding.sli.account-a.resolved", "value": value,
                           "evidence_ids": ["demo.evidence.sli.account-a.resolved"],
                           "contribution_id": "demo.contribution.sli.account-a.resolved"})
        _append_contributed_claim(acts, DerivationSchemas().registry, correction,
                                  correction["evidence_ids"][0], correction["contribution_id"])
        resolved = _save("resolved-account", acts, case, (producer,))
        self.assertTrue(resolved["scope"]["selected_publication_ids"])
        resolved_result = next(row["finding"] for row in resolved["publications"]
                               if row["finding"]["id"] in resolved["scope"]["selected_publication_ids"])
        self.assertEqual(resolved_result["value"], "known")
        resolved_source = next(row["finding"] for row in resolved["evaluated_support"]
                               if row["finding"]["id"] == correction["id"])
        self.assertEqual(resolved_source["value"]["borrowing_reference"], borrowing)
        self.assertEqual(resolved_source["value"]["schooling_fact"], "missing")
        self.assertIsNone(resolved_source["value"]["schooling_reference"])
        self.assertEqual(resolved_source["value"]["statement_scope"], "unknown")
        self.assertIsNone(resolved_source["value"]["statement_reference"])
        retract = act(len(acts), "finding-retracted", {"finding_id": correction["id"]})
        retract["act_id"] = "demo.track10.account-resolution-retraction"
        acts.append(retract)
        retracted = _save("retracted-account", acts, case, (producer,))
        self.assertEqual(retracted["scope"]["selected_publication_ids"], [])
        historical = {row["finding"]["id"]: row for row in retracted["lineage"]}
        self.assertEqual(historical[source_id]["status"], "displaced")
        self.assertEqual(historical[correction["id"]]["status"], "displaced")
        self.assertIn({"kind": "correction", "by": correction["id"]},
                      historical[source_id]["displacement_reasons"])
        self.assertIn({"kind": "retraction", "by": retract["act_id"]},
                      historical[correction["id"]]["displacement_reasons"])
        self.assertEqual(retracted["lineage_acts"], [retract])
        self.assertNotIn(source_id, {row["finding"]["id"] for row in retracted["evaluated_support"]})
        self.assertNotIn(correction["id"], {row["finding"]["id"] for row in retracted["evaluated_support"]})

    def test_real_staged_schooling_financing_statement_chain(self) -> None:
        case, acts, school = _chain(equal_pair=False)
        corrected_acts = copy.deepcopy(acts)
        correction = corrected_school(school, "track10")
        _append_contributed_claim(
            corrected_acts, DerivationSchemas().registry, correction,
            correction["evidence_ids"][0], correction["contribution_id"],
        )
        selected_producers = (FINANCE_RULE, MEMBERSHIP_RULE, MEMBERSHIP_COUNT_RULE)
        saved_before = _save("staged-chain-before", acts, case, selected_producers)
        saved_after = _save("staged-chain-after", corrected_acts, case, selected_producers)
        before_publications = [row["finding"] for row in saved_before["publications"]]
        publications = [row["finding"] for row in saved_after["publications"]]
        finance_before = [finding for finding in before_publications if
                          {"role": "computation", "id": FINANCE_RULE, "version": "v1"} in finding.get("pins", [])]
        finance_rows = [finding for finding in publications if
                        {"role": "computation", "id": FINANCE_RULE, "version": "v1"} in finding.get("pins", [])]
        membership_before = [finding for finding in before_publications if
                             {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"} in finding.get("pins", [])]
        membership_rows = [finding for finding in publications if
                           {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"} in finding.get("pins", [])]
        count_rows = [finding for finding in publications if
                      {"role": "computation", "id": MEMBERSHIP_COUNT_RULE, "version": "v1"}
                      in finding.get("pins", [])]
        self.assertEqual((len(finance_rows), len(membership_rows), len(count_rows)), (3, 3, 3))
        self.assertEqual(set(saved_after["scope"]["selected_producer_ids"]),
                         {FINANCE_RULE, MEMBERSHIP_RULE, MEMBERSHIP_COUNT_RULE})
        self.assertEqual(set(saved_after["scope"]["selected_publication_ids"]),
                         {row["id"] for row in finance_rows + membership_rows + count_rows})
        self.assertTrue(saved_after["scope"]["other_run_publication_ids"])
        self.assertEqual(sorted(str(row["value"]) for row in count_rows), ["1", "1", "1"])

        before_source = {row["finding"]["id"]: row["finding"] for row in saved_before["evaluated_support"]}
        after_source = {row["finding"]["id"]: row["finding"] for row in saved_after["evaluated_support"]}
        self.assertNotIn(school["id"], after_source)
        self.assertEqual(after_source[correction["id"]]["value"], "demo.schooling.corrected-observation")
        self.assertEqual(before_source[school["id"]]["value"], "demo.schooling.same-observation")

        def finance_result(rows: list[dict[str, Any]], source_id: str) -> dict[str, Any]:
            return next(row for row in rows if any(pin.get("role") == "input" and pin.get("id") == source_id
                                                   for pin in row.get("pins", [])))

        shared_a_before = finance_result(finance_before, "demo.finding.track10.financing.0")
        shared_a_after = finance_result(finance_rows, "demo.finding.track10.financing.0")
        shared_b_before = finance_result(finance_before, "demo.finding.track10.financing.1")
        shared_b_after = finance_result(finance_rows, "demo.finding.track10.financing.1")
        independent_before = finance_result(finance_before, "demo.finding.track10.financing.2")
        independent_after = finance_result(finance_rows, "demo.finding.track10.financing.2")
        for before, after in ((shared_a_before, shared_a_after), (shared_b_before, shared_b_after)):
            self.assertEqual(after["value"], "demo.schooling.corrected-observation")
            self.assertIn(correction["id"], {pin.get("id") for pin in after["pins"] if pin.get("role") == "input"})
            self.assertNotIn(school["id"], {pin.get("id") for pin in after["pins"] if pin.get("role") == "input"})
            self.assertEqual(before["value"], "demo.schooling.same-observation")
        self.assertEqual(independent_before["value"], independent_after["value"])
        self.assertEqual(independent_before["pins"], independent_after["pins"])

        # Statement S1 reads its single admitted financing observation.
        s1_result_before = next(row for row in membership_before if any(
            pin.get("role") == "input" and pin.get("id") == shared_a_before["id"] for pin in row.get("pins", [])))
        s1_result_after = next(row for row in membership_rows if any(
            pin.get("role") == "input" and pin.get("id") == shared_a_after["id"] for pin in row.get("pins", [])))
        self.assertEqual(s1_result_before["value"], "true")
        self.assertEqual(s1_result_after["value"], "false")
        s2_before = next(row for row in membership_before if any(
            pin.get("id") == "demo.finding.track10.membership.1" for pin in row.get("pins", [])))
        s2_after = next(row for row in membership_rows if any(
            pin.get("id") == "demo.finding.track10.membership.1" for pin in row.get("pins", [])))
        self.assertEqual((s2_before["value"], s2_after["value"]), ("true", "false"))
        # Statement S3 consumes only the independent financing result; its
        # saved value and pins remain byte-identical across correction.
        s3_before = next(row for row in membership_before if any(
            pin.get("role") == "input" and pin.get("id") == independent_before["id"] for pin in row.get("pins", [])))
        s3_after = next(row for row in membership_rows if any(
            pin.get("role") == "input" and pin.get("id") == independent_after["id"] for pin in row.get("pins", [])))
        self.assertEqual(s3_before["value"], "true")
        self.assertEqual(s3_after["value"], "true")
        self.assertEqual(json.dumps(s3_before, sort_keys=True), json.dumps(s3_after, sort_keys=True))

        def source_ids(document: dict[str, Any], output: dict[str, Any]) -> set[str]:
            pub_map = {row["finding"]["id"]: row["finding"] for row in document["publications"]}
            supported = {row["finding"]["id"] for row in document["evaluated_support"]}
            todo, visited, result = [output["id"]], set(), set()
            while todo:
                current = todo.pop()
                if current in visited:
                    continue
                visited.add(current)
                for pin in pub_map[current].get("pins", []):
                    if pin.get("role") != "input":
                        continue
                    if pin["id"] in supported:
                        result.add(pin["id"])
                    elif pin["id"] in pub_map:
                        todo.append(pin["id"])
            return result

        expected_support = {
            "demo.finding.track10.membership.0": {"demo.finding.track10.membership.0", "demo.finding.track10.financing.0", correction["id"]},
            "demo.finding.track10.membership.1": {"demo.finding.track10.membership.1", "demo.finding.track10.financing.1", correction["id"]},
            "demo.finding.track10.membership.2": {"demo.finding.track10.membership.2", "demo.finding.track10.financing.2", "demo.finding.track10.school.independent"},
        }
        for input_id, expected in expected_support.items():
            result = next(row for row in membership_rows if any(pin.get("id") == input_id for pin in row.get("pins", [])))
            self.assertEqual(source_ids(saved_after, result), expected)
            if input_id.endswith(".2"):
                before_result = next(row for row in membership_before if any(
                    pin.get("id") == input_id for pin in row.get("pins", [])))
                self.assertEqual(source_ids(saved_before, before_result), expected)
                support_before = {row["finding"]["id"]: row for row in saved_before["evaluated_support"]}
                support_after = {row["finding"]["id"]: row for row in saved_after["evaluated_support"]}
                self.assertEqual({key: support_before[key] for key in expected},
                                 {key: support_after[key] for key in expected})

    def test_equal_valued_situations_are_collected_with_exact_support(self) -> None:
        case, acts, _school = _chain(equal_pair=True)
        saved = _save("equal-valued-two-situations", acts, case,
                      (FINANCE_RULE, MEMBERSHIP_RULE, MEMBERSHIP_COUNT_RULE),
                      experiment_metadata={"kind": "application-capability-experiment",
                                           "capability": "mixed-period student-loan treatment",
                                           "status": "unadopted",
                                           "basis": "Track 10 charter experiment scope"})
        pubs = [row["finding"] for row in saved["publications"]]
        finance = [row for row in pubs if {"role": "computation", "id": FINANCE_RULE, "version": "v1"}
                   in row.get("pins", [])]
        membership = [row for row in pubs if {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"}
                      in row.get("pins", [])]
        self.assertEqual((len(finance), len(membership)), (5, 3))
        s1 = next(row for row in membership if any(pin.get("id") == "demo.finding.track10.membership.0"
                                                   for pin in row.get("pins", [])))
        finance_ids = {row["id"] for row in finance if any(pin.get("id") in {
            "demo.finding.track10.financing.0", "demo.finding.track10.financing.1"
        } for pin in row.get("pins", []))}
        self.assertEqual({pin["id"] for pin in s1["pins"] if pin.get("role") == "input"},
                         {"demo.finding.track10.membership.0", *finance_ids})
        self.assertEqual(s1["value"], "true")
        self.assertEqual({row["fact"]["bindings"]["period"] for row in saved["evaluated_support"]
                          if row["finding"]["id"] in {"demo.finding.track10.school.shared",
                                                        "demo.finding.track10.school.independent"}},
                         {"2024", "2025"})
        self.assertEqual(saved["experiment_metadata"]["status"], "unadopted")
        self.assertEqual(saved["experiment_metadata"]["capability"], "mixed-period student-loan treatment")
        self.assertNotIn("application-capability-experiment",
                         {row.get("artifact_id") for row in saved["dispositions"]})
        support = {row["finding"]["id"]: row for row in saved["evaluated_support"]}
        self.assertEqual({support[key]["finding"]["value"] for key in (
            "demo.finding.track10.financing.0", "demo.finding.track10.financing.1")},
            {"demo.financing.observed"})
        bindings = {tuple(sorted(support[key]["fact"]["bindings"].items())) for key in (
            "demo.finding.track10.financing.0", "demo.finding.track10.financing.1")}
        self.assertEqual(bindings, {
            tuple(sorted((("borrowing", "demo.track8.borrowing.a"), ("situation", "demo.sli.schooling.shared"),
                          ("period", "2024"), ("institution", "demo.sli.schooling.institution.shared"),
                          ("programme", "demo.sli.schooling.programme.shared")))),
            tuple(sorted((("borrowing", "demo.track8.borrowing.a"), ("situation", "demo.sli.schooling.independent"),
                          ("period", "2025"), ("institution", "demo.sli.schooling.institution.independent"),
                          ("programme", "demo.sli.schooling.programme.independent")))),
        })
        school_rows = {row["finding"]["id"]: row for row in saved["evaluated_support"]
                       if row["finding"]["id"] in {"demo.finding.track10.school.shared",
                                                     "demo.finding.track10.school.independent"}}
        self.assertEqual({row["finding"]["value"] for row in school_rows.values()},
                         {"demo.schooling.same-observation"})
        self.assertEqual({tuple(sorted(row["fact"]["bindings"].items())) for row in school_rows.values()}, {
            tuple(sorted((("situation", "demo.sli.schooling.shared"), ("period", "2024"),
                          ("institution", "demo.sli.schooling.institution.shared"),
                          ("programme", "demo.sli.schooling.programme.shared")))),
            tuple(sorted((("situation", "demo.sli.schooling.independent"), ("period", "2025"),
                          ("institution", "demo.sli.schooling.institution.independent"),
                          ("programme", "demo.sli.schooling.programme.independent")))),
        })
        count_only = _save("count-only-selection", acts, case, (MEMBERSHIP_COUNT_RULE,))
        selected_ids = set(count_only["scope"]["selected_publication_ids"])
        required_ids = set(count_only["scope"]["required_support_publication_ids"])
        self.assertTrue(selected_ids)
        self.assertTrue(required_ids)
        self.assertTrue(all(any(pin.get("id") in required_ids for pin in row["finding"].get("pins", []))
                            for row in count_only["publications"] if row["finding"]["id"] in selected_ids))
        required_finance_ids = {row["finding"]["id"] for row in count_only["publications"]
                                if {"role": "computation", "id": FINANCE_RULE, "version": "v1"}
                                in row["finding"].get("pins", [])}
        self.assertTrue(required_finance_ids)
        self.assertTrue(required_finance_ids.issubset(required_ids))
        self.assertTrue(any(any(pin.get("id") in required_finance_ids for pin in row["finding"].get("pins", []))
                            for row in count_only["publications"]
                            if {"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"}
                            in row["finding"].get("pins", [])))
        self.assertTrue(required_ids.isdisjoint(set(count_only["scope"]["other_run_publication_ids"])))

    def test_differing_values_block_required_consumer_with_recorded_missing_inputs(self) -> None:
        case, acts, school = _chain(equal_pair=True)
        corrected = copy.deepcopy(acts)
        claim = corrected_school(school, "track10")
        _append_contributed_claim(corrected, DerivationSchemas().registry, claim,
                                  claim["evidence_ids"][0], claim["contribution_id"])
        saved = _save("differing-finance-values-block", corrected, case,
                      (FINANCE_RULE, MEMBERSHIP_RULE, MEMBERSHIP_COUNT_RULE))
        blocked = [row for row in saved["dispositions"]
                   if row.get("disposition") == "blocked"
                   and row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(len(blocked), 2)
        symbols = {row["symbol"] for row in blocked}
        self.assertTrue(any("borrowing=demo.track8.borrowing.a" in symbol for symbol in symbols))
        self.assertTrue(any("borrowing=demo.track8.borrowing.b" in symbol for symbol in symbols))
        self.assertEqual(len(symbols), 2)
        source_by_id = {row["finding"]["id"]: row for row in saved["evaluated_support"]}
        finance_sources = [row for row in saved["evaluated_support"]
                           if row["fact"].get("fact_type_id") == FINANCE]
        for row in blocked:
            subject_pins = {pin["id"] for pin in row.get("pins", []) if pin.get("role") == "input"}
            self.assertEqual(len(subject_pins), 1)
            subject_id = next(iter(subject_pins))
            subject = source_by_id[subject_id]
            borrowing = subject["fact"]["bindings"]["borrowing"]
            expected_missing_for_subject = {source["fact"]["fact_id"] for source in finance_sources
                                             if source["fact"]["bindings"].get("borrowing") == borrowing}
            self.assertEqual(len(expected_missing_for_subject), 2)
            self.assertEqual(set(row.get("missing", [])), expected_missing_for_subject)
            self.assertTrue(all(item.startswith(FINANCE + "|") for item in expected_missing_for_subject))
            self.assertEqual({pin.get("role") for pin in row.get("pins", [])}, {"adoption", "input"})
        recorded = [row for row in saved["recorded_blocked_dependencies"]
                    if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(recorded, blocked)
        self.assertEqual({row["symbol"] for row in recorded}, symbols)
        self.assertFalse(any(item.get("owner", {}).get("artifact_id") == MEMBERSHIP_RULE
                             for item in saved["unresolved_support"]))
        self.assertTrue(all(any(row["finding"]["id"] == pin["id"]
                                for row in saved["evaluated_support"])
                            for disposition in blocked for pin in disposition["pins"]
                            if pin.get("role") == "input"))
        tampered = json.loads(dumps(saved))
        target = next(row for row in tampered["recorded_blocked_dependencies"]
                      if row.get("artifact_id") == MEMBERSHIP_RULE)
        target["symbol"] = "demo.rule.sli.track10.statement-borrowing-observation|wrong-subject"
        with self.assertRaises(SavedEvidenceError):
            loads(json.dumps(tampered))


    def test_statement_link_publications_reopen_with_exact_source_support(self) -> None:
        case, before, corrected, retracted = _prototype_case()
        saved_before = _save("before", before, case)
        saved_after = _save("after", corrected, case)

        before_ids = {row["finding"]["id"] for row in saved_before["evaluated_support"]}
        after_ids = {row["finding"]["id"] for row in saved_after["evaluated_support"]}
        self.assertIn(retracted, before_ids)
        self.assertNotIn(retracted, after_ids)
        self.assertTrue(saved_after["publications"])
        self.assertTrue(saved_after["dispositions"])
        self.assertTrue(all(row["fact"]["bindings"] for row in saved_after["evaluated_support"]))
        route = next(row["finding"] for row in saved_after["publications"]
                     if any(pin.get("id") == linker() for pin in row["finding"].get("pins", [])))
        self.assertTrue(route["value"])
        direct_input_ids = {pin["id"] for pin in route["pins"] if pin.get("role") == "input"}
        self.assertTrue(direct_input_ids)
        # The saved transitive source support retains the corrected current
        # link rows and their actual values; context was not promoted to support.
        saved_findings = {row["finding"]["id"]: row["finding"] for row in saved_after["evaluated_support"]}
        self.assertIn("demo.finding.track8.statement-borrowing.s1.b", saved_findings)
        self.assertEqual(saved_findings["demo.finding.track8.statement-borrowing.s1.b"]["value"], {})

    def test_missing_support_and_cross_run_publication_are_refused(self) -> None:
        case, _before, corrected, _retracted = _prototype_case()
        saved = _save("negative", corrected, case)
        altered = json.loads(dumps(saved))
        altered["evaluated_support"].pop()
        with self.assertRaises(SavedEvidenceError):
            loads(json.dumps(altered))

        altered = json.loads(dumps(saved))
        altered["provenance"]["run_id"] = "demo.track10.other-run"
        with self.assertRaises(SavedEvidenceError):
            loads(json.dumps(altered))



if __name__ == "__main__":
    unittest.main()
