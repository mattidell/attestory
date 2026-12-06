"""Track 1 verification: the ADR-0006 language as published, enforced schemas.

Every positive example validates; every mutation the prototypes showed the
schema failing to catch is rejected here. The central regression guarded is
it2's schema-never-loaded / no-per-op-constraint defect (round-2 legibility
L-4, adversary attack 2): an operation with absent operands, an unknown
operation, or a stray operand field must all fail validation against the
*published* schema, not a hand-rolled copy.
"""

import copy
import json
import unittest
from pathlib import Path
from typing import Any

from packages.kernel.schema_registry import SchemaValidationError
from packages.derivation.loader import (
    CANON_OPERATIONS,
    DERIVATION_RECORD_SCHEMA,
    OPERATION_SEMANTICS_SCHEMA,
    PACKAGE_SCHEMA,
    PUBLICATION_ACT_SCHEMA,
    RULE_ARTIFACT_SCHEMA,
    ROLE_VOCABULARY,
    DerivationSchemas,
    load_canon,
    role_vocabulary_report,
)

EXAMPLES = Path(__file__).resolve().parent.parent.parent / "packages" / "sample_data" / "derivation" / "examples"
_RULE_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "packages" / "schemas" / "derivation" / "rule-artifact.v1.schema.json"
)
_MEMBER_SCHEMA = {
    "parameter": "parameter-declaration.v1",
    "computation": "rule-artifact.v1",
    "applicability": "rule-artifact.v1",
    "field-mapping": "rule-artifact.v1",
    "cross-form-bridge": "rule-artifact.v1",
}


def _input_origins(pins: object) -> None:
    if not isinstance(pins, list):
        return
    for pin in pins:
        if isinstance(pin, dict) and pin.get("role") == "input" and "origin" not in pin:
            pin["origin"] = "assertion"


def _strip_round_stage(node: object) -> None:
    """v1 round mode is an expression; the old stage field is not in that branch."""
    if isinstance(node, dict):
        if node.get("op") == "round":
            node.pop("stage", None)
        for value in node.values():
            _strip_round_stage(value)
    elif isinstance(node, list):
        for item in node:
            _strip_round_stage(item)


def _example(name: str) -> dict[str, Any]:
    """Load a shared example and shape the copy for the current schemas.

    The files under examples/ stay as other tests left them. This copy adds
    the fields v1 requires and drops fields v1 no longer admits.
    """
    loaded: dict[str, Any] = json.loads((EXAMPLES / name).read_text("utf-8"))
    schema = loaded.get("schema")
    if schema == "rule-artifact.v1":
        loaded.setdefault("pins", [])
        _strip_round_stage(loaded)
    elif schema == "artifact-package.v1":
        scope = loaded.get("scope")
        if isinstance(scope, dict):
            scope.pop("effective_from", None)
        members = loaded.get("members", [])
        for member in members:
            member.setdefault("schema", _MEMBER_SCHEMA.get(str(member.get("role")), "rule-artifact.v1"))
        loaded.setdefault("admitted_schemas", sorted({member["schema"] for member in members}))
        loaded.setdefault("input_bindings", [])
        if members:
            loaded.setdefault(
                "entrypoints",
                [{"id": members[0]["id"], "version": members[0]["version"]}],
            )
        loaded.setdefault("composition_obligations", [])
        loaded.setdefault("package_checksum", "0" * 64)
    elif schema == "derivation-record.v1":
        published = loaded.pop("published", None)
        loaded.pop("blocked", None)
        dispositions = loaded.get("dispositions", [])
        if isinstance(published, list):
            rows = [row for row in dispositions if row.get("disposition") == "published"]
            for row, pub in zip(rows, published):
                row.setdefault("finding_id", pub["finding_id"])
                row.setdefault("act_id", pub["act_id"])
                row.setdefault("symbol", pub["symbol"])
        for row in dispositions:
            _input_origins(row.get("pins"))
    finding = loaded.get("finding")
    if isinstance(finding, dict):
        _input_origins(finding.get("pins"))
    return loaded


def _declared_expr_ops() -> set[str]:
    schema = json.loads(_RULE_SCHEMA_PATH.read_text("utf-8"))
    ops: set[str] = set()
    seen: set[int] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            marker = id(node)
            if marker in seen:
                return
            seen.add(marker)
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/"):
                target: object = schema
                for part in ref[2:].split("/"):
                    if not isinstance(target, dict):
                        return
                    target = target[part]
                walk(target)
            properties = node.get("properties")
            op = properties.get("op") if isinstance(properties, dict) else None
            if isinstance(op, dict):
                if "const" in op:
                    ops.add(str(op["const"]))
                enum = op.get("enum")
                if isinstance(enum, list):
                    ops.update(str(item) for item in enum)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema["$defs"]["expr"])
    return ops


# One minimal value per expression-grammar op. Round's mode is an expression;
# the string "half_up" is legal on divide, not in round's mode position.
_MINIMAL_OPS: dict[str, dict[str, Any]] = {
    "ref": {"op": "ref", "name": "x"},
    "collect": {"op": "collect", "name": "x", "source_set": "demo.sources"},
    "count": {"op": "count", "name": "x", "source_set": "demo.sources"},
    "block": {"op": "block", "code": "VALUE_INVALID"},
    "parameter": {"op": "parameter", "parameter_id": "p"},
    "add": {"op": "add", "args": [1]},
    "max": {"op": "max", "args": [0, 1]},
    "all": {"op": "all", "args": [True]},
    "any": {"op": "any", "args": [True]},
    "subtract": {"op": "subtract", "left": 1, "right": 2},
    "multiply": {"op": "multiply", "left": 1, "right": 2},
    "divide": {"op": "divide", "left": 1, "right": 2, "min_decimal_places": 0, "rounding": "half_up"},
    "compare": {"op": "compare", "left": 1, "right": 2, "cmp": "gt"},
    "date_compare": {"op": "date_compare", "left": "2025-01-01", "date": "2025-01-01", "cmp": "eq"},
    "categorical_compare": {"op": "categorical_compare", "left": "a", "right": "b", "cmp": "eq"},
    "category_literal": {"op": "category_literal", "fact_type": {"id": "demo.fact", "version": "v1"}, "value": "a"},
    "not": {"op": "not", "value": True},
    "choose": {"op": "choose", "when": True, "then": 1, "else": 2},
    "require_closed": {"op": "require_closed", "source_set": "demo.sources"},
    "range_lookup": {"op": "range_lookup", "table_id": "t", "key": 1, "value": 2},
    "bracket_fold": {"op": "bracket_fold", "table_id": "t", "key": 1, "value": 2},
    "round": {"op": "round", "value": 1, "mode": {"op": "ref", "name": "rounding.convention"}},
    "conditional_dependency_set": {
        "op": "conditional_dependency_set",
        "condition": True,
        "members": [{"op": "ref", "name": "x"}],
    },
    "collect_categorical_all_equal": {"op": "collect_categorical_all_equal", "name": "x", "value": "a"},
    "bound_sources": {"op": "bound_sources", "name": "x"},
    "link_coverage": {
        "op": "link_coverage",
        "links": "demo.links",
        "reductions": "demo.reductions",
        "empty": {"parameter": {"id": "demo.parameter", "version": "v1"}},
    },
    "link_count": {"op": "link_count", "links": "demo.links"},
    "shared_key_count": {"op": "shared_key_count", "fact_type": "demo.fact", "key": "demo.key"},
    "require_paired": {
        "op": "require_paired",
        "key": "demo.key",
        "withholding": "demo.withholding",
        "income": ["demo.income"],
    },
}


class LanguageSchemaFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = DerivationSchemas()

    def assert_rejected(self, schema_id: str, instance: object) -> None:
        with self.assertRaises(SchemaValidationError):
            self.schemas.validate(schema_id, instance)


class PositiveExamples(LanguageSchemaFixture):
    def test_all_committed_examples_validate(self) -> None:
        # Self-declaring citizens validate against the schema they name.
        for name in [
            "rule-artifact.wages-line1a.json",
            "rule-artifact.tax-table-line16.json",
            "parameter.standard-deduction.json",
            "artifact-package.json",
            "derivation-record.started.json",
            "derivation-record.completed.json",
        ]:
            with self.subTest(example=name):
                self.schemas.validate_declared(_example(name))

    def test_publication_act_payload_validates(self) -> None:
        # The act payload has no self-declaring `schema` field (the envelope
        # carries it), so it is validated by named schema. Per ADR-0009 it
        # carries a derived-finding.v1, whose role-bearing pins are the
        # lineage; the embedded finding is validated against its own schema.
        act = _example("act-derived-publication.json")
        self.schemas.validate(PUBLICATION_ACT_SCHEMA, act)
        self.schemas.validate_declared(act["finding"])

    def test_derived_finding_has_no_human_basis(self) -> None:
        # ADR-0009: a derived finding must not carry a human basis. The schema
        # forbids it (additionalProperties:false), so an injected basis fails.
        finding = _example("act-derived-publication.json")["finding"]
        finding["basis"] = "attested"
        self.assert_rejected("derived-finding.v1", finding)

    def test_derived_finding_requires_role_bearing_pins(self) -> None:
        finding = _example("act-derived-publication.json")["finding"]
        finding["pins"] = []  # a bare/empty lineage is rejected (ADR-0007 d3)
        self.assert_rejected("derived-finding.v1", finding)


class OperationVocabularyConstraints(LanguageSchemaFixture):
    """ADR-0006 decision 2 & 3: closed op enum with per-op required fields."""

    def _rule_with_value(self, value: object) -> dict[str, Any]:
        rule = _example("rule-artifact.wages-line1a.json")
        rule["value"] = value
        return rule

    def test_unknown_operation_rejected(self) -> None:
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, self._rule_with_value({"op": "multiply", "args": [1, 2]}))

    def test_round_without_mode_rejected(self) -> None:
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({"op": "round", "value": 1, "stage": "final"}),
        )

    def test_round_without_stage_rejected(self) -> None:
        # v1 dropped stage. A round that still carries it is not in the branch;
        # mode remains required (see test_round_without_mode_rejected).
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({
                "op": "round",
                "value": 1,
                "mode": {"op": "ref", "name": "rounding.convention"},
                "stage": "final",
            }),
        )

    def test_compare_without_cmp_rejected(self) -> None:
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({"op": "compare", "left": 1, "right": 2}),
        )

    def test_ref_without_name_rejected(self) -> None:
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, self._rule_with_value({"op": "ref"}))

    def test_subtract_missing_operand_rejected(self) -> None:
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, self._rule_with_value({"op": "subtract", "left": 1}))

    def test_add_empty_args_rejected(self) -> None:
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, self._rule_with_value({"op": "add", "args": []}))

    def test_stray_operand_field_rejected(self) -> None:
        # additionalProperties:false per op branch — a ref carrying `args` is
        # not a tolerated superset, it is malformed.
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({"op": "ref", "name": "x", "args": [1]}),
        )

    def test_range_lookup_requires_table_and_key_and_value(self) -> None:
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({"op": "range_lookup", "table_id": "t", "key": 1}),
        )

    def test_nested_operand_defect_rejected(self) -> None:
        # The grammar is recursive: a malformed inner operand fails the whole tree.
        self.assert_rejected(
            RULE_ARTIFACT_SCHEMA,
            self._rule_with_value({"op": "add", "args": [{"op": "ref"}]}),
        )

    def test_every_closed_operation_has_a_branch(self) -> None:
        # Guard against grammar drift: a schema-declared op that no branch
        # accepts would silently ban a legal operation.
        declared = _declared_expr_ops()
        self.assertEqual(set(_MINIMAL_OPS), declared)
        for op, minimal in _MINIMAL_OPS.items():
            with self.subTest(op=op):
                self.schemas.validate(RULE_ARTIFACT_SCHEMA, self._rule_with_value(minimal))


class RuleArtifactEnvelope(LanguageSchemaFixture):
    def test_bad_blocked_code_rejected(self) -> None:
        rule = _example("rule-artifact.wages-line1a.json")
        rule["blocked"]["code"] = "lowercase_code"
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, rule)

    def test_bad_version_rejected(self) -> None:
        rule = _example("rule-artifact.wages-line1a.json")
        rule["version"] = "1.0"
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, rule)

    def test_unknown_role_rejected(self) -> None:
        rule = _example("rule-artifact.wages-line1a.json")
        rule["role"] = "mapping"  # the prototype's divergent token (L-8)
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, rule)

    def test_missing_publishes_rejected(self) -> None:
        rule = _example("rule-artifact.wages-line1a.json")
        del rule["publishes"]
        self.assert_rejected(RULE_ARTIFACT_SCHEMA, rule)


class OneRoleVocabulary(LanguageSchemaFixture):
    """ADR-0006 decision 9: one role vocabulary across all positions."""

    def test_all_role_enums_subset_of_master_vocabulary(self) -> None:
        report = role_vocabulary_report(self.schemas)
        self.assertTrue(report, "expected role enums in the schema set")
        for schema_id, tokens in report.items():
            with self.subTest(schema=schema_id):
                self.assertTrue(
                    tokens <= ROLE_VOCABULARY,
                    f"{schema_id} declares out-of-vocabulary roles: {sorted(tokens - ROLE_VOCABULARY)}",
                )

    def test_package_member_unknown_role_rejected(self) -> None:
        pkg = _example("artifact-package.json")
        pkg["members"][0]["role"] = "mapping"
        self.assert_rejected(PACKAGE_SCHEMA, pkg)


class DerivationRecordPhase(LanguageSchemaFixture):
    """ADR-0008 decisions 2 & 4: paired records, inapplicable-vs-unreached."""

    def test_started_must_not_carry_closing_fields(self) -> None:
        rec = _example("derivation-record.started.json")
        rec["stop_reason"] = "saturated"
        self.assert_rejected(DERIVATION_RECORD_SCHEMA, rec)

    def test_completed_requires_closing_fields(self) -> None:
        rec = _example("derivation-record.completed.json")
        del rec["stop_reason"]
        self.assert_rejected(DERIVATION_RECORD_SCHEMA, rec)

    def test_inapplicable_disposition_carries_guard_provenance(self) -> None:
        rec = _example("derivation-record.completed.json")
        dispositions = {d["disposition"]: d for d in rec["dispositions"]}
        self.assertIn("inapplicable", dispositions)
        self.assertIn("guard_result", dispositions["inapplicable"])
        self.assertTrue(dispositions["inapplicable"]["pins"])

    def test_bad_stop_reason_rejected(self) -> None:
        rec = _example("derivation-record.completed.json")
        rec["stop_reason"] = "started"  # a phase, never a stop reason
        self.assert_rejected(DERIVATION_RECORD_SCHEMA, rec)


class OperationSemanticsCanon(LanguageSchemaFixture):
    """ADR-0006 decision 4: versioned canon, structured and complete."""

    def test_canon_loads_and_covers_the_data_operations(self) -> None:
        canon = load_canon(self.schemas)
        self.assertEqual(set(canon), set(CANON_OPERATIONS))

    def test_round_spec_missing_tie_break_rejected(self) -> None:
        canon = load_canon(self.schemas)
        broken = copy.deepcopy(canon["round"])
        del broken["spec"]["tie_break"]
        self.assert_rejected(OPERATION_SEMANTICS_SCHEMA, broken)

    def test_range_lookup_unknown_boundary_rejected(self) -> None:
        canon = load_canon(self.schemas)
        broken = copy.deepcopy(canon["range_lookup"])
        broken["spec"]["boundary"] = "closed"
        self.assert_rejected(OPERATION_SEMANTICS_SCHEMA, broken)

    def test_missing_canon_operation_detected(self) -> None:
        import tempfile

        canon = load_canon(self.schemas)
        with tempfile.TemporaryDirectory() as tmp:
            only_round = Path(tmp) / "round.v1.json"
            only_round.write_text(json.dumps(canon["round"]), "utf-8")
            with self.assertRaises(SchemaValidationError):
                load_canon(self.schemas, canon_dir=Path(tmp))


if __name__ == "__main__":
    unittest.main()
