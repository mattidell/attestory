"""derivation-record.v11 keeps four blocked codes that v9 and v10 collapsed.

A closing record uses v11 only when a blocked row carries one of those
codes. A derived pin with no kept code stays on v10. Every other v2
record, including every start, stays on v9. v8, v9, and v10 reject the
new codes. Their published bytes stay put.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from packages.derivation.evaluator import BLOCK_LOOKUP_MISS
from packages.derivation.loader import DERIVATION_SCHEMA_DIR, DerivationSchemas, load_canon
from packages.derivation.records import (
    CURRENT_RECORD_SCHEMA,
    DERIVED_PIN_RECORD_SCHEMA,
    KEPT_BLOCK_CODES,
    KEPT_BLOCK_RECORD_SCHEMA,
    RecordStream,
    closing_record,
    started_record,
)
from packages.derivation.runner import RECORD_CODES, InputFinding, RunContext, run_and_record
from packages.kernel.schema_registry import SchemaRegistry, SchemaValidationError

KEPT_CODES = (
    "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES",
    "FAMILY_VALIDATION_BLOCKED",
    "LOOKUP_MISS",
    "EXCLUSIVE_PRESENCE_CONFLICT",
)

ADOPTION = {"role": "adoption", "id": "demo.package.kept-block-v11", "version": "v1"}
GOVERNANCE = [{"role": "governance", "id": "demo.governance.kept-block-v11", "version": "v1"}]
EXAMPLES = Path(__file__).resolve().parents[2] / "packages" / "sample_data" / "derivation" / "examples"

V8_CHECKSUM = "0e9acba1857b27ab4ae7a8827d1f36388b2e2e677b80299e886de6c1ca8dd3ca"
V9_CHECKSUM = "e2243027bd5f0917fad82ea161089fd393e7b334af79253c0d52cf51eca04611"
V10_CHECKSUM = "912be2a274ac29f71670302652f4f11aa97944e473efa86d65eb134e4431321c"
V11_CHECKSUM = "e8582ce7c292b42757f7a71e39379787311689045db7d36bc12a2f10425eadd0"


def _closing(schema: str, code: str, *, origin: str = "assertion") -> dict[str, Any]:
    return {
        "schema": schema,
        "record_id": "demo.record.kept-block",
        "run_id": "demo.run.kept-block",
        "phase": "completed",
        "workspace_revision": 1,
        "governance_pins": GOVERNANCE,
        "adoption_pin": ADOPTION,
        "stop_reason": "saturated",
        "dispositions": [
            {
                "artifact_id": "demo.rule.kept-block",
                "disposition": "blocked",
                "pins": [{"role": "input", "id": "demo.finding.kept-block", "version": "v1", "origin": origin}],
                "code": code,
                "missing": ["demo.named"],
            }
        ],
    }


def _blocking_rule(code: str) -> dict[str, Any]:
    return {
        "schema": "rule-artifact.v6",
        "id": f"demo.rule.{code}",
        "version": "v1",
        "scope": {"tax_year": 2025, "jurisdiction": "US-federal", "family": "demo"},
        "role": "computation",
        "requires": ["demo.input"],
        "pins": [{"role": "input", "id": "demo.input", "version": "v1", "origin": "assertion"}],
        "when": True,
        "value": {"op": "block", "code": code},
        "publishes": f"demo.output.{code}",
        "blocked": {"code": code, "missing": []},
    }


class DerivationRecordV11Schema(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SchemaRegistry([DERIVATION_SCHEMA_DIR])

    def test_v11_checksum_is_new_and_earlier_checksums_stay(self) -> None:
        manifest = json.loads((DERIVATION_SCHEMA_DIR / "published.json").read_text("utf-8"))
        self.assertEqual(manifest["derivation-record.v8.schema.json"], V8_CHECKSUM)
        self.assertEqual(manifest["derivation-record.v9.schema.json"], V9_CHECKSUM)
        self.assertEqual(manifest["derivation-record.v10.schema.json"], V10_CHECKSUM)
        self.assertEqual(manifest["derivation-record.v11.schema.json"], V11_CHECKSUM)

    def test_v11_is_v10_plus_the_four_codes(self) -> None:
        v10 = json.loads((DERIVATION_SCHEMA_DIR / "derivation-record.v10.schema.json").read_text("utf-8"))
        v11 = json.loads((DERIVATION_SCHEMA_DIR / "derivation-record.v11.schema.json").read_text("utf-8"))
        self.assertEqual(v11["$id"], "derivation/derivation-record.v11")
        self.assertEqual(v11["properties"]["schema"]["const"], "derivation-record.v11")
        v10["$defs"]["disposition"]["properties"]["code"]["enum"].extend(KEPT_CODES)
        for key in ("$id", "title", "description"):
            v10.pop(key)
            v11.pop(key)
        v10["properties"]["schema"]["const"] = "derivation-record.v11"
        self.assertEqual(v11, v10)

    def test_v11_accepts_each_kept_code_and_a_derived_pin(self) -> None:
        for code in KEPT_CODES:
            with self.subTest(code=code):
                self.registry.validate(KEPT_BLOCK_RECORD_SCHEMA, _closing(KEPT_BLOCK_RECORD_SCHEMA, code))
                self.registry.validate(
                    KEPT_BLOCK_RECORD_SCHEMA,
                    _closing(KEPT_BLOCK_RECORD_SCHEMA, code, origin="derived"),
                )

    def test_v8_v9_and_v10_reject_each_kept_code(self) -> None:
        for schema in ("derivation-record.v8", "derivation-record.v9", "derivation-record.v10"):
            for code in KEPT_CODES:
                with self.subTest(schema=schema, code=code):
                    with self.assertRaises(SchemaValidationError):
                        self.registry.validate(schema, _closing(schema, code))


class RecordSelection(unittest.TestCase):
    def _close(self, dispositions: list[dict[str, Any]]) -> dict[str, Any]:
        return closing_record(
            record_id="demo.record.close",
            run_id="demo.run.close",
            phase="completed",
            workspace_revision=1,
            governance_pins=GOVERNANCE,
            adoption_pin=ADOPTION,
            stop_reason="saturated",
            published=[],
            blocked=[],
            dispositions=dispositions,
            use_v2=True,
        )

    def test_a_kept_code_selects_v11_ahead_of_a_derived_pin(self) -> None:
        kept = _closing(KEPT_BLOCK_RECORD_SCHEMA, KEPT_CODES[0], origin="derived")["dispositions"]
        self.assertEqual(self._close(kept)["schema"], KEPT_BLOCK_RECORD_SCHEMA)
        ordinary = _closing(CURRENT_RECORD_SCHEMA, "DEPENDENCY_INVALID")["dispositions"]
        self.assertEqual(self._close(ordinary)["schema"], CURRENT_RECORD_SCHEMA)
        derived = _closing(DERIVED_PIN_RECORD_SCHEMA, "DEPENDENCY_INVALID", origin="derived")["dispositions"]
        self.assertEqual(self._close(derived)["schema"], DERIVED_PIN_RECORD_SCHEMA)

    def test_a_start_stays_on_v9(self) -> None:
        started = started_record(
            record_id="demo.record.start",
            run_id="demo.run.start",
            workspace_revision=1,
            governance_pins=GOVERNANCE,
            adoption_pin=ADOPTION,
            use_v2=True,
        )
        self.assertEqual(started["schema"], CURRENT_RECORD_SCHEMA)

    def test_record_codes_include_the_kept_set(self) -> None:
        self.assertEqual(frozenset(KEPT_CODES), KEPT_BLOCK_CODES)
        self.assertTrue(KEPT_BLOCK_CODES <= RECORD_CODES)


class KeptCodesSurviveTheLedger(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = DerivationSchemas()

    def _run(self, rule: dict[str, Any], inputs: list[InputFinding] | None = None, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
        ctx = RunContext(
            run_id="demo.run.kept-ledger",
            rules=[rule],
            parameters=parameters or {},
            canon=load_canon(self.schemas),
            inputs=inputs or [InputFinding("demo.input", 1, "finding.input", "input")],
            sources=[],
            adoption_pin=ADOPTION,
            governance_pins=GOVERNANCE,
        )
        with tempfile.TemporaryDirectory() as tmp:
            stream = RecordStream(Path(tmp) / "workspace", self.schemas)
            result = run_and_record(
                ctx,
                self.schemas,
                stream,
                workspace_revision=1,
                adopted_packages={ADOPTION["id"]},
                start_record_id="demo.start.kept",
                completion_record_id="demo.done.kept",
            )
            closing = stream.standings()[ctx.run_id].closing
            assert closing is not None
            start = stream.standings()[ctx.run_id].start
            return {"result": result, "closing": closing, "start": start}

    def test_each_kept_code_is_recorded_on_v11_and_the_start_stays_v9(self) -> None:
        for code in KEPT_CODES:
            with self.subTest(code=code):
                observed = self._run(_blocking_rule(code))
                self.assertEqual(observed["start"]["schema"], CURRENT_RECORD_SCHEMA)
                self.assertEqual(observed["closing"]["schema"], KEPT_BLOCK_RECORD_SCHEMA)
                ledger = {row["artifact_id"]: row for row in observed["closing"]["dispositions"]}
                self.assertEqual(ledger[f"demo.rule.{code}"]["code"], code)

    def test_an_unknown_code_still_collapses(self) -> None:
        observed = self._run(_blocking_rule("NOT_A_RECORD_CODE"))
        ledger = {row["artifact_id"]: row for row in observed["closing"]["dispositions"]}
        self.assertEqual(ledger["demo.rule.NOT_A_RECORD_CODE"]["code"], "DEPENDENCY_INVALID")
        self.assertEqual(observed["closing"]["schema"], CURRENT_RECORD_SCHEMA)

    def test_lookup_miss_from_a_tax_table_is_recorded_on_v11(self) -> None:
        rule = json.loads((EXAMPLES / "rule-artifact.tax-table-line16.json").read_text("utf-8"))
        rule["schema"] = "rule-artifact.v6"
        rule.pop("notes", None)
        parameters = {
            item["id"]: item
            for item in (
                json.loads((EXAMPLES / "parameter.regular-tax-split.json").read_text("utf-8")),
                json.loads((EXAMPLES / "parameter.tax-table-sample.json").read_text("utf-8")),
            )
        }
        observed = self._run(
            rule,
            inputs=[
                InputFinding("rounding.convention", "half_up", "f.rounding", "input"),
                InputFinding("filing_status", "martian", "f.filing", "choice"),
                InputFinding("demo.form1040.line15", "14950", "f.line15", "input"),
            ],
            parameters=parameters,
        )
        blocked = {row["artifact_id"]: row for row in observed["result"].blocked}
        self.assertEqual(blocked[rule["id"]]["code"], BLOCK_LOOKUP_MISS)
        ledger = {row["artifact_id"]: row for row in observed["closing"]["dispositions"]}
        self.assertEqual(ledger[rule["id"]]["code"], "LOOKUP_MISS")
        self.assertEqual(observed["closing"]["schema"], KEPT_BLOCK_RECORD_SCHEMA)
        self.assertEqual(observed["start"]["schema"], CURRENT_RECORD_SCHEMA)


if __name__ == "__main__":
    unittest.main()
