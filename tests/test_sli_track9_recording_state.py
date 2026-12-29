"""Track 9 test-only account prototype for unresolved SLI relationships.

This is an experimental answer mapper, not a production schooling or financing
producer. It probes whether an addressable account with explicit knownness can
survive existing contribution admission and act-log recovery without putting a
borrower into its identity.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas, workspace_registry
from packages.tax.loader import install_domain_scoped_supersession
from packages.derivation.presentation_projection import PresentationModelError
from packages.kernel.act_log import ActLog
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from tests.helpers.sli_reader_slice import run_reader
from tests.helpers.sli_reader_surface import (
    ACCOUNT_CONTRIBUTION_ID as CONTRIBUTION_ID,
    ACCOUNT_EVIDENCE_ID as EVIDENCE_ID,
    ACCOUNT_FINDING_ID as FINDING_ID,
    ACCOUNT_ID,
    ACCOUNT_TYPE,
    account_fact_id as _fact_id,
    account_fact_type as _fact_type,
    account_finding as _finding,
    append_account_answer as _append_account_answer,
    map_test_answer as _map_test_answer,
    prepare_case,
    track6b_generator,
)
from tests.helpers.view_model import build_view_model
from tests.support import act, demo_entity, demo_evidence


class UnresolvedAccountRecovery(unittest.TestCase):
    def test_unknown_referents_remain_a_current_addressable_account_after_reopen(self) -> None:
        with tempfile.TemporaryDirectory(prefix="track9-account-") as directory:
            root = Path(directory)
            schemas = DerivationSchemas()
            registry = install_domain_scoped_supersession(workspace_registry())
            acts = [
                act(0, "bundle-adoption", {"bundle": {
                    "schema": "bundle.v1",
                    "id": "demo.sli.relationship-prototype",
                    "version": "v1",
                    "label": "Synthetic test-only relationship account declarations",
                    "fact_types": [_fact_type()],
                }}),
                act(1, "entity-introduced", {"entity": demo_entity(
                    ACCOUNT_ID, "Synthetic account address", "demo.sli-relationship-account"
                )}),
                act(2, "evidence-submitted", {"evidence": demo_evidence(
                    EVIDENCE_ID, "Synthetic unresolved relationship answer", {"claim": "unknown connection"}
                )}),
            ]
            base = project(tuple(acts), schemas.registry)
            contribution_act = act(3, "contribution", {"contribution": {
                "schema": "contribution.v1",
                "id": CONTRIBUTION_ID,
                "evidence_id": EVIDENCE_ID,
                "content": {"mode": "manual-entry", "synthetic": True},
            }})
            ordinary_answer = {
                "borrowing_identity": "unknown",
                "schooling_fact": "missing",
                "statement_scope": "unknown",
                "supplied_claim": "synthetic answer supplied; connection not identified",
                "borrowing_reference": None,
                "schooling_reference": None,
                "statement_reference": None,
            }
            value = _map_test_answer(ordinary_answer)
            assertion = act(4, "assertion", {"finding": _finding(FINDING_ID, CONTRIBUTION_ID, value)})
            admitted = apply_contribution_batch(
                base,
                contribution_act=contribution_act,
                successor_acts=[assertion],
                registry=schemas.registry,
                record_id="demo.contribution-record.sli.account-a",
            )
            self.assertEqual(admitted.terminal_record["phase"], "completed")
            self.assertEqual(admitted.asserted[0]["fact_id"], _fact_id())

            log = ActLog(root / "workspace", registry)
            for item in [*acts, contribution_act, assertion]:
                log.append(item, expected_revision=item["committed_against"])
            recovered_acts = ActLog(root / "workspace", workspace_registry(), read_only=True).read().acts
            self.assertEqual(len(recovered_acts), 5)
            # Recovery uses a fresh registry/projection and only the reopened
            # act log, not the contribution result or original value object.
            reopened_schemas = DerivationSchemas()
            recovered = project(recovered_acts, reopened_schemas.registry)
            currency = compute_currency(recovered)
            current = recovered.findings[FINDING_ID]
            self.assertIn(FINDING_ID, currency.current_finding_ids)
            self.assertEqual(current["fact_id"], _fact_id())
            self.assertEqual(current["value"], value)
            self.assertNotIn("borrowing", current["fact_id"])
            self.assertIsNone(current["value"]["borrowing_reference"])
            self.assertEqual(current["evidence_ids"], [EVIDENCE_ID])

    # Seals and admits a changed copy of the whole core package, so its cost is the package's.
    @pytest.mark.live
    def test_account_reference_reaches_neutral_consumer_and_writer_records_disposition(self) -> None:
        """Exercise one neutral account output through package admission and recovery.

        The temporary v1 rule reads one declared status field from the account
        subject. Both runners compute it and the disposition records its exact
        source pin. The presentation sections do not copy this unbound neutral
        publication; no real-world join or tax consequence is established.
        """
        repo_root = Path(__file__).resolve().parent.parent
        output_root = repo_root / "temp" / "track9"
        output_root.mkdir(parents=True, exist_ok=True)
        generator = track6b_generator()

        original_members = generator._package_members
        original_seal = generator._seal_disposable_reader_package
        account_bundle = {
            "schema": "bundle.v1",
            "id": "demo.sli.track9.account-vocabulary",
            "version": "v1",
            "label": "Synthetic Track 9 relationship account declaration",
            "fact_types": [_fact_type()],
        }
        account_rule = generator._reader_rule(
            "demo.rule.sli.track9.account-state",
            "demo.sli.track9.account-evidence",
            subject=ACCOUNT_TYPE,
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
            package["input_bindings"].append({
                "symbol": ACCOUNT_TYPE,
                "fact_type": {"id": ACCOUNT_TYPE, "version": "v1"},
                "mode": "required",
            })
            package_path.write_bytes(generator._bytes(package))
            return original_seal(surface)

        generator._package_members = extended_members
        generator._seal_disposable_reader_package = seal_with_account_binding
        try:
            case = prepare_case(generator, "ordinary", output_root)
        finally:
            generator._package_members = original_members
            generator._seal_disposable_reader_package = original_seal
        surface = case.surface

        # The account rule reads only this account. The ordinary return is not
        # an input, and replaying it through the log is what blew the budget.
        acts = _append_account_answer(generator, [json.loads(json.dumps(surface.adoption))])

        with tempfile.TemporaryDirectory(prefix="track9-saved-workspace-") as raw_workspace:
            workspace = Path(raw_workspace)
            log = ActLog(workspace / "authoritative", install_domain_scoped_supersession(workspace_registry()))
            for item in acts:
                log.append(item, expected_revision=item["committed_against"])
            reopened_log = ActLog(workspace / "authoritative", workspace_registry(), read_only=True)
            recovered_acts = reopened_log.read().acts
            # The reader runs from the reopened acts only.
            outcome = run_reader(
                case.package, case.validation, list(recovered_acts),
                "demo.track9.account-saved-reader", subject_id=generator.USER,
            )
            exact_symbol = f"demo.sli.track9.account-evidence|{_fact_id()}"
            account_finding = next(
                publication.finding for publication in outcome.forward.publications
                if publication.finding.get("symbol") == exact_symbol
            )
            reference_finding = next(
                publication.finding for publication in outcome.reference.publications
                if publication.finding.get("symbol") == exact_symbol
            )
            self.assertEqual(account_finding, reference_finding)
            self.assertEqual(account_finding["value"], "unknown")
            account_input_pins = {pin["id"] for pin in account_finding["pins"] if pin.get("role") == "input"}
            self.assertEqual(account_input_pins, {FINDING_ID})
            self.assertIn(
                {"id": account_rule["id"], "role": "computation", "version": account_rule["version"]},
                account_finding["pins"],
            )
            saved_disposition = next(
                row for row in outcome.forward.dispositions if row.get("artifact_id") == account_rule["id"]
            )
            self.assertEqual(saved_disposition["disposition"], "published")
            self.assertEqual(saved_disposition["symbol"], exact_symbol)
            self.assertIn(
                {"id": FINDING_ID, "origin": "assertion", "role": "input", "version": "v1"},
                saved_disposition["pins"],
            )
            self.assertNotIn("value", saved_disposition)
            sections = build_view_model(outcome)["sections"]
            self.assertFalse(any("demo.sli.track9.account-evidence" in json.dumps(section) for section in sections))

    @pytest.mark.live  # rule-slice case: 2.3 s per call on CI runners; runs in verify
    def test_field_binding_attempts_retain_exact_suffix_and_base_failures(self) -> None:
        """Record the two attempted field-binding routes for this subject rule."""
        repo_root = Path(__file__).resolve().parent.parent
        output_root = repo_root / "temp" / "track9" / "field-binding-attempts"

        for binding_kind in ("suffixed", "base"):
            with self.subTest(binding_kind=binding_kind):
                generator = track6b_generator()
                original_members = generator._package_members
                original_seal = generator._seal_disposable_reader_package
                account_bundle = {
                    "schema": "bundle.v1", "id": "demo.sli.track9.account-vocabulary", "version": "v1",
                    "label": "Synthetic Track 9 relationship account declaration", "fact_types": [_fact_type()],
                }
                account_rule = generator._reader_rule(
                    "demo.rule.sli.track9.account-state", "demo.sli.track9.account-evidence",
                    subject=ACCOUNT_TYPE,
                    value={"op": "ref", "name": ACCOUNT_TYPE, "field": "borrowing_identity"},
                )
                field = {
                    "schema": "form-field.v1", "id": "demo.sli.track9.account-state-field", "version": "v1",
                    "form": {"authority": "demo", "form_id": "relationship-prototype", "tax_year": 2025, "jurisdiction": "demo"},
                    "line": "account-state", "label": "Synthetic account state",
                    "description": "Test-only neutral field binding probe.",
                    "binds_symbol": (
                        f"demo.sli.track9.account-evidence|{_fact_id()}"
                        if binding_kind == "suffixed" else "demo.sli.track9.account-evidence"
                    ),
                    "dispositions": {
                        "published_value": {"render": "unknown", "explain": "Synthetic status."},
                        "computed_zero": {"render": "0", "explain": "No amount."},
                        "closure_backed_zero": {"render": "0", "explain": "No amount."},
                        "blocked": {"render": "", "explain": "No status.", "codes": ["DEPENDENCY_ABSENT", "DEPENDENCY_INVALID"]},
                        "guard_inapplicable": {"render": "", "explain": "Neutral rule inapplicable."},
                    },
                }

                def extended_members() -> tuple[list[tuple[dict[str, Any], str]], list[dict[str, str]]]:
                    members, entrypoints = original_members()
                    members.extend(((account_bundle, "fact-type-bundle"), (account_rule, "computation"), (field, "form-field")))
                    entrypoints.extend({"id": citizen["id"], "version": citizen["version"]} for citizen, _ in members[-3:])
                    return members, entrypoints

                def seal_with_account_binding(surface: Any) -> Any:
                    package_path = surface.members / generator.PACKAGE_FILE
                    package = json.loads(package_path.read_text("utf-8"))
                    package["input_bindings"].append({
                        "symbol": ACCOUNT_TYPE, "fact_type": {"id": ACCOUNT_TYPE, "version": "v1"}, "mode": "required",
                    })
                    package_path.write_bytes(generator._bytes(package))
                    return original_seal(surface)

                generator._package_members = extended_members
                generator._seal_disposable_reader_package = seal_with_account_binding
                try:
                    variant_root = output_root / binding_kind
                    variant_root.mkdir(parents=True, exist_ok=True)
                    case = prepare_case(generator, "ordinary", variant_root)
                except RuntimeError as exc:
                    self.assertEqual(binding_kind, "suffixed")
                    self.assertIn("FORM_FIELD_BINDING_MISSING", str(exc))
                    self.assertIn(field["binds_symbol"], str(exc))
                    continue
                finally:
                    generator._package_members = original_members
                    generator._seal_disposable_reader_package = original_seal

                self.assertEqual(binding_kind, "base")
                acts = _append_account_answer(generator, case.acts)
                outcome = run_reader(
                    case.package, case.validation, acts,
                    "demo.track9.account.base-field-attempt", subject_id=generator.USER,
                )
                with self.assertRaises(PresentationModelError) as raised:
                    build_view_model(outcome)
                self.assertIn("missing or ambiguous disposition join", str(raised.exception))
                self.assertIn("'demo.sli.track9.account-evidence': 0 row(s)", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
