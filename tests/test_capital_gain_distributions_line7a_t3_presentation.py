"""Track 3 synthetic presentation evidence for line 7a / line 7b."""

from __future__ import annotations

import json
import unittest
from typing import Any, cast

from packages.derivation.presentation_projection import PresentationModelError, build_presentation_model, validate_presentation_model
from packages.derivation.runner import Publication
from packages.kernel.findings import FindingState
from tests import core_v1


def _citizen(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(core_v1.content_path(name).read_text("utf-8")))


def _field() -> dict[str, Any]:
    return _citizen("form1040.line-7b.form-field.json")


def _citation() -> dict[str, Any]:
    return _citizen("citation.form1040.line-7b.json")


def _numeric_field() -> dict[str, Any]:
    return _citizen("form1040.line-7a.form-field.json")


def _numeric_citation() -> dict[str, Any]:
    return _citizen("citation.form1040.line-7a.json")


def _categorical_model(*, field: dict[str, Any] | None = None, value: Any = "checked", citations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    field = field or _field()
    raw = {"schema": "finding.v1", "id": "demo.raw", "fact_id": "demo.checked", "value": "no", "basis": "attested", "evidence_ids": []}
    finding = {"schema": "derived-finding.v1", "id": "demo.derived", "symbol": field["binds_symbol"], "value": value, "version": "v1", "pins": [{"role": "input", "id": "demo.raw", "version": "v1"}]}
    rule = {"schema": "rule-artifact.v1", "id": "demo.rule", "publishes": field["binds_symbol"], "citations": [_field()["citation"]]}
    row = {"artifact_id": "demo.rule", "symbol": field["binds_symbol"], "disposition": "published", "finding_id": "demo.derived", "pins": finding["pins"]}
    members = [field, rule] + ([_citation()] if citations is None else citations)
    return build_presentation_model(run_id="demo.t3", resolved_members=members, state=FindingState(findings={"demo.raw": raw}, evidence={}), publications=[Publication(act={}, finding=finding)], dispositions=[row])


def _numeric_model(*, field: dict[str, Any] | None = None, citations: list[dict[str, Any]] | None = None, declared: bool = True) -> dict[str, Any]:
    field = field or _numeric_field()
    raw = {"schema": "finding.v1", "id": "demo.numeric.raw", "fact_id": "demo.numeric", "value": 1500, "basis": "attested", "evidence_ids": []}
    finding = {"schema": "derived-finding.v1", "id": "demo.numeric.derived", "symbol": field["binds_symbol"], "value": "1500", "version": "v1", "pins": [{"role": "input", "id": "demo.numeric.raw", "version": "v1"}]}
    rule: dict[str, Any] = {"schema": "rule-artifact.v1", "id": "demo.numeric.rule", "publishes": field["binds_symbol"]}
    if declared:
        rule["citations"] = [_numeric_field()["citation"]]
    row = {"artifact_id": "demo.numeric.rule", "symbol": field["binds_symbol"], "disposition": "published", "finding_id": "demo.numeric.derived", "pins": finding["pins"]}
    members = [field, rule] + ([_numeric_citation()] if citations is None else citations)
    return build_presentation_model(run_id="demo.numeric", resolved_members=members, state=FindingState(findings={"demo.numeric.raw": raw}, evidence={}), publications=[Publication(act={}, finding=finding)], dispositions=[row])


class CategoricalProjection(unittest.TestCase):
    def test_checked_is_a_fixed_categorical_disposition_without_a_value_key(self) -> None:
        model = _categorical_model()
        resolved = model["sections"][0]["resolved"]
        self.assertEqual(resolved["disposition"], "published_categorical")
        self.assertNotIn("value", resolved)
        self.assertEqual(model["sections"][0]["field"]["citation"], _field()["citation"])
        validate_presentation_model(model)

    def test_alternate_categorical_values_and_declared_citation_mutations_fail_closed(self) -> None:
        for value in ("no", "unchecked", "", 1):
            with self.assertRaises(PresentationModelError):
                _categorical_model(value=value)
        with self.assertRaises(PresentationModelError):
            _categorical_model(citations=[])
        bad_field = _field()
        bad_field["citation"] = {"id": "demo.wrong.citation", "version": "v1"}
        with self.assertRaises(PresentationModelError):
            _categorical_model(field=bad_field, citations=[{"schema": "citation.v1", "id": "demo.wrong.citation", "version": "v1"}])
        wrong_version = _field()
        wrong_version["citation"] = {"id": _citation()["id"], "version": "v2"}
        with self.assertRaises(PresentationModelError):
            _categorical_model(field=wrong_version, citations=[{"schema": "citation.v1", "id": _citation()["id"], "version": "v2"}])
        with self.assertRaises(PresentationModelError):
            _categorical_model(citations=[_citation(), dict(_citation())])

    def test_declared_numeric_chain_rejects_missing_wrong_and_duplicate_citations(self) -> None:
        self.assertEqual(_numeric_model()["sections"][0]["resolved"]["value"], 1500)
        for citations in ([], [{"schema": "citation.v1", "id": "demo.wrong.citation", "version": "v1"}], [_numeric_citation(), dict(_numeric_citation())]):
            with self.assertRaises(PresentationModelError):
                _numeric_model(citations=citations)

    def test_legacy_rule_without_citations_keeps_its_existing_path(self) -> None:
        self.assertEqual(_numeric_model(citations=[], declared=False)["sections"][0]["resolved"]["value"], 1500)


if __name__ == "__main__":
    unittest.main()
