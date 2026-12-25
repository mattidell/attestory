"""Increment A focused tests: Form 1099-K content contracts, core v1 adoption, and family version threading.

Validates:
1. The 7 Form 1099-K content citizens validate against their published schemas.
2. package.core-calculations.v1.json passes validate_package with zero issues.
3. published-packages.v1.json and demo release v1 match and contain all citizen checksums.
4. f1099k_family_version_from_package extracts "v1" from a v1-family package and "v2" from core v1.
5. f1099k_family_version_for_workspace extracts "v1" for unadopted workspaces and "v2" for core v1 workspaces.
6. record_f1099k_statement_durably and record_f1099k_no_statements_durably resolve the family version
   from the workspace's adopted package automatically when family_version is None, preserving
   FAMILY_VERSION = "v1" without hard-coding "v2".
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    load_published_citizen_checksums,
    package_instance_checksum,
    validate_package,
)
from packages.kernel.act_log import ActLog
from packages.tax.f1099k_statement_recording import (
    FAMILY_ID,
    FAMILY_VERSION,
    F1099KAdoptionResolutionError,
    f1099k_family_version_for_workspace,
    f1099k_family_version_from_package,
    record_f1099k_no_statements_durably,
    record_f1099k_statement_durably,
)
from packages.tax.loader import TAX_CONTENT_DIR, tax_registry
from tests import core_v1
from tests.support import act


class F1099KContentSuccessorsIncrementATests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = tax_registry()
        self.content_dir = TAX_CONTENT_DIR
        self.temp = TemporaryDirectory(prefix="f1099k-inc-a-")
        self.addCleanup(self.temp.cleanup)

    def test_content_successors_schema_validation(self) -> None:
        """All 7 Form 1099-K content citizens validate cleanly against their schemas."""
        cases = [
            ("family.f1099k.json", "source-family.v1"),
            ("closure-mapping.f1099k.json", "source-closure-mapping.v1"),
            ("rule.f1099k-box1a-subtotal.json", "rule-artifact.v1"),
            ("rule.f1099k-statement-loss-reason.json", "rule-artifact.v1"),
            ("rule.schedule1-top-entry.json", "rule-artifact.v1"),
            ("rule.attachment.schedule-1.json", "attachment-rule.v1"),
            ("rule.f1099k-unresolved.json", "rule-artifact.v1"),
        ]
        for filename, expected_schema in cases:
            file_path = core_v1.content_path(filename)
            self.assertTrue(file_path.exists(), f"File {filename} must exist")
            data = json.loads(file_path.read_text("utf-8"))
            self.assertEqual(data.get("schema"), expected_schema)
            self.assertEqual(data.get("version"), core_v1.member_version(data["id"]))
            self.registry.validate(expected_schema, data)

        # Inspect specific contract points
        family_v2 = core_v1.load_content("family.f1099k.json")
        self.assertEqual(
            family_v2.get("authorizes_subtotal"),
            "tax.us.2025.f1099k.box1a-subtotal",
        )
        self.assertIn("members", family_v2.get("closure_claim", {}))

        mapping = core_v1.load_content("closure-mapping.f1099k.json")
        self.assertEqual(mapping.get("family", {}).get("id"), "tax.us.2025.f1099k")
        self.assertEqual(mapping.get("family", {}).get("version"), "v2")
        self.assertEqual(mapping.get("admits_symbol"), "tax.us.2025.f1099k.box1a-subtotal")

        subtotal_rule = core_v1.load_content("rule.f1099k-box1a-subtotal.json")
        self.assertEqual(subtotal_rule.get("publishes"), "tax.us.2025.f1099k.box1a-subtotal")

        reason = core_v1.load_content("rule.f1099k-statement-loss-reason.json")
        self.assertEqual(reason.get("publishes"), "tax.us.2025.f1099k.statement-loss-reason")
        self.assertNotIn("shared_key_count", json.dumps(reason))

        top_entry = core_v1.load_content("rule.schedule1-top-entry.json")
        self.assertEqual(top_entry.get("publishes"), "tax.us.2025.schedule1.top-entry")
        path0 = top_entry.get("selection", {}).get("paths", [])[0]
        self.assertEqual(path0.get("when", {}).get("op"), "require_closed")
        self.assertEqual(path0.get("when", {}).get("source_set"), "tax.us.2025.f1099k")
        self.assertEqual([read["symbol"] for read in path0["reads_subject_results"]], ["tax.us.2025.f1099k.top-entry-amount"])

        unres = core_v1.load_content("rule.f1099k-unresolved.json")
        self.assertEqual(unres.get("publishes"), "tax.us.2025.f1099k.unresolved")

        attachment = core_v1.load_content("rule.attachment.schedule-1.json")
        item = next(i for i in attachment.get("itemizations", []) if i.get("part_id") == "sch1-top-entry-f1099k")
        self.assertEqual(item.get("authority", {}).get("source_family", {}).get("version"), "v2")
        self.assertEqual(item.get("tie_out", {}).get("line_symbol"), "tax.us.2025.f1099k.box1a-subtotal")
        self.assertIn("tax.us.2025.schedule1.top-entry", attachment.get("requirement", {}).get("subtotals", []))

    @pytest.mark.live  # Validates the whole core v1 package against the content corpus.
    def test_core_v1_validation_and_release(self) -> None:
        """package.core-calculations.v1 validates against all members with 0 issues."""
        corpus: dict[tuple[str, str], dict[str, Any]] = {}
        for path in self.content_dir.glob("*.json"):
            if path.name.startswith(("published-packages", "package.")):
                continue
            try:
                data = json.loads(path.read_text("utf-8"))
                if isinstance(data, dict) and "id" in data and "version" in data:
                    corpus[(data["id"], data["version"])] = data
            except Exception:
                pass

        pkg_data = core_v1.package()
        manifest_path = core_v1.REGISTRY
        checksums = load_published_citizen_checksums(manifest_path)
        schemas = DerivationSchemas()

        result = validate_package(pkg_data, corpus, schemas, checksums)
        self.assertTrue(result.ok, f"Core v1 package validation issues: {result.issues}")
        self.assertEqual(len(result.issues), 0)

        # Confirm package checksum matches canonical instance checksum
        self.assertEqual(pkg_data["package_checksum"], package_instance_checksum(pkg_data))

        # Release v1 references published-packages.v1.json SHA-256
        release_data = json.loads(core_v1.RELEASE.read_text("utf-8"))
        manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        self.assertEqual(release_data["package_registry_sha256"], manifest_sha)

    def test_f1099k_family_version_from_package(self) -> None:
        """f1099k_family_version_from_package correctly inspects packages."""
        synthetic_v1_pkg = {
            "members": [
                {"id": FAMILY_ID, "role": "source-family", "version": "v1"},
            ]
        }
        v1_pkg_path = Path(self.temp.name) / "synthetic-v1-family-package.json"
        v1_pkg_path.write_text(json.dumps(synthetic_v1_pkg), encoding="utf-8")

        self.assertEqual(f1099k_family_version_from_package(v1_pkg_path), "v1")
        self.assertEqual(f1099k_family_version_from_package(str(v1_pkg_path)), "v1")
        self.assertEqual(f1099k_family_version_from_package(synthetic_v1_pkg), "v1")

        self.assertEqual(f1099k_family_version_from_package(core_v1.PACKAGE), "v2")
        self.assertEqual(f1099k_family_version_from_package(str(core_v1.PACKAGE)), "v2")
        self.assertEqual(f1099k_family_version_from_package(core_v1.package()), "v2")

        # Fallback to module constant on empty or non-1099-K package
        self.assertEqual(f1099k_family_version_from_package({}), FAMILY_VERSION)
        self.assertEqual(FAMILY_VERSION, "v1")

    def _adopt_package(
        self,
        log: ActLog,
        *,
        actor: str = "demo.taxpayer",
        scope: dict[str, str] | None = None,
        revision: int = 1,
        supersedes: str | None = None,
        corrupt_release: bool = False,
    ) -> dict[str, Any]:
        payload = core_v1.adoption_payload(
            revision=revision,
            scope=scope or {"jurisdiction": "us", "year": "2025"},
            note="demo.f1099k.adopt-core-v1",
        )
        if corrupt_release:
            payload["release"]["checksum"] = "0" * 64
        if supersedes is not None:
            payload["supersedes"] = supersedes
        current_rev = log.read().revision
        item = act(
            current_rev,
            "package-adoption",
            payload,
        )
        item["actor"] = actor
        item["committed_against"] = current_rev
        log.append(item, expected_revision=current_rev)
        return item

    @pytest.mark.live  # Adopts a published package and records a durable Form 1099-K statement.
    def test_f1099k_family_version_for_workspace_and_recording(self) -> None:
        """Writers automatically resolve family_version from adopted package without hard-coding."""
        log_path = Path(self.temp.name) / "workspace_v1"
        log = ActLog(log_path, self.registry)

        # Before any package adoption, defaults to "v1"
        self.assertEqual(f1099k_family_version_for_workspace(log, actor="demo.taxpayer"), "v1")

        # Adopt core v1 package (which declares family.f1099k v2)
        self._adopt_package(log)
        self.assertEqual(f1099k_family_version_for_workspace(log, actor="demo.taxpayer"), "v2")

        # Record a statement without passing family_version -> writes with "v2"
        res = record_f1099k_statement_durably(
            log,
            self.registry,
            submission_id="sub.001",
            payer_id="demo.payer.1",
            payer_label="Payer One",
            statement_ref="stmt.001",
            statement_label="Statement 1",
            box1a=1000.0,
            box4=0.0,
            evidence_id="ev.001",
            actor="demo.taxpayer",
            at="2026-04-15T12:00:00Z",
            expected_revision=log.read().revision,
        )
        self.assertGreater(res["revision"], 0)

        # Verify acts written into log for FAMILY_ID have family version "v2"
        acts = log.read().acts
        genesis_acts = [
            a for a in acts
            if a.get("kind") == "horizon-genesis" and a["payload"]["family"]["id"] == FAMILY_ID
        ]
        self.assertEqual(len(genesis_acts), 1)
        self.assertEqual(genesis_acts[0]["payload"]["family"]["version"], "v2")

        transition_acts = [
            a for a in acts
            if a.get("kind") == "member-transition" and a["payload"]["family"]["id"] == FAMILY_ID
        ]
        self.assertEqual(len(transition_acts), 1)
        self.assertEqual(transition_acts[0]["payload"]["family"]["version"], "v2")

    @pytest.mark.live  # Adopts a published package and records a durable Form 1099-K statement.
    def test_record_no_statements_family_version_threading(self) -> None:
        """record_f1099k_no_statements_durably resolves family version from workspace."""
        log_path = Path(self.temp.name) / "workspace_no_stmt"
        log = ActLog(log_path, self.registry)

        self._adopt_package(log)
        res = record_f1099k_no_statements_durably(
            log,
            self.registry,
            submission_id="sub.none.001",
            evidence_id="ev.none.001",
            actor="demo.taxpayer",
            at="2026-04-15T12:00:00Z",
            expected_revision=log.read().revision,
        )
        self.assertGreater(res["revision"], 0)

        acts = log.read().acts
        genesis_acts = [a for a in acts if a.get("kind") == "horizon-genesis"]
        self.assertEqual(len(genesis_acts), 1)
        self.assertEqual(genesis_acts[0]["payload"]["family"]["version"], "v2")

    @pytest.mark.live  # Adopts a published package and records a durable Form 1099-K statement.
    def test_adoption_by_other_actor_preserves_v1(self) -> None:
        """Adoption by another actor does not select for current actor, keeping v1."""
        log_path = Path(self.temp.name) / "workspace_other_actor"
        log = ActLog(log_path, self.registry)

        self._adopt_package(log, actor="other.taxpayer")
        # For demo.taxpayer, there is no adoption in scope -> v1
        self.assertEqual(f1099k_family_version_for_workspace(log, actor="demo.taxpayer"), "v1")

        # Recording for demo.taxpayer writes with v1
        res = record_f1099k_statement_durably(
            log,
            self.registry,
            submission_id="sub.actor.001",
            payer_id="demo.payer.actor",
            payer_label="Payer Actor",
            statement_ref="stmt.actor.001",
            statement_label="Statement Actor",
            box1a=750.0,
            box4=0.0,
            evidence_id="ev.actor.001",
            actor="demo.taxpayer",
            at="2026-04-15T12:00:00Z",
            expected_revision=log.read().revision,
        )
        self.assertGreater(res["revision"], 0)
        acts = log.read().acts
        genesis_acts = [
            a for a in acts
            if a.get("kind") == "horizon-genesis" and a["payload"]["family"]["id"] == FAMILY_ID
        ]
        self.assertEqual(len(genesis_acts), 1)
        self.assertEqual(genesis_acts[0]["payload"]["family"]["version"], "v1")

    @pytest.mark.live  # Adopts a published package and resolves the family version from that adoption.
    def test_adoption_by_other_scope_preserves_v1(self) -> None:
        """Adoption for another scope (e.g. tax year 2024) preserves v1 for 2025."""
        log_path = Path(self.temp.name) / "workspace_other_scope"
        log = ActLog(log_path, self.registry)

        self._adopt_package(log, scope={"jurisdiction": "us", "year": "2024"})
        self.assertEqual(f1099k_family_version_for_workspace(log, actor="demo.taxpayer", tax_year="2025"), "v1")

    @pytest.mark.live  # Adopts successive published packages and resolves the active family version.
    def test_superseded_adoption_selects_active(self) -> None:
        """A superseded adoption yields to the superseding act."""
        log_path = Path(self.temp.name) / "workspace_superseded"
        log = ActLog(log_path, self.registry)

        # First adopt with corrupt release (revision 1) -> unresolvable
        act1 = self._adopt_package(log, revision=1, corrupt_release=True)
        with self.assertRaises(F1099KAdoptionResolutionError):
            f1099k_family_version_for_workspace(log, actor="demo.taxpayer")

        # Supersede with valid core v1 adoption (revision 2) -> resolves to v2
        act2 = self._adopt_package(log, revision=2, supersedes=act1["act_id"])
        self.assertEqual(f1099k_family_version_for_workspace(log, actor="demo.taxpayer"), "v2")

        # Supersede with another corrupt adoption (revision 3) -> active act fails resolution
        self._adopt_package(log, revision=3, supersedes=act2["act_id"], corrupt_release=True)
        with self.assertRaises(F1099KAdoptionResolutionError):
            f1099k_family_version_for_workspace(log, actor="demo.taxpayer")

    @pytest.mark.live  # Adopts a published package and refuses an unresolvable release.
    def test_unresolvable_adoption_raises_error(self) -> None:
        """When an adoption exists in scope but cannot be resolved, refuse with named error."""
        log_path = Path(self.temp.name) / "workspace_unresolvable"
        log = ActLog(log_path, self.registry)

        # Adopt with corrupt release checksum
        self._adopt_package(log, corrupt_release=True)

        with self.assertRaises(F1099KAdoptionResolutionError):
            f1099k_family_version_for_workspace(log, actor="demo.taxpayer")

        with self.assertRaises(F1099KAdoptionResolutionError):
            record_f1099k_statement_durably(
                log,
                self.registry,
                submission_id="sub.bad.001",
                payer_id="demo.payer.bad",
                payer_label="Payer Bad",
                statement_ref="stmt.bad.001",
                statement_label="Statement Bad",
                box1a=100.0,
                box4=0.0,
                evidence_id="ev.bad.001",
                actor="demo.taxpayer",
                at="2026-04-15T12:00:00Z",
                expected_revision=log.read().revision,
            )


if __name__ == "__main__":
    unittest.main()
