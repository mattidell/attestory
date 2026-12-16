"""Synthetic consumer for the production Form 1098 circumstance defaults.

The consumer is a validated slice of the circumstance fact types, their
default parameters, and one rule per bound symbol. Its outputs are not a
mortgage calculation. ``run_slice`` checks the forward runner against the
reference runner. A missing pinned parameter stays a package-validation
failure.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any, cast

from packages.derivation.package_validation import package_instance_checksum, validate_package
from packages.derivation.loader import DerivationSchemas
from packages.kernel.facts import fact_id_for
from packages.tax.loader import load_f1098_circumstances_bundle
from tests.derivation.test_subject_declaration_live_path import _ordinary_rule, _package
from tests.helpers.rule_slice import SliceSpec, prepare_slice, run_slice
from tests.support import act, demo_entity

ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "packages/content/tax/2025"
SCOPE = {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"}
OUTPUTS = {
    "box9-number-of-properties": "demo.tax.f1098.defaults.box9",
    "loan-timing-relative-to-purchase": "demo.tax.f1098.defaults.purchase-timing",
    "loan-timing-relative-to-building-or-improving": "demo.tax.f1098.defaults.building-timing",
}
DEFAULT_PARAMETERS = {
    OUTPUTS["box9-number-of-properties"]: (
        "tax.us.2025.parameter.f1098-box9-default-single-property", "v1",
    ),
    OUTPUTS["loan-timing-relative-to-purchase"]: (
        "tax.us.2025.parameter.f1098-timing-purchase-structural-default", "v1",
    ),
    OUTPUTS["loan-timing-relative-to-building-or-improving"]: (
        "tax.us.2025.parameter.f1098-timing-building-structural-default", "v1",
    ),
}


def _parameter(filename: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((CONTENT / filename).read_text("utf-8")))


def _prepare(parts: list[tuple[dict[str, Any], str]], bindings: list[dict[str, Any]]) -> Any:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    members: list[tuple[str, str, str]] = []
    roots: list[tuple[str, str]] = []
    for citizen, role in parts:
        body = dict(citizen)
        if body.get("schema") == "rule-artifact.v1":
            body["scope"] = dict(SCOPE)
        corpus[(str(body["id"]), str(body["version"]))] = body
        members.append((str(body["id"]), str(body["version"]), role))
        roots.append((str(body["id"]), str(body["version"])))
    spec = SliceSpec(
        package_id="demo.package.f1098-defaults",
        scope=dict(SCOPE),
        members=tuple(members),
        roots=tuple(roots),
        input_bindings=tuple(bindings),
    )
    return prepare_slice(spec, corpus)


def _keys(payer: str, statement: str) -> tuple[tuple[str, str], ...]:
    return (("payer", payer), ("statement", statement), ("tax-year", "2025"))


def _introduced(index: int, entity_id: str, label: str, kind: str) -> dict[str, Any]:
    return act(index, "entity-introduced", {"entity": demo_entity(entity_id, label, kind)})


def _assertion(
    index: int, finding_id: str, fact_type: str, keys: tuple[tuple[str, str], ...], value: Any,
) -> dict[str, Any]:
    return act(index, "assertion", {"finding": {
        "schema": "finding.v1", "id": finding_id,
        "fact_id": fact_id_for(fact_type, keys),
        "value": value, "basis": "attested", "evidence_ids": [],
    }})


def _vocabulary(fact_types: list[dict[str, Any]]) -> dict[str, Any]:
    """The circumstance fact types the kernel lattice has to know before an assertion."""
    return {
        "schema": "bundle.v1",
        "id": "demo.bundle.f1098-defaults",
        "version": "v1",
        "label": "Synthetic Form 1098 default facts",
        "fact_types": fact_types,
    }


def _opened(fact_types: list[dict[str, Any]], steps: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
    adopted = act(0, "bundle-adoption", {"bundle": _vocabulary(fact_types)})
    shifted = tuple(
        act(index, step["kind"], step["payload"]) for index, step in enumerate(steps, start=1)
    )
    return (adopted, *shifted)


def _bound_fact_types(parts: list[tuple[dict[str, Any], str]]) -> list[dict[str, Any]]:
    """One current declaration per fact-type id. A v1 citizen of the same id stays a package member."""
    chosen: dict[str, dict[str, Any]] = {}
    for citizen, role in parts:
        if role != "fact-type":
            continue
        current = chosen.get(str(citizen["id"]))
        if current is None or str(citizen.get("version", "v1")) > str(current.get("version", "v1")):
            chosen[str(citizen["id"])] = citizen
    return list(chosen.values())


class SyntheticF1098DefaultConsumer(unittest.TestCase):
    def _parts(self) -> tuple[list[tuple[dict[str, Any], str]], list[dict[str, Any]]]:
        bundle = load_f1098_circumstances_bundle()
        by_id = {ft["id"]: ft for ft in bundle["fact_types"]}
        parameters = [
            _parameter("parameter.f1098-box9-default-single-property.json"),
            _parameter("parameter.f1098-timing-purchase-structural-default.json"),
            _parameter("parameter.f1098-timing-building-structural-default.json"),
        ]
        parts: list[tuple[dict[str, Any], str]] = []
        bindings: list[dict[str, Any]] = []
        for i, (suffix, output) in enumerate(OUTPUTS.items()):
            fact_type = by_id[f"tax.us.2025.f1098.{suffix}"]
            parameter = fact_type["optional_default"]["parameter"]
            parts.append((fact_type, "fact-type"))
            parts.append((parameters[i], "parameter"))
            rule = _ordinary_rule(
                rule_id=f"demo.rule.f1098.default.{i}",
                publishes=output,
                value={"op": "ref", "name": fact_type["id"]},
                requires=[fact_type["id"]],
            )
            rule["scope"] = dict(SCOPE)
            parts.append((rule, "computation"))
            bindings.append({
                "symbol": fact_type["id"],
                "fact_type": {"id": fact_type["id"], "version": fact_type["version"]},
                "mode": "optional_default",
            })
            self.assertEqual(parameter, {"id": parameters[i]["id"], "version": parameters[i]["version"]})
        return parts, bindings

    def test_absent_values_resolve_from_exact_declarations_through_both_runners(self) -> None:
        parts, bindings = self._parts()
        outcome = run_slice(_prepare(parts, bindings), (), "demo.run.f1098.defaults.absent")
        expected = {
            OUTPUTS["box9-number-of-properties"]: "1",
            OUTPUTS["loan-timing-relative-to-purchase"]: "not-asked",
            OUTPUTS["loan-timing-relative-to-building-or-improving"]: "not-asked",
        }
        for result in (outcome.forward, outcome.reference):
            publications = {item.finding["symbol"]: item.finding for item in result.publications}
            findings = {item.finding["id"]: item.finding for item in result.publications}
            for symbol, value in expected.items():
                self.assertEqual(publications[symbol]["value"], value, result.dispositions)
                defaults = [
                    pin for pin in publications[symbol]["pins"]
                    if pin.get("origin") == "declared_default"
                ]
                self.assertEqual(len(defaults), 1)
                default_finding = findings[defaults[0]["id"]]
                parameter_pins = {
                    (pin["id"], pin["version"])
                    for pin in default_finding["pins"] if pin.get("role") == "parameter"
                }
                self.assertEqual(parameter_pins, {DEFAULT_PARAMETERS[symbol]})

    def test_preexisting_box9_v1_finding_remains_usable_under_v2_binding(self) -> None:
        parts, bindings = self._parts()
        original = json.loads((CONTENT / "f1098.bundle.json").read_text("utf-8"))
        box9_v1 = next(
            item for item in original["fact_types"]
            if item["id"] == "tax.us.2025.f1098.box9-number-of-properties"
        )
        parts.append((box9_v1, "fact-type"))
        keys = _keys("demo.f1098.lender.old", "demo.f1098.statement.old")
        acts = _opened(_bound_fact_types(parts), (
            _introduced(0, keys[0][1], "Synthetic lender", "tax.us.mortgage-lender"),
            _introduced(0, keys[1][1], "Synthetic statement", "tax.us.1098-statement"),
            _assertion(0, "demo.finding.f1098.old-box9", box9_v1["id"], keys, 2),
        ))
        outcome = run_slice(_prepare(parts, bindings), acts, "demo.run.f1098.defaults.box9-v1")
        for result in (outcome.forward, outcome.reference):
            publications = {item.finding["symbol"]: item.finding for item in result.publications}
            self.assertEqual(
                publications[OUTPUTS["box9-number-of-properties"]]["value"], "2",
                result.dispositions,
            )
            pins = publications[OUTPUTS["box9-number-of-properties"]]["pins"]
            self.assertFalse(any(pin.get("origin") == "declared_default" for pin in pins))

    def test_timing_answer_overrides_not_asked_default(self) -> None:
        timing_facts = (
            ("loan-timing-relative-to-purchase", "demo.f1098.lender.answer"),
            ("loan-timing-relative-to-building-or-improving", "demo.f1098.lender.building-answer"),
        )
        parts, bindings = self._parts()
        prepared = _prepare(parts, bindings)
        for timing_suffix, payer in timing_facts:
            for answer in ("yes", "no", "cannot-tell"):
                with self.subTest(timing_fact=timing_suffix, answer=answer):
                    timing_type = f"tax.us.2025.f1098.{timing_suffix}"
                    statement = f"demo.f1098.statement.{timing_suffix}.{answer}"
                    keys = _keys(payer, statement)
                    box9_type = "tax.us.2025.f1098.box9-number-of-properties"
                    box9_statement = f"demo.f1098.statement.box9-answer.{timing_suffix}.{answer}"
                    box9_keys = _keys("demo.f1098.lender.box9-answer", box9_statement)
                    acts = _opened(_bound_fact_types(parts), (
                        _introduced(0, payer, "Synthetic lender", "tax.us.mortgage-lender"),
                        _introduced(0, "demo.f1098.lender.box9-answer", "Synthetic lender", "tax.us.mortgage-lender"),
                        _introduced(0, statement, "Synthetic statement", "tax.us.1098-statement"),
                        _introduced(0, box9_statement, "Synthetic statement", "tax.us.1098-statement"),
                        _assertion(
                            0, f"demo.finding.f1098.timing-answer.{timing_suffix}.{answer}",
                            timing_type, keys, answer,
                        ),
                        _assertion(
                            0, f"demo.finding.f1098.box9-answer.{timing_suffix}.{answer}",
                            box9_type, box9_keys, 2,
                        ),
                    ))
                    outcome = run_slice(prepared, acts, f"demo.run.f1098.defaults.{timing_suffix}.{answer}")
                    symbol = OUTPUTS[timing_suffix]
                    box9_symbol = OUTPUTS["box9-number-of-properties"]
                    for result in (outcome.forward, outcome.reference):
                        publications = {item.finding["symbol"]: item.finding for item in result.publications}
                        self.assertEqual(publications[symbol]["value"], answer, result.dispositions)
                        self.assertEqual(publications[box9_symbol]["value"], "2", result.dispositions)
                        self.assertFalse(
                            any(pin.get("origin") == "declared_default" for pin in publications[symbol]["pins"])
                        )
                        self.assertFalse(
                            any(pin.get("origin") == "declared_default" for pin in publications[box9_symbol]["pins"])
                        )

    def test_retracting_timing_answer_restores_reserved_default(self) -> None:
        parts, bindings = self._parts()
        prepared = _prepare(parts, bindings)
        for timing_suffix, statement, answer_id in (
            ("loan-timing-relative-to-purchase", "demo.f1098.statement.a", "purchase"),
            ("loan-timing-relative-to-building-or-improving", "demo.f1098.statement.a", "building"),
        ):
            with self.subTest(timing_fact=timing_suffix):
                timing_type = f"tax.us.2025.f1098.{timing_suffix}"
                payer = "demo.f1098.lender"
                keys = _keys(payer, statement)
                finding_id = f"demo.finding.f1098.withdrawal.{answer_id}"
                base = _opened(_bound_fact_types(parts), (
                    _introduced(0, payer, "Synthetic lender", "tax.us.mortgage-lender"),
                    _introduced(0, statement, "Synthetic statement", "tax.us.1098-statement"),
                    _assertion(0, finding_id, timing_type, keys, "yes"),
                ))
                before = run_slice(prepared, base, f"demo.run.f1098.defaults.retract-before.{answer_id}")
                retracted = base + (act(len(base), "finding-retracted", {"finding_id": finding_id}),)
                after = run_slice(prepared, retracted, f"demo.run.f1098.defaults.retract-after.{answer_id}")
                self.assertIn(finding_id, before.currency.current_finding_ids)
                self.assertNotIn(finding_id, after.currency.current_finding_ids)
                symbol = OUTPUTS[timing_suffix]
                for result in (before.forward, before.reference):
                    published = next(item.finding for item in result.publications if item.finding["symbol"] == symbol)
                    self.assertEqual(published["value"], "yes")
                for result in (after.forward, after.reference):
                    publications = {item.finding["symbol"]: item.finding for item in result.publications}
                    self.assertEqual(publications[symbol]["value"], "not-asked", result.dispositions)
                    defaults = [
                        pin for pin in publications[symbol]["pins"]
                        if pin.get("origin") == "declared_default"
                    ]
                    self.assertEqual(len(defaults), 1)
                    findings = {item.finding["id"]: item.finding for item in result.publications}
                    parameter_pins = {
                        (pin["id"], pin["version"])
                        for pin in findings[defaults[0]["id"]]["pins"]
                        if pin.get("role") == "parameter"
                    }
                    self.assertEqual(parameter_pins, {DEFAULT_PARAMETERS[symbol]})

    def test_missing_pinned_parameter_is_a_validation_failure(self) -> None:
        parts, bindings = self._parts()
        parts = [(citizen, role) for citizen, role in parts
                 if citizen.get("id") != "tax.us.2025.parameter.f1098-timing-building-structural-default"]
        entries = [{"id": citizen["id"], "version": citizen["version"]} for citizen, _ in parts]
        package = _package(parts, bindings=bindings, entrypoints=entries)
        package["scope"] = dict(SCOPE)
        package["package_checksum"] = package_instance_checksum(package)
        corpus = {(citizen["id"], citizen["version"]): citizen for citizen, _ in parts}
        validation = validate_package(package, corpus, DerivationSchemas())
        self.assertFalse(validation.ok)
        self.assertIn("BINDING_DEFAULT_ABSENT", {issue.code for issue in validation.issues}, validation.issues)


if __name__ == "__main__":
    unittest.main()
