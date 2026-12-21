"""Track 1B lifecycle and presentation evidence for Schedule B adjustments on core v1."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import jsonschema
import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    citizen_checksum,
    load_published_citizen_checksums,
    validate_package,
)
from packages.derivation.production_resolver import PublicationSurface
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER as _USER, _act, _attested, _finish
from tools.reference_outputs import RUN_SCOPE


ROOT = Path(__file__).resolve().parent.parent
CONTENT = core_v1.CONTENT
USER = _USER
SCOPE = dict(RUN_SCOPE)
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}
# Core v1 retains legacy Schedule B adjustment families for nominee and ABP
# (accrued interest migrated to pairing-scoped current-year adjustments).
CLASSES = (
    ("nominee", "nominee_distribution", "Nominee Distribution"),
    ("abp-adjustment", "abp_adjustment", "ABP Adjustment"),
)


def _surface() -> PublicationSurface:
    return core_v1.SURFACE


def _ids(token: str) -> dict[str, str]:
    prefix = f"tax.us.2025.scheduleb.adjustment.{token}"
    return {
        "family": prefix,
        "amount": f"{prefix}.amount",
        "closure": f"{prefix}.source-closure",
    }


def _drop_families(acts: list[dict[str, Any]], families: set[str], closure_types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        if isinstance(payload.get("family"), dict) and payload["family"].get("id") in families:
            continue
        finding = payload.get("finding")
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).split("|", 1)[0] in closure_types:
            continue
        kept.append(act)
    return kept


def _adjustment_acts(
    *,
    values: dict[str, list[float]] | None = None,
    close: set[str] | None = None,
    box1_interest: float = 2000,
) -> list[dict[str, object]]:
    values = {} if values is None else values
    close = {token for token, _kind, _label in CLASSES} if close is None else close
    drop_fams = {_ids(token)["family"] for token, _k, _l in CLASSES}
    drop_closures = {_ids(token)["closure"] for token, _k, _l in CLASSES} | {"tax.us.2025.f1099int.b1.source-closure"}
    acts: list[dict[str, Any]] = _drop_families(base_return(), drop_fams, drop_closures)

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(_act(len(acts), kind, payload))

    # Record the positive Form 1099-INT box 1 interest.
    payer, stmt = "demo.sbia.payer.0", "demo.sbia.stmt.0"
    _introduce(acts, payer, "tax.us.interest-payer")
    _introduce(acts, stmt, "tax.us.1099int-statement")
    b1_head = _head(acts, "tax.us.2025.f1099int.b1")
    b1_succ = _transition(
        acts,
        ("tax.us.2025.f1099int.b1", "v1"),
        b1_head,
        "demo.sbia.b1.h1",
        "demo.sbia.finding.b1.0",
        "tax.us.2025.f1099int.box1-interest",
        (("payer", payer), ("statement", stmt)),
        box1_interest,
    )
    _close(acts, "tax.us.2025.f1099int.b1.source-closure", b1_succ, "demo.sbia.closure.b1")
    _assert(acts, "demo.sbia.foreign-account", "tax.us.2025.scheduleb.foreign-account", (), "no")
    _assert(acts, "demo.sbia.foreign-trust", "tax.us.2025.scheduleb.foreign-trust", (), "no")

    withhold: list[str] = []
    for token, _kind, _label in CLASSES:
        add(
            "entity-introduced",
            {
                "entity": {
                    "schema": "entity.v1",
                    "id": f"demo.sbia.{token}.instance.0",
                    "kind": "tax.us.scheduleb-adjustment-instance",
                    "label": f"Synthetic {token} adjustment instance",
                }
            },
        )
        add(
            "horizon-genesis",
            {
                "family": {"id": _ids(token)["family"], "version": "v1"},
                "scope": SCOPE_KEY,
                "horizon_id": f"demo.sbia.{token}.h0",
            },
        )

        horizon = f"demo.sbia.{token}.h0"
        for index, value in enumerate(values.get(token, [])):
            instance = f"demo.sbia.{token}.instance.{index}"
            if index > 0:
                add(
                    "entity-introduced",
                    {
                        "entity": {
                            "schema": "entity.v1",
                            "id": instance,
                            "kind": "tax.us.scheduleb-adjustment-instance",
                            "label": f"Synthetic {token} adjustment instance {index}",
                        }
                    },
                )
            next_horizon = f"demo.sbia.{token}.h{index + 1}"
            add(
                "member-transition",
                {
                    "family": {"id": _ids(token)["family"], "version": "v1"},
                    "scope": SCOPE_KEY,
                    "member": {
                        "action": "assert",
                        "finding": _attested(
                            f"demo.sbia.finding.{token}.{index}",
                            f"{_ids(token)['amount']}|tax-year=2025,adjustment-instance={instance}",
                            value,
                        ),
                    },
                    "successor": {"id": next_horizon, "predecessor": horizon},
                },
            )
            horizon = next_horizon
        if token in close:
            add(
                "assertion",
                {
                    "finding": _attested(
                        f"demo.sbia.closure.{token}",
                        f"{_ids(token)['closure']}|family-horizon={horizon},tax-year=2025",
                        True,
                    )
                },
            )
        else:
            withhold.append(_ids(token)["closure"])

    return _finish(acts, note="demo.sbia.v1", withhold=tuple(withhold))


def _run(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope=SCOPE,
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=_surface(),
            output_name="out.json",
        )
        assert result.refusal is None, result.refusal
        assert result.output_path is not None and result.presentation_path is not None
        return json.loads(result.output_path.read_text("utf-8")), json.loads(result.presentation_path.read_text("utf-8"))


def _section(model: dict[str, Any], section_id: str) -> dict[str, Any]:
    return next(section for section in model["sections"] if section["id"] == section_id)


class AdjustmentContractCases(unittest.TestCase):
    def test_each_class_has_exact_identity_and_nonnegative_amount(self) -> None:
        for token, _kind, _label in CLASSES:
            with self.subTest(token=token):
                bundle = core_v1.load_content(f"scheduleb-adjustment.{token}.bundle.json")
                amount = bundle["fact_types"][0]
                self.assertEqual([key["name"] for key in amount["identity_keys"]], ["tax-year", "adjustment-instance"])
                self.assertEqual(amount["value_schema"], {"minimum": 0, "type": "number"})
                self.assertNotIn("evidence", json.dumps(amount["identity_keys"]))
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(-1, amount["value_schema"])

    @pytest.mark.live
    def test_v1_package_admits_all_three_exact_classes(self) -> None:
        package = copy.deepcopy(core_v1.package())
        corpus = {
            (value["id"], value["version"]): value
            for path in CONTENT.glob("*.json")
            if isinstance((value := json.loads(path.read_text("utf-8"))).get("id"), str)
            and isinstance(value.get("version"), str)
        }
        result = validate_package(
            package,
            corpus,
            DerivationSchemas(),
            load_published_citizen_checksums(core_v1.REGISTRY),
        )
        self.assertTrue(result.ok, result.issues)

    @pytest.mark.live
    def test_v1_attachment_mutations_reject_each_class_label_or_authority(self) -> None:
        package = copy.deepcopy(core_v1.package())
        corpus = {
            (value["id"], value["version"]): value
            for path in CONTENT.glob("*.json")
            if isinstance((value := json.loads(path.read_text("utf-8"))).get("id"), str)
            and isinstance(value.get("version"), str)
        }
        registry = load_published_citizen_checksums(core_v1.REGISTRY)
        sb_id = "tax.us.2025.rule.attachment.schedule-b"
        sb_ver = core_v1.member_version(sb_id)
        for index, label in ((0, "Nominee Distribution"), (1, "Accrued Interest"), (2, "ABP Adjustment")):
            with self.subTest(index=index):
                mutated = dict(corpus)
                attachment = copy.deepcopy(corpus[(sb_id, sb_ver)])
                row = attachment["itemizations"][0]["adjustment_rows"][index]
                if index == 0:
                    row["label"] = "Accrued Interest"
                elif index == 1:
                    row["label"] = "ABP Adjustment"
                else:
                    row["rows"]["source_family"]["id"] = "tax.us.2025.scheduleb.adjustment.nominee"
                mutated[(sb_id, sb_ver)] = attachment
                mutated_registry = dict(registry)
                mutated_registry[(attachment["id"], attachment["version"])] = citizen_checksum(attachment)
                result = validate_package(package, mutated, DerivationSchemas(), mutated_registry)
                codes = {issue.code for issue in result.issues}
                self.assertTrue(
                    {"ATTACHMENT_ADJUSTMENT_LABEL_MISMATCH", "ATTACHMENT_ADJUSTMENT_AUTHORITY_MISMATCH", "ATTACHMENT_ADJUSTMENT_CLASS_SURFACE_MISMATCH"} & codes,
                    (label, result.issues),
                )


@pytest.mark.live
class AdjustmentLifecycleCases(unittest.TestCase):
    def test_each_adjustment_family_reaches_line2b_and_schedule_b_label(self) -> None:
        for token, _kind, label in CLASSES:
            with self.subTest(token=token):
                _, model = _run(_adjustment_acts(values={token: [100]}), f"demo.sbia.{token}")
                self.assertEqual(_section(model, "line-2b")["resolved"]["value"], 1900)
                group = next(group for group in model["citationGroups"] if group["id"] == "tax.us.2025.rule.attachment.schedule-b")
                headings = [part["heading"] for part in group["parts"]]
                self.assertIn(label, headings)

    def test_composition_subtracts_adjustments_once(self) -> None:
        _, model = _run(
            _adjustment_acts(values={"nominee": [100], "abp-adjustment": [25]}),
            "demo.sbia.combined",
        )
        self.assertEqual(_section(model, "line-2b")["resolved"]["value"], 1875)
        group = next(group for group in model["citationGroups"] if group["id"] == "tax.us.2025.rule.attachment.schedule-b")
        headings = [part["heading"] for part in group["parts"]]
        self.assertIn("Part I: Taxable Interest", headings)
        self.assertIn("Nominee Distribution", headings)
        self.assertIn("ABP Adjustment", headings)

    def test_gross_positive_line1_threshold_survives_subtraction(self) -> None:
        """SIA-P7: gross positive line 1 can require Schedule B below net line 2b $1,500."""
        _, model = _run(
            _adjustment_acts(values={"nominee": [200]}, box1_interest=1600),
            "demo.sbia.threshold-after-adjustment",
        )
        self.assertEqual(_section(model, "line-2b")["resolved"]["value"], 1400)
        group = next(group for group in model["citationGroups"] if group["id"] == "tax.us.2025.rule.attachment.schedule-b")
        self.assertIn("Nominee Distribution", [part["heading"] for part in group["parts"]])

    def test_closed_empty_and_correction_are_current(self) -> None:
        _, empty = _run(_adjustment_acts(values={}), "demo.sbia.empty")
        self.assertEqual(_section(empty, "line-2b")["resolved"]["value"], 2000)

        acts = _adjustment_acts(values={"nominee": [100]})
        acts.append(_act(len(acts), "assertion", {"finding": _attested(
            "demo.sbia.finding.nominee.correction",
            f"{_ids('nominee')['amount']}|tax-year=2025,adjustment-instance=demo.sbia.nominee.instance.0",
            140,
        )}))
        _, corrected = _run(acts, "demo.sbia.correction")
        self.assertEqual(_section(corrected, "line-2b")["resolved"]["value"], 1860)

    def test_unclosed_and_late_member_block_until_successor_closure(self) -> None:
        acts = _adjustment_acts(values={"abp-adjustment": [100]}, close={"nominee"})
        _, blocked = _run(acts, "demo.sbia.unclosed")
        self.assertEqual(_section(blocked, "line-2b")["resolved"]["disposition"], "blocked")

        acts = _adjustment_acts(values={"nominee": [100]})
        acts.append(_act(len(acts), "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.sbia.nominee.instance.late",
            "kind": "tax.us.scheduleb-adjustment-instance", "label": "Synthetic late nominee instance",
        }}))
        acts.append(_act(len(acts), "member-transition", {
            "family": {"id": _ids("nominee")["family"], "version": "v1"},
            "scope": SCOPE_KEY,
            "member": {"action": "assert", "finding": _attested(
                "demo.sbia.finding.nominee.late",
                f"{_ids('nominee')['amount']}|tax-year=2025,adjustment-instance=demo.sbia.nominee.instance.late",
                20,
            )},
            "successor": {"id": "demo.sbia.nominee.h2", "predecessor": "demo.sbia.nominee.h1"},
        }))
        _, late = _run(acts, "demo.sbia.late")
        self.assertEqual(_section(late, "line-2b")["resolved"]["disposition"], "blocked")

    def test_overage_never_publishes_negative_line2b(self) -> None:
        report, model = _run(_adjustment_acts(values={"nominee": [1200]}, box1_interest=1000), "demo.sbia.overage")
        rows = {row["artifact_id"]: row for row in report["dispositions"]}
        taxable = rows["tax.us.2025.rule.form1040-line2b"]
        self.assertEqual(taxable["disposition"], "inapplicable")
        self.assertIs(taxable["guard_result"], False)
        line2b = _section(model, "line-2b")["resolved"]
        self.assertNotIn("value", line2b)
        self.assertEqual(line2b["disposition"], "blocked")
        self.assertEqual(
            line2b.get("reasons"),
            [{"sentence": "No taxable-interest value is published because the explicit adjustment classes exceed the positive-interest basis."}],
        )
        rounded = rows["tax.us.2025.rule.form1040-line2b-rounded"]
        self.assertEqual(rounded["disposition"], "blocked")
        self.assertEqual(rounded["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(rounded["missing"], ["tax.us.2025.interest.taxable-total"])
        line9 = rows["tax.us.2025.rule.form1040-line9"]
        self.assertEqual(line9["disposition"], "blocked")
        self.assertEqual(_section(model, "line-9")["resolved"]["disposition"], "blocked")

    def test_compact_presentation_mutation_keeps_sibling_section(self) -> None:
        _, model = _run(_adjustment_acts(values={"nominee": [100]}), "demo.sbia.malformed")
        malformed = copy.deepcopy(model)
        _section(malformed, "line-2b")["resolved"]["value"] = "rejected-adjustment-value"
        self.assertEqual(_section(malformed, "line-9"), _section(model, "line-9"))
        self.assertEqual(_section(malformed, "line-9")["resolved"]["disposition"], "published_value")

    def test_presentation_on_v1_is_live_deterministic(self) -> None:
        acts = _adjustment_acts(values={"nominee": [100], "abp-adjustment": [25]})
        _, first = _run(acts, "demo.sbia.det")
        _, second = _run(acts, "demo.sbia.det")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
