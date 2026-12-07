"""Package-membership wiring on the current core.

``live_coordinate_run`` of the current package must dispatch the pairing
association, the per-pairing accrued-interest supportability, the two
pairing-scoped consequence rules, and the current-year-adjustment
subtotal. The obligation-acquisition vocabulary is the entity-identity
bundle, and a single same-payer/year report is not silently associated
without a statement reference or an explicit confirmation.

``_surface`` is the current publication surface. Importers still use that name.
"""

from __future__ import annotations

import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import PublicationSurface
from packages.kernel.findings import project
from packages.tax.identity_association import ASSOCIATION_SYMBOL
from packages.tax.loader import TAX_CONTENT_DIR
from packages.tax.obligation_acquisition_mapping import (
    contribute_ordinary_acquisition,
)
from packages.tax.pairing_consequences import (
    BASIS_SYMBOL_PREFIX,
    CURRENT_YEAR_SUBTOTAL_SYMBOL,
    CURRENT_YEAR_SYMBOL_PREFIX,
)
from packages.tax.supportability import SUPPORTABILITY_SYMBOL
from tests.support import demo_evidence
from tests.test_f1098e_student_loan_interest_agi_track6 import _f1098e_acts
from tests.test_form1099g_box1_schedule1_line7 import _act, _attested
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_ssa1099_benefits_line6_track2 import SCOPE_KEY
from tests import core_v1

ROOT = Path(__file__).resolve().parent.parent
CONTENT = TAX_CONTENT_DIR
FIXTURES = ROOT / "packages" / "sample_data" / "package_membership_wiring"
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}

def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)


def _content_corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        try:
            value = json.loads(path.read_text("utf-8"))
        except Exception:
            continue
        if isinstance(value, dict) and isinstance(value.get("id"), str) and isinstance(
            value.get("version"), str
        ):
            corpus[(value["id"], value["version"])] = value
    return corpus


def _surface() -> PublicationSurface:
    """The current publication surface. The name is kept for importers."""
    return core_v1.SURFACE


def _t2_answers() -> dict[str, Any]:
    return {
        "payer_name": "demo.payer.bank-a",
        "obligation_description": "synthetic municipal bond series demo-2025",
        "obligation_reference": "DEMO-BOND-T2",
        "acquisition_date": "2025-03-14",
        "accrued_interest_paid_to_seller": 42.0,
        "currency": "USD",
        # The single same-payer/year candidate case, which requires an
        # explicit, specifically-targeted confirmation rather than being
        # silently associated.
        "confirmed_report_match": True,
    }


T2_REPORT_FACT_ID = (
    "tax.us.2025.f1099int.box1-interest|"
    "payer=demo.payer.bank-a,statement=demo.1099int-statement.t2,tax-year=2025"
)


def _t2_acts() -> list[dict[str, object]]:
    """Complete production-shaped return plus T2 box-1 and ordinary acquisition.

    T2's acquisition confirms on the coarse tier (no statement reference),
    so it names the report it confirms (``T2_REPORT_FACT_ID``). Shared by
    ``test_legacy_pairing_coexistence_migration.py`` and
    ``test_t9_unsupported_neighbor_live.py`` too -- the vocabulary a
    workspace adopts and the rule package it separately adopts are
    independent axes."""
    acts = _f1098e_acts(statements=[], close=True, wages=90000)
    acts.pop()  # drop the current-core adoption

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(_act(len(acts), kind, payload))

    add("bundle-adoption", {"bundle": _load("obligation-acquisition.bundle.json")})
    add(
        "entity-introduced",
        {
            "entity": {
                "schema": "entity.v1",
                "id": "demo.payer.bank-a",
                "kind": "tax.us.interest-payer",
                "label": "Synthetic interest payer bank-a",
            }
        },
    )
    add(
        "entity-introduced",
        {
            "entity": {
                "schema": "entity.v1",
                "id": "demo.1099int-statement.t2",
                "kind": "tax.us.1099int-statement",
                "label": "Synthetic Form 1099-INT T2",
            }
        },
    )
    # The acquisition's own identity is now entity-kind (payer, obligation):
    # the payer entity above (also box 1's own payer identity component,
    # same kind and id) already exists, so only the obligation entity is
    # new here.
    from packages.tax.obligation_acquisition_mapping import derive_obligation_entity_id

    add(
        "entity-introduced",
        {
            "entity": {
                "schema": "entity.v1",
                "id": derive_obligation_entity_id(
                    payer_name=_t2_answers()["payer_name"],
                    obligation_reference=_t2_answers()["obligation_reference"],
                    obligation_description=_t2_answers()["obligation_description"],
                ),
                "kind": "tax.us.interest-obligation",
                "label": "Synthetic obligation for T2",
            }
        },
    )
    add(
        "member-transition",
        {
            "family": {"id": "tax.us.2025.f1099int.b1", "version": "v1"},
            "scope": SCOPE_KEY,
            "member": {
                "action": "assert",
                "finding": _attested(
                    "demo.finding.box1.t2",
                    "tax.us.2025.f1099int.box1-interest|"
                    "payer=demo.payer.bank-a,statement=demo.1099int-statement.t2,tax-year=2025",
                    500.0,
                ),
            },
            "successor": {
                "id": "demo.t2.int-b1.h1",
                "predecessor": "demo.cgd.t2.int-b1.h0",
            },
        },
    )
    add(
        "assertion",
        {
            "finding": _attested(
                "demo.t2.closure.int-b1",
                "tax.us.2025.f1099int.b1.source-closure|"
                "family-horizon=demo.t2.int-b1.h1,tax-year=2025",
                True,
            )
        },
    )

    evidence = demo_evidence(
        "demo.evidence.acq.t2",
        "Synthetic ordinary-language acquisition interview",
        {"mode": "ordinary-language-entry", "synthetic": True},
    )
    add("evidence-submitted", {"evidence": evidence})

    schemas = DerivationSchemas()
    for index, act in enumerate(acts):
        act["committed_against"] = index
        act["act_id"] = f"demo.pkg-mem.act.{index:03d}"
        act["actor"] = USER
    base = project(tuple(dict(act) for act in acts), schemas.registry)
    admitted = contribute_ordinary_acquisition(
        base,
        _t2_answers(),
        registry=schemas.registry,
        record_id="demo.crec.acq.t2",
        act_index=len(acts),
        contribution_id="demo.contribution.acq.t2",
        evidence_id="demo.evidence.acq.t2",
        finding_id="demo.finding.acq.t2",
        committed_against=len(acts),
        confirmed_report_fact_id=T2_REPORT_FACT_ID,
    )
    if admitted.terminal_record.get("phase") != "completed":
        raise AssertionError(f"ordinary acquisition was not admitted: {admitted.terminal_record}")
    from packages.tax.obligation_acquisition_mapping import build_ordinary_acquisition_contribution

    built = build_ordinary_acquisition_contribution(
        _t2_answers(),
        act_index=len(acts),
        contribution_id="demo.contribution.acq.t2",
        evidence_id="demo.evidence.acq.t2",
        finding_id="demo.finding.acq.t2",
        committed_against=len(acts),
        confirmed_report_fact_id=T2_REPORT_FACT_ID,
    )
    for extra in (built.contribution_act, built.assertion_act):
        extra["actor"] = USER
        acts.append(extra)

    acts.append(
        {
            "schema": "act.v1",
            "act_id": "demo.pkg-mem.adopt.current",
            "kind": "package-adoption",
            "actor": USER,
            "at": "2026-08-08T12:00:00Z",
            "committed_against": len(acts),
            "payload": core_v1.adoption_payload(
                revision=0, scope=SCOPE, note="demo.pkg-mem.adopt.current"
            ),
        }
    )
    for index, act in enumerate(acts):
        act["committed_against"] = index
        act["act_id"] = f"demo.pkg-mem.act.{index:03d}"
        act["actor"] = USER
    return acts


class LiveT2AccruedTreatment(unittest.TestCase):
    def test_published_package_dispatches_pairing_scoped_consequences(self) -> None:
        acts = _finish(_t2_acts(), note="demo.run.package-membership.t2")
        with TemporaryDirectory() as tmp:
            result = live_coordinate_run(
                WorkspaceCapability(Path(tmp) / "L"),
                repo_root=ROOT,
                authoritative_acts=acts,
                workspace_revision=len(acts),
                run_scope=SCOPE,
                scope_user=USER,
                request={"schema": "run-request.v1"},
                run_id="demo.run.package-membership.t2",
                governance_pins=[],
                surface=_surface(),
                output_name="out.json",
            )
            self.assertIsNone(result.refusal, result.refusal)
            self.assertIsNotNone(result.output_path)
            self.assertIsNotNone(result.publications)
            report = json.loads(cast(Path, result.output_path).read_text("utf-8"))
            publications = tuple(result.publications or ())
        def by_prefix(prefix: str) -> list[dict[str, Any]]:
            return [
                pub.finding
                for pub in publications
                if str(pub.finding.get("symbol", "")).startswith(prefix)
            ]
        pairings = by_prefix(ASSOCIATION_SYMBOL)
        current_year = by_prefix(CURRENT_YEAR_SYMBOL_PREFIX + "|")
        basis = by_prefix(BASIS_SYMBOL_PREFIX + "|")
        support = by_prefix(SUPPORTABILITY_SYMBOL + "|")
        self.assertEqual(len(pairings), 1, pairings)
        self.assertEqual(len(support), 1, support)
        self.assertEqual(len(current_year), 1, current_year)
        self.assertEqual(len(basis), 1, basis)
        self.assertEqual(current_year[0]["value"], "42.0")
        self.assertEqual(basis[0]["value"], "42.0")
        self.assertIs(support[0]["value"], True)

        artifact_ids = {row.get("artifact_id") for row in report.get("dispositions", [])}
        self.assertIn("tax.us.2025.rule.interest.current-year-adjustment.pairing-scoped", artifact_ids)
        self.assertIn("tax.us.2025.rule.basis.item-level-consequence.pairing-scoped", artifact_ids)
        symbols = {
            row.get("symbol")
            for row in report.get("dispositions", [])
            if row.get("disposition") == "published"
        }
        self.assertTrue(any(str(s).startswith(CURRENT_YEAR_SYMBOL_PREFIX + "|") for s in symbols), symbols)
        self.assertTrue(any(str(s).startswith(BASIS_SYMBOL_PREFIX + "|") for s in symbols), symbols)
        subtotal = [
            pub.finding
            for pub in publications
            if pub.finding.get("symbol") == CURRENT_YEAR_SUBTOTAL_SYMBOL
        ]
        self.assertEqual(len(subtotal), 1)
        self.assertEqual(subtotal[0]["value"], "42.0")
        taxable = [
            pub.finding
            for pub in publications
            if pub.finding.get("symbol") == "tax.us.2025.interest.taxable-total"
        ]
        self.assertEqual(len(taxable), 1)
        self.assertEqual(Decimal(str(taxable[0]["value"])), Decimal("458"))


if __name__ == "__main__":
    unittest.main()
